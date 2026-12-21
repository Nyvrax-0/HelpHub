from datetime import timedelta
from unittest import mock

from django.utils import timezone
from rest_framework.test import APITestCase

from accounts.models import User
from tasks.models import Task, TaskPhoto, TaskResponse, VolunteerHours

PASSWORD = "Strong-pass-123"


class BaseAPITest(APITestCase):
    def setUp(self):
        self.ngo = User.objects.create_user("ngo", "ngo@example.com", PASSWORD, role=User.Role.NGO)
        self.other_ngo = User.objects.create_user("ngo2", "ngo2@example.com", PASSWORD, role=User.Role.NGO)
        self.vol = User.objects.create_user("vol", "vol@example.com", PASSWORD)
        self.vol2 = User.objects.create_user("vol2", "vol2@example.com", PASSWORD)
        self.task = self.make_task()

    def make_task(self, **kwargs):
        data = {"ngo": self.ngo, "title": "Раздача еды", "description": "Помочь", "city": "Бишкек",
                "starts_at": timezone.now() + timedelta(days=2), "volunteers_needed": 1}
        data.update(kwargs)
        return Task.objects.create(**data)

    def as_user(self, user):
        self.client.force_authenticate(user)


class AuthTests(BaseAPITest):
    def test_register_login_me(self):
        r = self.client.post("/api/auth/register/", {
            "username": "newngo", "email": "new@example.com", "password": PASSWORD, "role": "ngo", "city": "Ош",
        })
        self.assertEqual(r.status_code, 201, r.data)
        self.assertNotIn("password", r.data)

        r = self.client.post("/api/auth/login/", {"username": "newngo", "password": PASSWORD})
        self.assertEqual(r.status_code, 200)
        access = r.data["access"]
        self.assertIn("refresh", r.data)

        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")
        r = self.client.get("/api/auth/me/")
        self.assertEqual((r.data["username"], r.data["role"]), ("newngo", "ngo"))

    def test_register_weak_password(self):
        r = self.client.post("/api/auth/register/", {"username": "x", "email": "x@example.com", "password": "123"})
        self.assertEqual(r.status_code, 400)
        self.assertFalse(User.objects.filter(username="x").exists())

    def test_role_cannot_be_changed_via_me(self):
        self.as_user(self.vol)
        self.client.patch("/api/auth/me/", {"role": "ngo", "city": "Ош"})
        self.vol.refresh_from_db()
        self.assertEqual((self.vol.role, self.vol.city), ("volunteer", "Ош"))

    def test_me_requires_auth(self):
        self.assertEqual(self.client.get("/api/auth/me/").status_code, 401)


