from django import forms
from django.utils import timezone

from accounts.forms import style_fields

from .models import Task, VolunteerHours


class TaskForm(forms.ModelForm):
    class Meta:
        model = Task
        fields = ("title", "description", "city", "address", "starts_at", "volunteers_needed")
        widgets = {
            "description": forms.Textarea(attrs={"rows": 5}),
            # календарь с выбором даты и времени прямо в браузере
            "starts_at": forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M"),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        style_fields(self)

    def clean_starts_at(self):
        starts_at = self.cleaned_data["starts_at"]
        if starts_at < timezone.now():
            raise forms.ValidationError("Дата начала не может быть в прошлом.")
        return starts_at

    def clean_volunteers_needed(self):
        count = self.cleaned_data["volunteers_needed"]
        if count < 1:
            raise forms.ValidationError("Нужен хотя бы один волонтёр.")
        return count


class HoursForm(forms.ModelForm):
    """НКО отмечает: пришёл ли волонтёр и сколько часов отработал."""

    class Meta:
        model = VolunteerHours
        fields = ("attended", "hours")

    def clean(self):
        cleaned = super().clean()
        attended = cleaned.get("attended")
        hours = cleaned.get("hours")
        if not attended:
            cleaned["hours"] = 0  # не пришёл — значит 0 часов
        elif hours is None or hours <= 0:
            self.add_error("hours", "Если волонтёр пришёл, укажите, сколько часов он отработал.")
        elif hours > 24:
            self.add_error("hours", "Больше 24 часов за одну задачу не бывает.")
        return cleaned
