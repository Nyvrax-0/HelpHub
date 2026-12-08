from django.contrib.auth.password_validation import validate_password
from django.utils import timezone
from drf_spectacular.utils import extend_schema_field
from django.urls import reverse
from rest_framework import serializers

from accounts.models import User
from tasks.models import Task, TaskPhoto, TaskResponse, VolunteerHours

# ---------- Пользователи ----------


class UserSerializer(serializers.ModelSerializer):
    """Профиль текущего пользователя (/api/auth/me/). Роль после регистрации не меняется."""

    class Meta:
        model = User
        fields = ("id", "username", "email", "role", "city", "phone")
        read_only_fields = ("id", "username", "role")


class RegisterSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True, style={"input_type": "password"})

    class Meta:
        model = User
        fields = ("id", "username", "email", "password", "role", "city", "phone")
        read_only_fields = ("id",)

    def validate(self, attrs):
        # стандартные проверки пароля Django (длина, «слишком простой» и т.д.)
        validate_password(attrs["password"], user=User(username=attrs.get("username"), email=attrs.get("email")))
        return attrs

    def create(self, validated_data):
        return User.objects.create_user(**validated_data)  # create_user сам хеширует пароль


class NGOShortSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ("id", "username", "city")


class VolunteerShortSerializer(serializers.ModelSerializer):
    """Волонтёр в списке откликов: НКО видит контакты, чтобы связаться."""

    class Meta:
        model = User
        fields = ("id", "username", "email", "phone", "city")


# ---------- Задачи ----------


class TaskPhotoSerializer(serializers.ModelSerializer):
    url = serializers.SerializerMethodField(help_text="Адрес картинки (JPEG)")

    class Meta:
        model = TaskPhoto
        fields = ("id", "url", "width", "height")

    def get_url(self, obj) -> str:
        path = reverse("api-photo", args=[obj.pk])
        request = self.context.get("request")
        return request.build_absolute_uri(path) if request else path


class PhotoUploadSerializer(serializers.Serializer):
    image = serializers.ImageField(help_text="Фото объекта: JPG, PNG или WEBP, до 10 МБ")


class TaskSerializer(serializers.ModelSerializer):
    ngo = NGOShortSerializer(read_only=True)
    confirmed_count = serializers.SerializerMethodField(help_text="Сколько волонтёров уже подтверждено")
    volunteers_needed = serializers.IntegerField(min_value=1, default=1)
    photos = TaskPhotoSerializer(many=True, read_only=True)

    class Meta:
        model = Task
        fields = (
            "id", "ngo", "title", "description", "city", "address", "starts_at",
            "volunteers_needed", "confirmed_count", "status", "created_at", "photos",
        )
        read_only_fields = ("id", "ngo", "created_at")

    def get_confirmed_count(self, obj) -> int:
        # в списках считаем заранее одним запросом (annotate «confirmed»), иначе — отдельным запросом
        confirmed = getattr(obj, "confirmed", None)
        return obj.confirmed_count if confirmed is None else confirmed

    def validate_starts_at(self, value):
        # дату в прошлом нельзя ставить новой задаче и при переносе существующей
        changed = self.instance is None or value != self.instance.starts_at
        if changed and value < timezone.now():
            raise serializers.ValidationError("Дата начала не может быть в прошлом.")
        return value


class TaskShortSerializer(serializers.ModelSerializer):
    ngo = NGOShortSerializer(read_only=True)

    class Meta:
        model = Task
        fields = ("id", "title", "city", "starts_at", "status", "ngo")


class MyTaskSerializer(TaskSerializer):
    """Задача НКО в «Мои задачи»: плюс сколько откликов ждут ответа."""

    pending_count = serializers.IntegerField(read_only=True)

    class Meta(TaskSerializer.Meta):
        fields = TaskSerializer.Meta.fields + ("pending_count",)


# ---------- Отклики и часы ----------


class HoursSerializer(serializers.ModelSerializer):
    class Meta:
        model = VolunteerHours
        fields = ("attended", "hours", "updated_at")


class TaskResponseSerializer(serializers.ModelSerializer):
    task = TaskShortSerializer(read_only=True)
    volunteer = VolunteerShortSerializer(read_only=True)
    hours = serializers.SerializerMethodField()

    class Meta:
        model = TaskResponse
        fields = ("id", "task", "volunteer", "status", "hours", "created_at", "updated_at")
        read_only_fields = fields

    @extend_schema_field(HoursSerializer(allow_null=True))
    def get_hours(self, obj):
        record = getattr(obj, "hours", None)  # часов может ещё не быть
        return HoursSerializer(record).data if record else None


class HoursInputSerializer(serializers.Serializer):
    """Что присылает НКО, отмечая часы."""

    attended = serializers.BooleanField(help_text="Пришёл ли волонтёр")
    hours = serializers.DecimalField(
        max_digits=4, decimal_places=1, required=False, allow_null=True,
        help_text="Сколько часов отработал (если не пришёл — можно не присылать, будет 0)",
    )


class VolunteerHoursSerializer(serializers.ModelSerializer):
    task = TaskShortSerializer(source="response.task", read_only=True)

    class Meta:
        model = VolunteerHours
        fields = ("id", "task", "attended", "hours", "updated_at")


class MyHoursSerializer(serializers.Serializer):
    total = serializers.DecimalField(max_digits=8, decimal_places=1, help_text="Всего часов")
    results = VolunteerHoursSerializer(many=True)
