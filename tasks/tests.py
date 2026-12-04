from datetime import timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import User

from .models import Task, TaskResponse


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
