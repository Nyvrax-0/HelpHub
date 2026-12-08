from datetime import timedelta
from io import StringIO
from unittest import mock

from django.core import mail
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import User

from . import services
from .models import Task, TaskResponse, VolunteerHours


class TaskTests(TestCase):
    def setUp(self):
        self.ngo = User.objects.create_user("ngo", "ngo@example.com", "pass12345!", role=User.Role.NGO)
        self.volunteer = User.objects.create_user("vol", "vol@example.com", "pass12345!")
        self.future = timezone.now() + timedelta(days=3)

    def make_task(self, **kwargs):
        data = {"ngo": self.ngo, "title": "Уборка парка", "description": "Нужны руки", "city": "Бишкек",
                "starts_at": self.future}
        data.update(kwargs)
        return Task.objects.create(**data)

    def form_data(self, **kwargs):
        data = {"title": "Раздача еды", "description": "Помочь с раздачей", "city": "Бишкек",
                "starts_at": self.future.strftime("%Y-%m-%dT%H:%M"), "volunteers_needed": 3}
        data.update(kwargs)
        return data

    def test_list_shows_only_open_tasks(self):
        self.make_task(title="Открытая")
        self.make_task(title="Закрытая", status=Task.Status.CLOSED)
        response = self.client.get(reverse("task_list"))
        self.assertContains(response, "Открытая")
        self.assertNotContains(response, "Закрытая")

    def test_list_filter_by_city(self):
        self.make_task(title="В Бишкеке")
        self.make_task(title="В Оше", city="Ош")
        response = self.client.get(reverse("task_list"), {"city": "Ош"})
        self.assertContains(response, "В Оше")
        self.assertNotContains(response, "В Бишкеке")

    def test_list_filter_by_date(self):
        self.make_task(title="Через 3 дня")
        self.make_task(title="Через 10 дней", starts_at=self.future + timedelta(days=7))
        day = timezone.localtime(self.future).date().isoformat()
        response = self.client.get(reverse("task_list"), {"date": day})
        self.assertContains(response, "Через 3 дня")
        self.assertNotContains(response, "Через 10 дней")

    def test_list_bad_date_ignored(self):
        self.make_task(title="Уборка")
        for bad in ("не-дата", "2026-13-45"):
            response = self.client.get(reverse("task_list"), {"date": bad})
            self.assertContains(response, "Уборка")

    def test_detail(self):
        task = self.make_task()
        response = self.client.get(task.get_absolute_url())
        self.assertContains(response, "Уборка парка")

    def test_ngo_creates_task(self):
        self.client.force_login(self.ngo)
        response = self.client.post(reverse("task_create"), self.form_data())
        task = Task.objects.get()
        self.assertRedirects(response, task.get_absolute_url())
        self.assertEqual(task.ngo, self.ngo)
        self.assertEqual(task.status, Task.Status.OPEN)

    def test_volunteer_cannot_create_task(self):
        self.client.force_login(self.volunteer)
        response = self.client.post(reverse("task_create"), self.form_data())
        self.assertRedirects(response, reverse("task_list"))
        self.assertFalse(Task.objects.exists())

    def test_anonymous_redirected_to_login(self):
        response = self.client.get(reverse("task_create"))
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("login"), response.url)

    def test_date_in_past_rejected(self):
        self.client.force_login(self.ngo)
        past = (timezone.now() - timedelta(days=1)).strftime("%Y-%m-%dT%H:%M")
        response = self.client.post(reverse("task_create"), self.form_data(starts_at=past))
        self.assertContains(response, "не может быть в прошлом")
        self.assertFalse(Task.objects.exists())

    def test_my_tasks_shows_only_own(self):
        other_ngo = User.objects.create_user("ngo2", "ngo2@example.com", "pass12345!", role=User.Role.NGO)
        self.make_task(title="Моя задача")
        self.make_task(title="Чужая задача", ngo=other_ngo)
        self.client.force_login(self.ngo)
        response = self.client.get(reverse("my_tasks"))
        self.assertContains(response, "Моя задача")
        self.assertNotContains(response, "Чужая задача")