class TaskAPITests(BaseAPITest):
    def task_payload(self, **kwargs):
        data = {"title": "Субботник", "description": "Уборка", "city": "Бишкек",
                "starts_at": (timezone.now() + timedelta(days=3)).isoformat(), "volunteers_needed": 3}
        data.update(kwargs)
        return data

    def test_list_is_public_and_shows_only_open(self):
        self.make_task(title="Закрытая", status=Task.Status.CLOSED)
        r = self.client.get("/api/tasks/")
        self.assertEqual(r.status_code, 200)
        titles = [t["title"] for t in r.data["results"]]
        self.assertEqual(titles, ["Раздача еды"])

    def test_filters(self):
        self.make_task(title="В Оше", city="Ош", starts_at=timezone.now() + timedelta(days=10))
        r = self.client.get("/api/tasks/", {"city": "Ош"})
        self.assertEqual([t["title"] for t in r.data["results"]], ["В Оше"])
        day = timezone.localtime(self.task.starts_at).date().isoformat()
        r = self.client.get("/api/tasks/", {"date": day})
        self.assertEqual([t["title"] for t in r.data["results"]], ["Раздача еды"])
        r = self.client.get("/api/tasks/", {"date": "2026-13-45"})  # кривая дата игнорируется
        self.assertEqual(r.status_code, 200)

    def test_ngo_creates_task(self):
        self.as_user(self.ngo)
        r = self.client.post("/api/tasks/", self.task_payload())
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(r.data["ngo"]["username"], "ngo")
        self.assertEqual(r.data["confirmed_count"], 0)

    def test_volunteer_and_anonymous_cannot_create(self):
        self.as_user(self.vol)
        self.assertEqual(self.client.post("/api/tasks/", self.task_payload()).status_code, 403)
        self.client.force_authenticate(None)
        self.assertEqual(self.client.post("/api/tasks/", self.task_payload()).status_code, 401)

    def test_create_validation(self):
        self.as_user(self.ngo)
        past = (timezone.now() - timedelta(days=1)).isoformat()
        self.assertEqual(self.client.post("/api/tasks/", self.task_payload(starts_at=past)).status_code, 400)
        self.assertEqual(self.client.post("/api/tasks/", self.task_payload(volunteers_needed=0)).status_code, 400)

    def test_only_owner_edits_and_deletes(self):
        url = f"/api/tasks/{self.task.pk}/"
        self.as_user(self.other_ngo)
        self.assertEqual(self.client.patch(url, {"title": "Взлом"}).status_code, 403)
        self.assertEqual(self.client.delete(url).status_code, 403)
        self.as_user(self.ngo)
        r = self.client.patch(url, {"status": "closed"})
        self.assertEqual((r.status_code, r.data["status"]), (200, "closed"))
        self.assertEqual(self.client.delete(url).status_code, 204)

    def test_my_tasks(self):
        self.make_task(ngo=self.other_ngo, title="Чужая")
        TaskResponse.objects.create(task=self.task, volunteer=self.vol)
        self.as_user(self.ngo)
        r = self.client.get("/api/tasks/my/")
        self.assertEqual([(t["title"], t["pending_count"]) for t in r.data["results"]], [("Раздача еды", 1)])
        self.as_user(self.vol)
        self.assertEqual(self.client.get("/api/tasks/my/").status_code, 403)


class ResponseAPITests(BaseAPITest):
    def respond(self, user, task=None):
        self.as_user(user)
        return self.client.post(f"/api/tasks/{(task or self.task).pk}/respond/")

    def test_respond_flow(self):
        r = self.respond(self.vol)
        self.assertEqual(r.status_code, 201)
        self.assertEqual(r.data["status"], "pending")
        # второй раз — 400 с понятным текстом
        r = self.respond(self.vol)
        self.assertEqual(r.status_code, 400)
        self.assertIn("уже откликнулись", r.data["detail"])
        self.assertEqual(TaskResponse.objects.count(), 1)

    def test_ngo_cannot_respond(self):
        self.assertEqual(self.respond(self.ngo).status_code, 403)

    def test_respond_closed_task(self):
        self.task.status = Task.Status.CLOSED
        self.task.save()
        self.assertEqual(self.respond(self.vol).status_code, 400)

    def test_cancel_and_respond_again(self):
        rid = self.respond(self.vol).data["id"]
        r = self.client.post(f"/api/responses/{rid}/cancel/")
        self.assertEqual(r.data["status"], "cancelled")
        self.assertEqual(self.respond(self.vol).data["status"], "pending")

    def test_volunteer_sees_only_own_responses(self):
        self.respond(self.vol)
        other = self.respond(self.vol2).data["id"]
        self.as_user(self.vol)
        r = self.client.get("/api/responses/")
        self.assertEqual([x["volunteer"]["username"] for x in r.data["results"]], ["vol"])
        self.assertEqual(self.client.post(f"/api/responses/{other}/cancel/").status_code, 404)

    def test_filter_responses_by_task(self):
        other_task = self.make_task(title="Другая")
        self.respond(self.vol)
        self.respond(self.vol, other_task)
        r = self.client.get("/api/responses/", {"task": other_task.pk})
        self.assertEqual([x["task"]["title"] for x in r.data["results"]], ["Другая"])

    def test_ngo_confirms_rejects_and_limit(self):
        r1 = self.respond(self.vol).data["id"]
        r2 = self.respond(self.vol2).data["id"]
        self.as_user(self.ngo)
        self.assertEqual(self.client.get(f"/api/tasks/{self.task.pk}/responses/").status_code, 200)
        self.assertEqual(self.client.post(f"/api/responses/{r1}/confirm/").data["status"], "confirmed")
        # нужен 1 волонтёр — второго подтвердить нельзя
        r = self.client.post(f"/api/responses/{r2}/confirm/")
        self.assertEqual(r.status_code, 400)
        self.assertEqual(self.client.post(f"/api/responses/{r2}/reject/").data["status"], "rejected")

    def test_other_ngo_cannot_touch_responses(self):
        rid = self.respond(self.vol).data["id"]
        self.as_user(self.other_ngo)
        self.assertEqual(self.client.post(f"/api/responses/{rid}/confirm/").status_code, 404)
        self.assertEqual(self.client.get(f"/api/tasks/{self.task.pk}/responses/").status_code, 403)

    def test_volunteer_cannot_confirm_own_response(self):
        rid = self.respond(self.vol).data["id"]
        self.assertEqual(self.client.post(f"/api/responses/{rid}/confirm/").status_code, 403)


