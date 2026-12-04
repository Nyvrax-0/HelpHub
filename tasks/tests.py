from datetime import timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import User

from .models import Task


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
