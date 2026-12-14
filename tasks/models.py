from django.conf import settings
from django.db import models
from django.urls import reverse


class Task(models.Model):
    """Задача, которую НКО публикует для волонтёров."""

    class Status(models.TextChoices):
        OPEN = "open", "Открыта"
        CLOSED = "closed", "Закрыта"

    ngo = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="tasks",
        verbose_name="НКО",
        limit_choices_to={"role": "ngo"},  # в админке можно выбрать только НКО
    )
    title = models.CharField("Название", max_length=200)
    description = models.TextField("Описание")
    # переводы (необязательно): фронтенд показывает их, когда выбран язык «Кыр» или «Eng»
    title_ky = models.CharField("Название (кыргызча)", max_length=200, blank=True)
    description_ky = models.TextField("Описание (кыргызча)", blank=True)
    title_en = models.CharField("Название (English)", max_length=200, blank=True)
    description_en = models.TextField("Описание (English)", blank=True)
    city = models.CharField("Город", max_length=100)
    address = models.CharField("Адрес", max_length=255, blank=True)
    # точка на карте (НКО ставит при создании задачи); пусто — задачи нет на общей карте
    latitude = models.DecimalField("Широта", max_digits=9, decimal_places=6, null=True, blank=True)
    longitude = models.DecimalField("Долгота", max_digits=9, decimal_places=6, null=True, blank=True)
    starts_at = models.DateTimeField("Когда начинается")
    volunteers_needed = models.PositiveIntegerField("Сколько нужно волонтёров", default=1)
    status = models.CharField("Статус", max_length=20, choices=Status.choices, default=Status.OPEN)
    created_at = models.DateTimeField("Создана", auto_now_add=True)

    class Meta:
        verbose_name = "Задача"
        verbose_name_plural = "Задачи"
        ordering = ["starts_at"]  # ближайшие задачи первыми

    def __str__(self):
        return self.title

    def get_absolute_url(self):
        return reverse("task_detail", args=[self.pk])

    @property
    def confirmed_count(self):
        return self.responses.filter(status=TaskResponse.Status.CONFIRMED).count()

    @property
    def is_full(self):
        """Набрали нужное число волонтёров."""
        return self.confirmed_count >= self.volunteers_needed


class TaskResponse(models.Model):
    """Отклик волонтёра на задачу («Я помогу»)."""

    class Status(models.TextChoices):
        PENDING = "pending", "Ждёт ответа"
        CONFIRMED = "confirmed", "Подтверждён"
        REJECTED = "rejected", "Отклонён"
        CANCELLED = "cancelled", "Отменён"

    task = models.ForeignKey(Task, on_delete=models.CASCADE, related_name="responses", verbose_name="Задача")
    volunteer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="task_responses",
        verbose_name="Волонтёр",
        limit_choices_to={"role": "volunteer"},
    )
    status = models.CharField("Статус", max_length=20, choices=Status.choices, default=Status.PENDING)
    created_at = models.DateTimeField("Создан", auto_now_add=True)
    updated_at = models.DateTimeField("Изменён", auto_now=True)
    # когда отправили письмо-напоминание (пусто — ещё не отправляли)
    reminder_sent_at = models.DateTimeField("Напоминание отправлено", null=True, blank=True)

    class Meta:
        verbose_name = "Отклик"
        verbose_name_plural = "Отклики"
        ordering = ["created_at"]
        constraints = [
            # один волонтёр — один отклик на задачу (защита от двойного отклика на уровне базы)
            models.UniqueConstraint(fields=["task", "volunteer"], name="unique_response_per_task"),
        ]

    def __str__(self):
        return f"{self.volunteer} → {self.task}"

    @property
    def is_active(self):
        """Отклик «в силе»: ждёт ответа или подтверждён."""
        return self.status in (self.Status.PENDING, self.Status.CONFIRMED)


class VolunteerHours(models.Model):
    """Часы: после задачи НКО отмечает, пришёл ли волонтёр и сколько часов отработал."""

    response = models.OneToOneField(
        TaskResponse, on_delete=models.CASCADE, related_name="hours", verbose_name="Отклик"
    )
    attended = models.BooleanField("Пришёл", default=True)
    hours = models.DecimalField("Часов", max_digits=4, decimal_places=1, default=0)  # например 2.5
    updated_at = models.DateTimeField("Отмечено", auto_now=True)

    class Meta:
        verbose_name = "Часы волонтёра"
        verbose_name_plural = "Часы волонтёров"

    def __str__(self):
        return f"{self.response.volunteer}: {self.hours} ч ({self.response.task})"


class TaskPhoto(models.Model):
    """Фото объекта к задаче: где будут работать волонтёры.

    Картинку храним прямо в базе (сжатый JPEG): на бесплатном хостинге файлы на диске
    пропадают при каждом перезапуске, а база остаётся.
    """

    task = models.ForeignKey(Task, on_delete=models.CASCADE, related_name="photos", verbose_name="Задача")
    data = models.BinaryField("Картинка (JPEG)")
    width = models.PositiveIntegerField("Ширина", default=0)
    height = models.PositiveIntegerField("Высота", default=0)
    created_at = models.DateTimeField("Загружено", auto_now_add=True)

    class Meta:
        verbose_name = "Фото объекта"
        verbose_name_plural = "Фото объекта"
        ordering = ["created_at", "id"]

    def __str__(self):
        return f"Фото #{self.pk} — {self.task}"


class Review(models.Model):
    """Отзыв после задачи: НКО оценивает волонтёра, волонтёр — НКО. Один отзыв от каждой стороны на отклик."""

    response = models.ForeignKey(TaskResponse, on_delete=models.CASCADE, related_name="reviews", verbose_name="Отклик")
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="reviews_written", verbose_name="Автор"
    )
    target = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="reviews_received", verbose_name="О ком"
    )
    rating = models.PositiveSmallIntegerField("Оценка (1–5)")
    text = models.TextField("Текст", blank=True, max_length=1000)
    created_at = models.DateTimeField("Создан", auto_now_add=True)
    updated_at = models.DateTimeField("Изменён", auto_now=True)

    class Meta:
        verbose_name = "Отзыв"
        verbose_name_plural = "Отзывы"
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(fields=["response", "author"], name="unique_review_per_side"),
            models.CheckConstraint(condition=models.Q(rating__gte=1, rating__lte=5), name="review_rating_1_5"),
        ]

    def __str__(self):
        return f"{self.author} → {self.target}: {self.rating}★"