class HoursAPITests(BaseAPITest):
    def setUp(self):
        super().setUp()
        self.task.starts_at = timezone.now() - timedelta(days=1)  # задача уже прошла
        self.task.save()
        self.resp = TaskResponse.objects.create(task=self.task, volunteer=self.vol, status="confirmed")
        self.url = f"/api/responses/{self.resp.pk}/hours/"

    def test_ngo_sets_and_edits_hours(self):
        self.as_user(self.ngo)
        r = self.client.post(self.url, {"attended": True, "hours": "3.5"})
        self.assertEqual((r.status_code, r.data["hours"]), (200, "3.5"))
        self.client.post(self.url, {"attended": True, "hours": "4"})
        self.assertEqual(VolunteerHours.objects.get().hours, 4)

    def test_not_attended_is_zero(self):
        self.as_user(self.ngo)
        r = self.client.post(self.url, {"attended": False})
        self.assertEqual(r.data["hours"], "0.0")

    def test_hours_validation_and_timing(self):
        self.as_user(self.ngo)
        self.assertEqual(self.client.post(self.url, {"attended": True, "hours": "30"}).status_code, 400)
        self.assertEqual(self.client.post(self.url, {"attended": True}).status_code, 400)
        self.task.starts_at = timezone.now() + timedelta(days=1)
        self.task.save()
        self.assertEqual(self.client.post(self.url, {"attended": True, "hours": "2"}).status_code, 400)
        self.assertFalse(VolunteerHours.objects.exists())

    def test_volunteer_cannot_set_own_hours(self):
        self.as_user(self.vol)
        self.assertEqual(self.client.post(self.url, {"attended": True, "hours": "8"}).status_code, 403)

    def test_my_hours(self):
        VolunteerHours.objects.create(response=self.resp, attended=True, hours=3.5)
        self.as_user(self.vol)
        r = self.client.get("/api/hours/")
        self.assertEqual(r.data["total"], "3.5")
        self.assertEqual(r.data["results"][0]["task"]["title"], "Раздача еды")
        self.as_user(self.ngo)
        self.assertEqual(self.client.get("/api/hours/").status_code, 403)