class ResponseTests(TestCase):
    """Этап 4: отклики волонтёров."""

    def setUp(self):
        self.ngo = User.objects.create_user("ngo", "ngo@example.com", "pass12345!", role=User.Role.NGO)
        self.other_ngo = User.objects.create_user("ngo2", "ngo2@example.com", "pass12345!", role=User.Role.NGO)
        self.vol = User.objects.create_user("vol", "vol@example.com", "pass12345!")
        self.vol2 = User.objects.create_user("vol2", "vol2@example.com", "pass12345!")
        self.task = Task.objects.create(
            ngo=self.ngo, title="Раздача еды", description="Помочь", city="Бишкек",
            starts_at=timezone.now() + timedelta(days=2), volunteers_needed=1,
        )

    def respond(self, user):
        self.client.force_login(user)
        return self.client.post(reverse("task_respond", args=[self.task.pk]))

    def test_volunteer_responds(self):
        response = self.respond(self.vol)
        self.assertRedirects(response, self.task.get_absolute_url())
        r = TaskResponse.objects.get()
        self.assertEqual((r.volunteer, r.status), (self.vol, TaskResponse.Status.PENDING))

    def test_cannot_respond_twice(self):
        self.respond(self.vol)
        self.respond(self.vol)
        self.assertEqual(TaskResponse.objects.count(), 1)

    def test_get_does_not_respond(self):
        self.client.force_login(self.vol)
        response = self.client.get(reverse("task_respond", args=[self.task.pk]))
        self.assertEqual(response.status_code, 405)
        self.assertFalse(TaskResponse.objects.exists())

    def test_ngo_cannot_respond(self):
        self.respond(self.ngo)
        self.assertFalse(TaskResponse.objects.exists())

    def test_cannot_respond_to_past_or_closed_task(self):
        self.task.starts_at = timezone.now() - timedelta(hours=1)
        self.task.save()
        self.respond(self.vol)
        self.task.starts_at = timezone.now() + timedelta(days=1)
        self.task.status = Task.Status.CLOSED
        self.task.save()
        self.respond(self.vol)
        self.assertFalse(TaskResponse.objects.exists())

    def test_cancel_and_respond_again(self):
        self.respond(self.vol)
        r = TaskResponse.objects.get()
        self.client.post(reverse("response_cancel", args=[r.pk]))
        r.refresh_from_db()
        self.assertEqual(r.status, TaskResponse.Status.CANCELLED)
        self.respond(self.vol)
        r.refresh_from_db()
        self.assertEqual(r.status, TaskResponse.Status.PENDING)
        self.assertEqual(TaskResponse.objects.count(), 1)

    def test_cannot_cancel_someone_elses_response(self):
        self.respond(self.vol)
        r = TaskResponse.objects.get()
        self.client.force_login(self.vol2)
        response = self.client.post(reverse("response_cancel", args=[r.pk]))
        self.assertEqual(response.status_code, 404)
        r.refresh_from_db()
        self.assertEqual(r.status, TaskResponse.Status.PENDING)

    def test_cancel_ignores_external_next(self):
        self.respond(self.vol)
        r = TaskResponse.objects.get()
        response = self.client.post(reverse("response_cancel", args=[r.pk]), {"next": "https://evil.example.com/"})
        self.assertRedirects(response, self.task.get_absolute_url())

    def test_ngo_confirms_and_rejects(self):
        self.respond(self.vol)
        self.respond(self.vol2)
        r1, r2 = TaskResponse.objects.order_by("pk")
        self.client.force_login(self.ngo)
        self.client.post(reverse("response_confirm", args=[r1.pk]))
        self.client.post(reverse("response_reject", args=[r2.pk]))
        r1.refresh_from_db()
        r2.refresh_from_db()
        self.assertEqual(r1.status, TaskResponse.Status.CONFIRMED)
        self.assertEqual(r2.status, TaskResponse.Status.REJECTED)

    def test_rejected_cannot_respond_again(self):
        self.respond(self.vol)
        r = TaskResponse.objects.get()
        self.client.force_login(self.ngo)
        self.client.post(reverse("response_reject", args=[r.pk]))
        self.respond(self.vol)
        r.refresh_from_db()
        self.assertEqual(r.status, TaskResponse.Status.REJECTED)

    def test_cannot_confirm_more_than_needed(self):
        # нужен 1 волонтёр, откликнулись двое
        self.respond(self.vol)
        self.respond(self.vol2)
        r1, r2 = TaskResponse.objects.order_by("pk")
        self.client.force_login(self.ngo)
        self.client.post(reverse("response_confirm", args=[r1.pk]))
        self.client.post(reverse("response_confirm", args=[r2.pk]))
        r2.refresh_from_db()
        self.assertEqual(r2.status, TaskResponse.Status.PENDING)
        self.assertTrue(self.task.is_full)

    def test_other_ngo_cannot_confirm(self):
        self.respond(self.vol)
        r = TaskResponse.objects.get()
        self.client.force_login(self.other_ngo)
        response = self.client.post(reverse("response_confirm", args=[r.pk]))
        self.assertEqual(response.status_code, 404)

    def test_detail_shows_responses_only_to_owner(self):
        self.respond(self.vol)
        self.client.force_login(self.ngo)
        self.assertContains(self.client.get(self.task.get_absolute_url()), "Подтвердить")
        self.client.force_login(self.other_ngo)
        self.assertNotContains(self.client.get(self.task.get_absolute_url()), "Подтвердить")

    def test_my_responses_page(self):
        self.respond(self.vol)
        response = self.client.get(reverse("my_responses"))
        self.assertContains(response, "Раздача еды")
        self.assertContains(response, "Ждёт ответа")

    def test_my_tasks_shows_pending_count(self):
        self.respond(self.vol)
        self.client.force_login(self.ngo)
        self.assertContains(self.client.get(reverse("my_tasks")), "новых откликов: 1")


