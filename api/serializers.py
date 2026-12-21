from django.contrib.auth.password_validation import validate_password
from django.utils import timezone
from drf_spectacular.utils import extend_schema_field
from django.urls import reverse
from rest_framework import serializers

from accounts.models import User
from tasks.models import Review, Task, TaskPhoto, TaskResponse, VolunteerHours
from tasks.services import rating_of

# ---------- Пользователи ----------


def absolute(request, path):
    return request.build_absolute_uri(path) if request else path


def avatar_url(user, request):
    """Адрес аватара/логотипа или None. ?v= меняется после загрузки нового — браузер не покажет старый из кеша."""
    if not user.avatar_version or user.avatar is None:
        return None
    return absolute(request, reverse("api-avatar", args=[user.pk]) + f"?v={user.avatar_version}")


class AvatarMixin(serializers.Serializer):
    avatar_url = serializers.SerializerMethodField(help_text="Аватар или логотип (JPEG) или null")

    def get_avatar_url(self, obj) -> str | None:
        return avatar_url(obj, self.context.get("request"))


class RatingSerializer(serializers.Serializer):
    avg = serializers.FloatField(allow_null=True, help_text="Средняя оценка 1–5 или null, если отзывов нет")
    count = serializers.IntegerField()


class UserSerializer(AvatarMixin, serializers.ModelSerializer):
    """Профиль текущего пользователя (/api/auth/me/). Роль после регистрации не меняется."""

    class Meta:
        model = User
        fields = ("id", "username", "email", "role", "city", "phone", "about", "website", "avatar_url")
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


class NGOShortSerializer(AvatarMixin, serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ("id", "username", "city", "avatar_url")


class VolunteerShortSerializer(AvatarMixin, serializers.ModelSerializer):
    """Волонтёр в списке откликов: НКО видит контакты и рейтинг, чтобы решить и связаться."""

    rating = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = ("id", "username", "email", "phone", "city", "avatar_url", "rating")

    @extend_schema_field(RatingSerializer)
    def get_rating(self, obj):
        return rating_of(obj)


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
            "id", "ngo", "title", "description", "title_ky", "description_ky", "title_en", "description_en", "city", "address", "starts_at",
            "volunteers_needed", "confirmed_count", "status", "created_at", "photos", "latitude", "longitude",
        )
        read_only_fields = ("id", "ngo", "created_at")

    def get_confirmed_count(self, obj) -> int:
        # в списках считаем заранее одним запросом (annotate «confirmed»), иначе — отдельным запросом
        confirmed = getattr(obj, "confirmed", None)
        return obj.confirmed_count if confirmed is None else confirmed

    def validate(self, attrs):
        lat = attrs.get("latitude", getattr(self.instance, "latitude", None))
        lng = attrs.get("longitude", getattr(self.instance, "longitude", None))
        if (lat is None) != (lng is None):
            raise serializers.ValidationError({"latitude": "Укажите обе координаты или ни одной."})
        if lat is not None and not (-90 <= lat <= 90 and -180 <= lng <= 180):
            raise serializers.ValidationError({"latitude": "Координаты вне допустимого диапазона."})
        return attrs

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
        fields = ("id", "title", "title_ky", "title_en", "city", "starts_at", "status", "ngo")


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


class ReviewShortSerializer(serializers.ModelSerializer):
    class Meta:
        model = Review
        fields = ("id", "rating", "text", "created_at", "updated_at")


class ResponseReviewsSerializer(serializers.Serializer):
    by_ngo = ReviewShortSerializer(allow_null=True, help_text="Отзыв НКО о волонтёре")
    by_volunteer = ReviewShortSerializer(allow_null=True, help_text="Отзыв волонтёра об НКО")


class TaskResponseSerializer(serializers.ModelSerializer):
    task = TaskShortSerializer(read_only=True)
    volunteer = VolunteerShortSerializer(read_only=True)
    hours = serializers.SerializerMethodField()
    reviews = serializers.SerializerMethodField()

    class Meta:
        model = TaskResponse
        fields = ("id", "task", "volunteer", "status", "hours", "reviews", "created_at", "updated_at")
        read_only_fields = fields

    @extend_schema_field(ResponseReviewsSerializer)
    def get_reviews(self, obj):
        found = {"by_ngo": None, "by_volunteer": None}
        for review in obj.reviews.all():
            key = "by_volunteer" if review.author_id == obj.volunteer_id else "by_ngo"
            found[key] = ReviewShortSerializer(review).data
        return found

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


