"""Правила работы с откликами и часами.

Здесь вся «бизнес-логика» в одном месте. Её используют и HTML-страницы (tasks/views.py),
и API (api/views.py), поэтому правила одинаковые и не копируются.

Если действие нельзя выполнить, функция выбрасывает ServiceError с понятным текстом.
"""

from decimal import Decimal

from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from .models import Task, TaskResponse, VolunteerHours

MAX_HOURS = Decimal("24")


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