class HoursTests(TestCase):
    """Этап 5: часы волонтёров."""

    def setUp(self):
        self.ngo = User.objects.create_user("ngo", "ngo@example.com", "pass12345!", role=User.Role.NGO)
        self.other_ngo = User.objects.create_user("ngo2", "ngo2@example.com", "pass12345!", role=User.Role.NGO)
        self.vol = User.objects.create_user("vol", "vol@example.com", "pass12345!")
        # задача уже прошла (вчера) — можно ставить часы
        self.task = Task.objects.create(
            ngo=self.ngo, title="Раздача еды", description="Помочь", city="Бишкек",
            starts_at=timezone.now() - timedelta(days=1), volunteers_needed=3,
        )
        self.resp = TaskResponse.objects.create(task=self.task, volunteer=self.vol, status=TaskResponse.Status.CONFIRMED)

    def set_hours(self, user=None, response=None, **data):
        self.client.force_login(user or self.ngo)
        return self.client.post(reverse("response_hours", args=[(response or self.resp).pk]), data)

    def test_ngo_sets_hours(self):
        response = self.set_hours(attended="on", hours="3.5")
        self.assertRedirects(response, self.task.get_absolute_url())
        h = VolunteerHours.objects.get()
        self.assertTrue(h.attended)
        self.assertEqual(str(h.hours), "3.5")

    def test_edit_hours_does_not_duplicate(self):
        self.set_hours(attended="on", hours="2")
        self.set_hours(attended="on", hours="4")
        self.assertEqual(VolunteerHours.objects.count(), 1)
        self.assertEqual(VolunteerHours.objects.get().hours, 4)

    def test_not_attended_means_zero_hours(self):
        self.set_hours(hours="5")  # галочки «пришёл» нет
        h = VolunteerHours.objects.get()
        self.assertFalse(h.attended)
        self.assertEqual(h.hours, 0)

    def test_attended_without_hours_rejected(self):
        self.set_hours(attended="on", hours="0")
        self.set_hours(attended="on", hours="30")
        self.assertFalse(VolunteerHours.objects.exists())

    def test_cannot_set_hours_before_task_starts(self):
        self.task.starts_at = timezone.now() + timedelta(days=1)
        self.task.save()
        self.set_hours(attended="on", hours="2")
        self.assertFalse(VolunteerHours.objects.exists())

    def test_only_confirmed_volunteer_gets_hours(self):
        self.resp.status = TaskResponse.Status.PENDING
        self.resp.save()
        self.set_hours(attended="on", hours="2")
        self.assertFalse(VolunteerHours.objects.exists())

    def test_other_ngo_and_volunteer_cannot_set_hours(self):
        self.assertEqual(self.set_hours(user=self.other_ngo, attended="on", hours="2").status_code, 404)
        self.assertEqual(self.set_hours(user=self.vol, attended="on", hours="2").status_code, 404)
        self.assertFalse(VolunteerHours.objects.exists())

    def test_detail_shows_hours_form_after_start(self):
        self.client.force_login(self.ngo)
        self.assertContains(self.client.get(self.task.get_absolute_url()), reverse("response_hours", args=[self.resp.pk]))

    def test_my_hours_total(self):
        self.set_hours(attended="on", hours="3.5")
        task2 = Task.objects.create(
            ngo=self.ngo, title="Субботник", description="Уборка", city="Бишкек",
            starts_at=timezone.now() - timedelta(days=2),
        )
        resp2 = TaskResponse.objects.create(task=task2, volunteer=self.vol, status=TaskResponse.Status.CONFIRMED)
        self.set_hours(response=resp2, attended="on", hours="2")
        self.client.force_login(self.vol)
        response = self.client.get(reverse("my_hours"))
        self.assertEqual(response.context["total"], 5.5)
        self.assertContains(response, "5,5 ч")  # в русской локали дробь через запятую
        self.assertContains(response, "Субботник")

    def test_my_hours_only_for_volunteer(self):
        self.client.force_login(self.ngo)
        self.assertRedirects(self.client.get(reverse("my_hours")), reverse("task_list"))