class PhotoAPITests(BaseAPITest):
    @staticmethod
    def image(name="photo.png", size=(2400, 1200), fmt="PNG"):
        from io import BytesIO

        from django.core.files.uploadedfile import SimpleUploadedFile
        from PIL import Image

        buf = BytesIO()
        Image.new("RGB", size, (30, 120, 200)).save(buf, fmt)
        return SimpleUploadedFile(name, buf.getvalue(), content_type="image/png")

    def upload(self, task=None, file=None):
        task = task or self.task
        return self.client.post(f"/api/tasks/{task.id}/photos/", {"image": file or self.image()}, format="multipart")

    def test_owner_uploads_photo_it_is_compressed_and_shown_in_task(self):
        self.as_user(self.ngo)
        r = self.upload()
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual((r.data["width"], r.data["height"]), (1600, 800))  # уменьшено до 1600 по длинной стороне
        self.assertTrue(r.data["url"].endswith(f"/api/photos/{r.data['id']}.jpg"))

        task = self.client.get(f"/api/tasks/{self.task.id}/").data
        self.assertEqual([p["id"] for p in task["photos"]], [r.data["id"]])
        listed = self.client.get("/api/tasks/").data["results"][0]
        self.assertEqual(len(listed["photos"]), 1)

        self.client.logout()
        img = self.client.get(f"/api/photos/{r.data['id']}.jpg")  # картинку видит любой
        self.assertEqual(img.status_code, 200)
        self.assertEqual(img["Content-Type"], "image/jpeg")
        self.assertTrue(img.content.startswith(b"\xff\xd8"))  # это JPEG

    def test_only_owner_can_upload(self):
        self.as_user(self.other_ngo)
        self.assertEqual(self.upload().status_code, 403)
        self.as_user(self.vol)
        self.assertEqual(self.upload().status_code, 403)
        self.client.logout()
        self.assertEqual(self.upload().status_code, 401)
        self.assertFalse(TaskPhoto.objects.exists())

    def test_not_an_image_is_rejected(self):
        from django.core.files.uploadedfile import SimpleUploadedFile

        self.as_user(self.ngo)
        r = self.upload(file=SimpleUploadedFile("x.png", b"not an image", content_type="image/png"))
        self.assertEqual(r.status_code, 400)

    def test_photo_limit(self):
        self.as_user(self.ngo)
        for _ in range(6):
            self.assertEqual(self.upload(file=self.image(size=(50, 50))).status_code, 201)
        r = self.upload(file=self.image(size=(50, 50)))
        self.assertEqual(r.status_code, 400)
        self.assertIn("6 фото", r.data["detail"])

    def test_delete_only_by_owner(self):
        self.as_user(self.ngo)
        photo_id = self.upload().data["id"]
        self.as_user(self.other_ngo)
        self.assertEqual(self.client.delete(f"/api/photos/{photo_id}/").status_code, 404)
        self.as_user(self.ngo)
        self.assertEqual(self.client.delete(f"/api/photos/{photo_id}/").status_code, 204)
        self.assertEqual(self.client.get(f"/api/photos/{photo_id}.jpg").status_code, 404)