class BadgeSerializer(serializers.Serializer):
    code = serializers.CharField(help_text="first_task, tasks_5, tasks_10, hours_10, hours_25, hours_50, hours_100, top_rated")
    kind = serializers.CharField(help_text="tasks / hours / rating")
    goal = serializers.IntegerField()
    progress = serializers.FloatField()
    earned = serializers.BooleanField()


class LeaderSerializer(AvatarMixin, serializers.ModelSerializer):
    """Волонтёр в рейтинге: только публичное, без email и телефона."""

    class Meta:
        model = User
        fields = ("id", "username", "role", "city", "avatar_url")


class LeaderboardRowSerializer(serializers.Serializer):
    place = serializers.IntegerField(help_text="Место; при равенстве часов и задач — одинаковое")
    volunteer = LeaderSerializer()
    hours = serializers.DecimalField(max_digits=8, decimal_places=1)
    tasks_done = serializers.IntegerField()
    rating = RatingSerializer()


class LeaderboardSerializer(serializers.Serializer):
    period = serializers.CharField(help_text="month / all")
    total = serializers.IntegerField(help_text="Сколько всего волонтёров в рейтинге")
    results = LeaderboardRowSerializer(many=True)
    me = LeaderboardRowSerializer(allow_null=True, help_text="Моё место (для вошедшего волонтёра с часами)")


class MyHoursSerializer(serializers.Serializer):
    total = serializers.DecimalField(max_digits=8, decimal_places=1, help_text="Всего часов")
    results = VolunteerHoursSerializer(many=True)
    badges = BadgeSerializer(many=True)


# ---------- Отзывы и публичный профиль ----------


class ReviewInputSerializer(serializers.Serializer):
    rating = serializers.IntegerField(min_value=1, max_value=5)
    text = serializers.CharField(required=False, allow_blank=True, max_length=1000)


class ReviewSerializer(serializers.ModelSerializer):
    author = NGOShortSerializer(read_only=True)  # id, username, city, avatar_url
    author_role = serializers.CharField(source="author.role", read_only=True)
    task = serializers.SerializerMethodField()

    class Meta:
        model = Review
        fields = ("id", "rating", "text", "author", "author_role", "task", "created_at")

    @extend_schema_field({"type": "object", "properties": {
        "id": {"type": "integer"}, "title": {"type": "string"}, "title_ky": {"type": "string"},
        "title_en": {"type": "string"}}})
    def get_task(self, obj):
        task = obj.response.task
        return {"id": task.id, "title": task.title, "title_ky": task.title_ky, "title_en": task.title_en}


class ProfileStatsSerializer(serializers.Serializer):
    tasks_total = serializers.IntegerField(required=False, help_text="НКО: всего задач")
    tasks_open = serializers.IntegerField(required=False, help_text="НКО: открытых будущих задач")
    volunteers = serializers.IntegerField(required=False, help_text="НКО: сколько разных волонтёров подтверждено")
    hours = serializers.DecimalField(max_digits=8, decimal_places=1, help_text="Часов отработано (у НКО — всеми волонтёрами)")
    tasks_done = serializers.IntegerField(required=False, help_text="Волонтёр: на скольких задачах был")


class PublicProfileSerializer(AvatarMixin, serializers.ModelSerializer):
    """Публичный профиль: без email и телефона."""

    rating = serializers.SerializerMethodField()
    stats = serializers.SerializerMethodField()
    badges = serializers.SerializerMethodField()
    reviews = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = ("id", "username", "role", "city", "about", "website", "avatar_url", "date_joined",
                  "rating", "stats", "badges", "reviews")

    @extend_schema_field(RatingSerializer)
    def get_rating(self, obj):
        return rating_of(obj)

    @extend_schema_field(ProfileStatsSerializer)
    def get_stats(self, obj):
        from tasks import services

        data = services.ngo_stats(obj) if obj.is_ngo else services.volunteer_stats(obj)
        return ProfileStatsSerializer(data).data

    @extend_schema_field(BadgeSerializer(many=True))
    def get_badges(self, obj):
        from tasks.badges import badges_for

        return badges_for(obj) if obj.is_volunteer else []

    @extend_schema_field(ReviewSerializer(many=True))
    def get_reviews(self, obj):
        qs = obj.reviews_received.select_related("author", "response__task")[:20]
        return ReviewSerializer(qs, many=True, context=self.context).data
