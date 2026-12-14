"""Правила работы с откликами и часами.

Здесь вся «бизнес-логика» в одном месте. Её используют и HTML-страницы (tasks/views.py),
и API (api/views.py), поэтому правила одинаковые и не копируются.

Если действие нельзя выполнить, функция выбрасывает ServiceError с понятным текстом.
"""

import logging
from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.core.mail import send_mail
from django.db import transaction
from django.db.models import Avg, Count, Sum
from django.template.loader import render_to_string
from django.utils import timezone

from .models import Review, Task, TaskResponse, VolunteerHours

MAX_HOURS = Decimal("24")
REMIND_BEFORE = timedelta(hours=24)  # за сколько до начала задачи шлём напоминание

logger = logging.getLogger(__name__)


class ServiceError(Exception):
    """Действие запрещено правилами (текст ошибки можно показать пользователю)."""


# ---------- Отклики ----------


def respond(task, user):
    """Волонтёр откликается на задачу. Возвращает отклик."""
    if not user.is_volunteer:
        raise ServiceError("Откликаться могут только волонтёры.")
    if task.status != Task.Status.OPEN or task.starts_at < timezone.now():
        raise ServiceError("Эта задача уже закрыта.")
    if task.is_full:
        raise ServiceError("На эту задачу уже набрали волонтёров.")

    response, created = TaskResponse.objects.get_or_create(task=task, volunteer=user)
    if created:
        return response
    if response.status == TaskResponse.Status.CANCELLED:
        # раньше отменил, теперь передумал: откликаемся снова
        response.status = TaskResponse.Status.PENDING
        response.reminder_sent_at = None
        response.save()
        return response
    if response.status == TaskResponse.Status.REJECTED:
        raise ServiceError("НКО уже отклонила ваш отклик на эту задачу.")
    raise ServiceError("Вы уже откликнулись на эту задачу.")


def cancel(response):
    """Волонтёр отменяет свой отклик."""
    if not response.is_active:
        raise ServiceError("Этот отклик уже нельзя отменить.")
    response.status = TaskResponse.Status.CANCELLED
    response.save()
    return response


def confirm(response):
    """НКО подтверждает волонтёра."""
    if response.status != TaskResponse.Status.PENDING:
        raise ServiceError("Подтвердить можно только отклик, который ждёт ответа.")
    with transaction.atomic():
        # блокируем строку задачи, чтобы два одновременных «Подтвердить» не превысили лимит
        task = Task.objects.select_for_update().get(pk=response.task_id)
        if task.is_full:
            raise ServiceError("Уже подтверждено нужное число волонтёров.")
        response.status = TaskResponse.Status.CONFIRMED
        response.save()
    return response


def reject(response):
    """НКО отклоняет волонтёра."""
    if not response.is_active:
        raise ServiceError("Этот отклик уже нельзя отклонить.")
    response.status = TaskResponse.Status.REJECTED
    response.save()
    return response


# ---------- Часы ----------


def clean_hours(attended, hours):
    """Проверяет часы. Не пришёл → 0. Пришёл → больше 0 и не больше 24."""
    if not attended:
        return Decimal("0")
    if hours is None or hours <= 0:
        raise ServiceError("Если волонтёр пришёл, укажите, сколько часов он отработал.")
    if hours > MAX_HOURS:
        raise ServiceError("Больше 24 часов за одну задачу не бывает.")
    return hours


def set_hours(response, attended, hours):
    """НКО отмечает, пришёл ли волонтёр и сколько часов отработал. Возвращает запись часов."""
    if response.status != TaskResponse.Status.CONFIRMED:
        raise ServiceError("Часы можно отметить только подтверждённому волонтёру.")
    if response.task.starts_at > timezone.now():
        raise ServiceError("Часы отмечают после начала задачи.")
    hours = clean_hours(attended, hours)
    # если часы уже отмечали — обновляем ту же запись, иначе создаём новую
    record, _ = VolunteerHours.objects.update_or_create(
        response=response, defaults={"attended": attended, "hours": hours}
    )
    return record