class CommunityAPITests(BaseAPITest):
    """Профиль, аватар, карта, отзывы и бейджи."""

    def started_with_hours(self, hours=4):
        task = self.make_task(starts_at=timezone.now() - timedelta(hours=5))
        resp = TaskResponse.objects.create(task=task, volunteer=self.vol, status=TaskResponse.Status.CONFIRMED)
        VolunteerHours.objects.create(response=resp, attended=True, hours=hours)
        return task, resp

    def test_profile_update_and_public_profile_hides_contacts(self):
        self.as_user(self.ngo)
        r = self.client.patch("/api/auth/me/", {"about": "Кормим людей", "website": "https://fond.kg"})
        self.assertEqual(r.status_code, 200, r.data)
        self.client.logout()
        p = self.client.get(f"/api/users/{self.ngo.id}/").data
        self.assertEqual(p["about"], "Кормим людей")
        self.assertEqual(p["stats"]["tasks_total"], 1)
        self.assertNotIn("email", p)
        self.assertNotIn("phone", p)
        self.assertEqual(p["badges"], [])

    def test_avatar_upload_and_delete(self):
        self.as_user(self.ngo)
        r = self.client.post("/api/auth/me/avatar/", {"image": PhotoAPITests.image(size=(900, 500))}, format="multipart")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertIn(f"/api/users/{self.ngo.id}/avatar.jpg?v=1", r.data["avatar_url"])
        img = self.client.get(f"/api/users/{self.ngo.id}/avatar.jpg")
        self.assertEqual(img.status_code, 200)
        from io import BytesIO

        from PIL import Image
        self.assertEqual(Image.open(BytesIO(img.content)).size, (400, 400))  # квадрат
        self.assertIsNone(self.client.delete("/api/auth/me/avatar/").data["avatar_url"])
        self.assertEqual(self.client.get(f"/api/users/{self.ngo.id}/avatar.jpg").status_code, 404)

    def test_task_coordinates_and_map(self):
        self.as_user(self.ngo)
        base = {"title": "T", "description": "D", "city": "Бишкек",
                "starts_at": (timezone.now() + timedelta(days=1)).isoformat(), "volunteers_needed": 2}
        r = self.client.post("/api/tasks/", {**base, "latitude": "42.874600", "longitude": "74.569800"}, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(self.client.post("/api/tasks/", {**base, "latitude": "42.87"}, format="json").status_code, 400)
        self.assertEqual(self.client.post("/api/tasks/", {**base, "latitude": "95", "longitude": "10"}, format="json").status_code, 400)
        r2 = self.client.patch(f"/api/tasks/{r.data['id']}/", {"title_ky": "Тамак таратуу", "description_ky": "Сүрөттөмө", "title_en": "Food"}, format="json")
        self.assertEqual(r2.data["title_ky"], "Тамак таратуу")
        self.assertEqual(r2.data["title_en"], "Food")
        self.assertEqual(r2.data["title"], "T")  # русский остаётся
        on_map = self.client.get("/api/tasks/map/").data
        self.assertEqual([t["id"] for t in on_map], [r.data["id"]])  # self.task без координат на карту не попал
        self.assertEqual(len(self.client.get(f"/api/tasks/?ngo={self.ngo.id}").data["results"]), 2)
        self.assertEqual(len(self.client.get(f"/api/tasks/?ngo={self.other_ngo.id}").data["results"]), 0)

    def test_reviews_both_sides_and_rules(self):
        task, resp = self.started_with_hours()
        self.as_user(self.ngo)
        r = self.client.post(f"/api/responses/{resp.id}/review/", {"rating": 5, "text": "Молодец"})
        self.assertEqual(r.status_code, 200, r.data)
        r = self.client.post(f"/api/responses/{resp.id}/review/", {"rating": 4})  # повторно — меняет
        self.assertEqual(r.data["rating"], 4)
        self.as_user(self.vol)
        self.assertEqual(self.client.post(f"/api/responses/{resp.id}/review/", {"rating": 5}).status_code, 200)
        data = self.client.get(f"/api/responses/{resp.id}/").data
        self.assertEqual(data["reviews"]["by_ngo"]["rating"], 4)
        self.assertEqual(data["reviews"]["by_volunteer"]["rating"], 5)
        self.assertEqual(self.client.get(f"/api/users/{self.vol.id}/").data["rating"], {"avg": 4.0, "count": 1})
        self.assertEqual(self.client.get(f"/api/users/{self.ngo.id}/").data["reviews"][0]["task"]["id"], task.id)
        # нельзя: оценка вне 1–5, до начала задачи, чужой отклик
        self.assertEqual(self.client.post(f"/api/responses/{resp.id}/review/", {"rating": 6}).status_code, 400)
        future = TaskResponse.objects.create(task=self.task, volunteer=self.vol, status=TaskResponse.Status.CONFIRMED)
        r = self.client.post(f"/api/responses/{future.id}/review/", {"rating": 5})
        self.assertEqual(r.status_code, 400)
        self.assertIn("после начала", r.data["detail"])
        self.as_user(self.other_ngo)
        self.assertEqual(self.client.post(f"/api/responses/{resp.id}/review/", {"rating": 1}).status_code, 404)

    def test_badges_in_hours(self):
        self.started_with_hours(hours=12)
        self.as_user(self.vol)
        badges = {b["code"]: b for b in self.client.get("/api/hours/").data["badges"]}
        self.assertTrue(badges["first_task"]["earned"])
        self.assertTrue(badges["hours_10"]["earned"])
        self.assertFalse(badges["hours_25"]["earned"])
        self.assertEqual(badges["hours_25"]["progress"], 12.0)
        self.assertFalse(badges["top_rated"]["earned"])
        profile = self.client.get(f"/api/users/{self.vol.id}/").data
        self.assertEqual(profile["stats"]["tasks_done"], 1)
        self.assertEqual(len(profile["badges"]), 8)


class LeaderboardTests(BaseAPITest):
    """Рейтинг волонтёров по часам."""

    def add(self, volunteer, hours, starts_at=None, attended=True):
        task = self.make_task(starts_at=starts_at or timezone.now() - timedelta(minutes=1))
        resp = TaskResponse.objects.create(task=task, volunteer=volunteer, status=TaskResponse.Status.CONFIRMED)
        VolunteerHours.objects.create(response=resp, attended=attended, hours=hours)
        return resp

    def person(self, name):
        return User.objects.create_user(name, f"{name}@test.kg", "x", role="volunteer")

    def test_order_ties_and_my_place(self):
        a, b, c = self.person("a1"), self.person("b1"), self.person("c1")
        self.add(a, 5)
        self.add(a, 4)
        self.add(b, 3)
        self.add(c, 3)
        self.add(self.vol, 1)
        self.add(self.person("absent"), 0, attended=False)  # не пришёл — в рейтинге его нет
        data = self.client.get("/api/leaderboard/").data
        rows = [(r["place"], r["volunteer"]["username"], float(r["hours"]), r["tasks_done"]) for r in data["results"]]
        self.assertEqual(rows, [(1, "a1", 9.0, 2), (2, "b1", 3.0, 1), (2, "c1", 3.0, 1), (4, self.vol.username, 1.0, 1)])
        self.assertIsNone(data["me"])  # гость
        self.assertNotIn("email", data["results"][0]["volunteer"])
        self.as_user(self.vol)
        self.assertEqual(self.client.get("/api/leaderboard/").data["me"]["place"], 4)

    def test_month_uses_task_date(self):
        old = self.person("old1")
        self.add(old, 20, starts_at=timezone.now() - timedelta(days=40))
        self.add(self.vol, 2)
        month = self.client.get("/api/leaderboard/?period=month").data
        self.assertEqual([r["volunteer"]["username"] for r in month["results"]], [self.vol.username])
        self.assertEqual(self.client.get("/api/leaderboard/?period=oops").data["period"], "all")

    def test_me_below_top(self):
        self.add(self.person("a1"), 5)
        self.add(self.vol, 1)
        self.as_user(self.vol)
        with mock.patch("tasks.leaderboard.TOP", 1):
            data = self.client.get("/api/leaderboard/").data
        self.assertEqual(len(data["results"]), 1)
        self.assertEqual((data["total"], data["me"]["place"]), (2, 2))


class AutoTranslateTests(BaseAPITest):
    """Новая задача сама получает кыргызский и английский текст (переводчик подменён)."""

    def setUp(self):
        super().setUp()
        fake = lambda text, lang: f"[{lang}] {text}"  # noqa: E731
        for target, value in (("tasks.translate.enabled", lambda: True), ("tasks.translate._call", fake)):
            patcher = mock.patch(target, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.as_user(self.ngo)
        self.base = {"title": "Уборка", "description": "Собираем мусор.", "city": "Бишкек",
                     "starts_at": (timezone.now() + timedelta(days=1)).isoformat()}

    def test_create_fills_translations_but_keeps_manual(self):
        r = self.client.post("/api/tasks/", {**self.base, "title_en": "My title"}, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        task = Task.objects.get(pk=r.data["id"])
        self.assertEqual(task.title_ky, "[ky] Уборка")
        self.assertEqual(task.description_en, "[en] Собираем мусор.")
        self.assertEqual(task.title_en, "My title")  # свой перевод не трогаем
        self.assertEqual(self.client.get(f"/api/tasks/{task.id}/").data["title_ky"], "[ky] Уборка")

    def test_changed_russian_text_is_retranslated(self):
        task_id = self.client.post("/api/tasks/", self.base, format="json").data["id"]
        self.client.patch(f"/api/tasks/{task_id}/", {"title": "Посадка деревьев"}, format="json")
        task = Task.objects.get(pk=task_id)
        self.assertEqual(task.title_en, "[en] Посадка деревьев")
        self.assertEqual(task.description_en, "[en] Собираем мусор.")  # описание не меняли

    def test_translator_failure_keeps_task(self):
        with mock.patch("tasks.translate._call", side_effect=OSError("offline")):
            r = self.client.post("/api/tasks/", self.base, format="json")
        self.assertEqual(r.status_code, 201)
        self.assertEqual(Task.objects.get(pk=r.data["id"]).title_ky, "")


class DocsTests(APITestCase):
    def test_swagger_and_schema_open(self):
        self.assertEqual(self.client.get("/api/docs/").status_code, 200)
        self.assertEqual(self.client.get("/api/schema/").status_code, 200)
