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
    city = models.CharField("Город", max_length=100)
    address = models.CharField("Адрес", max_length=255, blank=True)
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