def hours_of(volunteer):
    """Часы волонтёра (только по подтверждённым откликам), новые задачи первыми."""
    return (
        VolunteerHours.objects.filter(response__volunteer=volunteer, response__status=TaskResponse.Status.CONFIRMED)
        .select_related("response__task", "response__task__ngo")
        .order_by("-response__task__starts_at")
    )


def total_hours(records):
    return records.filter(attended=True).aggregate(total=Sum("hours"))["total"] or Decimal("0")


# ---------- Напоминания (этап 6) ----------


def responses_to_remind(now=None):
    """Подтверждённые волонтёры, чья открытая задача начнётся в ближайшие 24 часа и кому ещё не писали."""
    now = now or timezone.now()
    return (
        TaskResponse.objects.filter(
            status=TaskResponse.Status.CONFIRMED,
            reminder_sent_at__isnull=True,
            task__status=Task.Status.OPEN,
            task__starts_at__gt=now,
            task__starts_at__lte=now + REMIND_BEFORE,
        )
        .exclude(volunteer__email="")
        .select_related("task", "task__ngo", "volunteer")
    )


def send_reminder(response):
    """Отправляет одно письмо-напоминание и запоминает, что отправили."""
    context = {"response": response, "task": response.task, "volunteer": response.volunteer}
    send_mail(
        subject=f"HelpHub: напоминание о задаче «{response.task.title}»",
        message=render_to_string("emails/reminder.txt", context),
        from_email=settings.DEFAULT_FROM_EMAIL,
        recipient_list=[response.volunteer.email],
    )
    response.reminder_sent_at = timezone.now()
    response.save(update_fields=["reminder_sent_at"])


def send_due_reminders(now=None):
    """Шлёт все напоминания, которые пора отправить. Возвращает (отправлено, ошибок)."""
    sent = failed = 0
    for response in responses_to_remind(now):
        try:
            send_reminder(response)
            sent += 1
        except Exception:  # одна ошибка почты не должна остановить остальные письма
            logger.exception("Не удалось отправить напоминание (отклик %s)", response.pk)
            failed += 1
    return sent, failed


def reset_reminders(task):
    """НКО перенесла задачу — напоминание нужно прислать заново."""
    task.responses.update(reminder_sent_at=None)


# ---------- Отзывы ----------


def leave_review(response, author, rating, text=""):
    """Отзыв после задачи. НКО пишет о волонтёре, волонтёр — об НКО. Повторный вызов меняет отзыв."""
    task = response.task
    if author.id == response.volunteer_id:
        target = task.ngo
    elif author.id == task.ngo_id:
        target = response.volunteer
    else:
        raise ServiceError("Оставить отзыв может только НКО-автор задачи или сам волонтёр.")
    if response.status != TaskResponse.Status.CONFIRMED:
        raise ServiceError("Отзыв можно оставить только по подтверждённому отклику.")
    if task.starts_at > timezone.now():
        raise ServiceError("Отзыв можно оставить после начала задачи.")
    if not 1 <= int(rating) <= 5:
        raise ServiceError("Оценка — от 1 до 5.")
    review, _ = Review.objects.update_or_create(
        response=response, author=author,
        defaults={"target": target, "rating": int(rating), "text": (text or "").strip()},
    )
    return review


def rating_of(user):
    data = Review.objects.filter(target=user).aggregate(avg=Avg("rating"), count=Count("id"))
    return {"avg": round(float(data["avg"]), 1) if data["avg"] else None, "count": data["count"]}


# ---------- Публичный профиль ----------


def ngo_stats(ngo):
    confirmed = TaskResponse.objects.filter(task__ngo=ngo, status=TaskResponse.Status.CONFIRMED)
    hours = VolunteerHours.objects.filter(response__in=confirmed, attended=True).aggregate(total=Sum("hours"))["total"]
    return {
        "tasks_total": ngo.tasks.count(),
        "tasks_open": ngo.tasks.filter(status=Task.Status.OPEN, starts_at__gt=timezone.now()).count(),
        "volunteers": confirmed.values("volunteer").distinct().count(),
        "hours": hours or Decimal("0"),
    }


def volunteer_stats(volunteer):
    records = hours_of(volunteer)
    return {
        "hours": total_hours(records),
        "tasks_done": records.filter(attended=True).count(),
    }