class ReminderTests(TestCase):
    """Этап 6: письма-напоминания за 24 часа до задачи."""

    def setUp(self):
        self.ngo = User.objects.create_user("ngo", "ngo@example.com", "pass12345!", role=User.Role.NGO, phone="+996 555")
        self.vol = User.objects.create_user("vol", "vol@example.com", "pass12345!")
        self.vol2 = User.objects.create_user("vol2", "vol2@example.com", "pass12345!")

    def make(self, hours_from_now, volunteer=None, status=TaskResponse.Status.CONFIRMED, **task_kwargs):
        task = Task.objects.create(
            ngo=self.ngo, title=task_kwargs.pop("title", "Раздача еды"), description="Помочь", city="Бишкек",
            address="ул. Токтогула, 1", starts_at=timezone.now() + timedelta(hours=hours_from_now),
            volunteers_needed=5, **task_kwargs,
        )
        return TaskResponse.objects.create(task=task, volunteer=volunteer or self.vol, status=status)

    def run_command(self, *args):
        out = StringIO()
        call_command("send_reminders", *args, stdout=out)
        return out.getvalue()

    def test_sends_to_confirmed_within_24h(self):
        resp = self.make(hours_from_now=20)
        output = self.run_command()
        self.assertIn("Отправлено напоминаний: 1", output)
        self.assertEqual(len(mail.outbox), 1)
        letter = mail.outbox[0]
        self.assertEqual(letter.to, ["vol@example.com"])
        self.assertIn("Раздача еды", letter.subject)
        self.assertIn("ул. Токтогула, 1", letter.body)
        self.assertIn("+996 555", letter.body)
        resp.refresh_from_db()
        self.assertIsNotNone(resp.reminder_sent_at)

    def test_not_sent_twice(self):
        self.make(hours_from_now=20)
        self.run_command()
        self.run_command()
        self.assertEqual(len(mail.outbox), 1)

    def test_skips_wrong_cases(self):
        self.make(hours_from_now=30, title="Через 30 часов")  # ещё рано
        self.make(hours_from_now=-1, title="Уже началась")  # поздно
        self.make(hours_from_now=10, status=TaskResponse.Status.PENDING, title="Не подтверждён")
        self.make(hours_from_now=10, status=TaskResponse.Status.CANCELLED, title="Отменил")
        closed = self.make(hours_from_now=10, volunteer=self.vol2, title="Закрытая")
        closed.task.status = Task.Status.CLOSED
        closed.task.save()
        self.run_command()
        self.assertEqual(len(mail.outbox), 0)

    def test_dry_run_sends_nothing(self):
        self.make(hours_from_now=5)
        output = self.run_command("--dry-run")
        self.assertIn("vol@example.com", output)
        self.assertIn("Будет отправлено писем: 1", output)
        self.assertEqual(len(mail.outbox), 0)

    def test_one_failure_does_not_stop_others(self):
        self.make(hours_from_now=5)
        self.make(hours_from_now=6, volunteer=self.vol2, title="Вторая")
        real_send = services.send_reminder
        calls = []

        def flaky(response):
            calls.append(response.pk)
            if len(calls) == 1:
                raise OSError("SMTP недоступен")
            real_send(response)

        with mock.patch.object(services, "send_reminder", side_effect=flaky), self.assertLogs("tasks.services", "ERROR"):
            sent, failed = services.send_due_reminders()
        self.assertEqual((sent, failed), (1, 1))
        # не отправленное письмо уйдёт при следующем запуске
        self.assertEqual(services.responses_to_remind().count(), 1)

    def test_reschedule_resets_reminder(self):
        resp = self.make(hours_from_now=5)
        self.run_command()
        self.client.force_login(self.ngo)
        new_time = (timezone.now() + timedelta(hours=10)).isoformat()
        r = self.client.patch(
            f"/api/tasks/{resp.task.pk}/", {"starts_at": new_time}, content_type="application/json"
        )
        self.assertEqual(r.status_code, 200)
        resp.refresh_from_db()
        self.assertIsNone(resp.reminder_sent_at)
        self.run_command()
        self.assertEqual(len(mail.outbox), 2)
