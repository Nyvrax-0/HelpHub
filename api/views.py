from django.db.models import Count, Prefetch, Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.views.decorators.cache import cache_control
from django.utils.dateparse import parse_date
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import generics, permissions, status, viewsets
from rest_framework.decorators import action
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.exceptions import APIException, PermissionDenied
from rest_framework.response import Response

from tasks import photos as photo_service, services
from tasks.models import Task, TaskPhoto, TaskResponse
from tasks.services import ServiceError

from .permissions import IsNGO, IsTaskOwner, IsVolunteer
from .serializers import (
    HoursInputSerializer,
    MyHoursSerializer,
    MyTaskSerializer,
    PhotoUploadSerializer,
    RegisterSerializer,
    TaskPhotoSerializer,
    TaskResponseSerializer,
    TaskSerializer,
    UserSerializer,
    VolunteerHoursSerializer,
)


class ActionNotAllowed(APIException):
    """Правила не разрешают действие (например, второй отклик). Ответ: 400 {"detail": "..."}"""

    status_code = status.HTTP_400_BAD_REQUEST
    default_code = "not_allowed"


def run(func, *args):
    """Вызывает функцию из tasks/services.py и превращает ServiceError в ответ 400."""
    try:
        return func(*args)
    except ServiceError as e:
        raise ActionNotAllowed(str(e))


def with_counts(queryset):
    """Добавляет к задачам число подтверждённых и ждущих откликов (одним запросом) и список фото без самих картинок."""
    photos_qs = TaskPhoto.objects.only("id", "task_id", "width", "height", "created_at")
    return queryset.prefetch_related(Prefetch("photos", queryset=photos_qs)).annotate(
        confirmed=Count("responses", filter=Q(responses__status=TaskResponse.Status.CONFIRMED)),
        pending_count=Count("responses", filter=Q(responses__status=TaskResponse.Status.PENDING)),
    )


# ---------- Аккаунт ----------


@extend_schema(tags=["Аккаунт"], summary="Регистрация (волонтёр или НКО)")
class RegisterView(generics.CreateAPIView):
    serializer_class = RegisterSerializer
    permission_classes = [permissions.AllowAny]


@extend_schema(tags=["Аккаунт"])
class MeView(generics.RetrieveUpdateAPIView):
    """Профиль текущего пользователя. Можно поменять email, город и телефон."""

    serializer_class = UserSerializer
    permission_classes = [permissions.IsAuthenticated]
    http_method_names = ["get", "patch"]

    def get_object(self):
        return self.request.user


# ---------- Задачи ----------


@extend_schema(tags=["Задачи"])
class TaskViewSet(viewsets.ModelViewSet):
    """Задачи. Смотреть может любой, создавать — только НКО, менять и удалять — только автор."""

    serializer_class = TaskSerializer

    def get_queryset(self):
        qs = with_counts(Task.objects.select_related("ngo")).order_by("starts_at")
        if self.action == "list":
            # в общем списке только открытые задачи + фильтры
            qs = qs.filter(status=Task.Status.OPEN)
            city = self.request.query_params.get("city", "").strip()
            if city:
                qs = qs.filter(city__icontains=city)
            try:
                date = parse_date(self.request.query_params.get("date", "").strip())
            except ValueError:
                date = None
            if date:
                qs = qs.filter(starts_at__date=date)
        return qs

    def get_permissions(self):
        if self.action == "create":
            return [IsNGO()]
        if self.action in ("update", "partial_update", "destroy"):
            return [permissions.IsAuthenticated(), IsTaskOwner()]
        return super().get_permissions()

    def perform_create(self, serializer):
        serializer.save(ngo=self.request.user)  # автор — текущая НКО

    def perform_update(self, serializer):
        old_starts_at = serializer.instance.starts_at
        task = serializer.save()
        if task.starts_at != old_starts_at:
            services.reset_reminders(task)  # задачу перенесли — напомним заново

    @extend_schema(
        summary="Список открытых задач",
        parameters=[
            OpenApiParameter("city", OpenApiTypes.STR, description="Город (часть названия), например Бишкек"),
            OpenApiParameter("date", OpenApiTypes.DATE, description="Дата начала, ГГГГ-ММ-ДД"),
        ],
    )
    def list(self, request, *args, **kwargs):
        return super().list(request, *args, **kwargs)

    @extend_schema(summary="Мои задачи (для НКО)", responses=MyTaskSerializer(many=True))
    @action(detail=False, methods=["get"], permission_classes=[IsNGO])
    def my(self, request):
        qs = with_counts(request.user.tasks.select_related("ngo")).order_by("starts_at")
        page = self.paginate_queryset(qs)
        return self.get_paginated_response(MyTaskSerializer(page, many=True, context={"request": request}).data)

    @extend_schema(summary="Откликнуться на задачу (для волонтёра)", request=None,
                   responses={201: TaskResponseSerializer})
    @action(detail=True, methods=["post"], permission_classes=[IsVolunteer])
    def respond(self, request, pk=None):
        response = run(services.respond, self.get_object(), request.user)
        return Response(TaskResponseSerializer(response).data, status=status.HTTP_201_CREATED)

    @extend_schema(summary="Отклики на мою задачу (для НКО-автора)", responses=TaskResponseSerializer(many=True))
    @action(detail=True, methods=["get"], url_path="responses", permission_classes=[IsNGO])
    def task_responses(self, request, pk=None):
        task = self.get_object()
        if task.ngo_id != request.user.id:
            raise PermissionDenied("Это не ваша задача.")
        qs = (
            task.responses.exclude(status=TaskResponse.Status.CANCELLED)
            .select_related("task__ngo", "volunteer", "hours")
            .order_by("created_at")
        )
        return Response(TaskResponseSerializer(qs, many=True).data)

    @extend_schema(summary="Загрузить фото объекта (для НКО-автора)", request={"multipart/form-data": PhotoUploadSerializer},
                   responses={201: TaskPhotoSerializer})
    @action(detail=True, methods=["post"], permission_classes=[IsNGO],
            parser_classes=[MultiPartParser, FormParser])
    def photos(self, request, pk=None):
        task = self.get_object()
        if task.ngo_id != request.user.id:
            raise PermissionDenied("Это не ваша задача.")
        upload = PhotoUploadSerializer(data=request.data)
        upload.is_valid(raise_exception=True)
        photo = run(photo_service.add_photo, task, upload.validated_data["image"])
        return Response(TaskPhotoSerializer(photo, context={"request": request}).data, status=status.HTTP_201_CREATED)


# ---------- Фото объекта ----------


@extend_schema(tags=["Фото"], summary="Удалить фото (для НКО-автора)", responses={204: None})
class PhotoDeleteView(generics.DestroyAPIView):
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        return TaskPhoto.objects.filter(task__ngo=self.request.user).only("id", "task_id")


@cache_control(public=True, max_age=60 * 60 * 24 * 30, immutable=True)
def photo_file(request, pk):
    """Сама картинка: /api/photos/<id>.jpg. Отдельный адрес, чтобы браузер её кешировал."""
    photo = get_object_or_404(TaskPhoto, pk=pk)
    return HttpResponse(bytes(photo.data), content_type="image/jpeg")


# ---------- Отклики ----------


@extend_schema(tags=["Отклики"])
class ResponseViewSet(viewsets.ReadOnlyModelViewSet):
    """Отклики. Волонтёр видит свои отклики, НКО — отклики на свои задачи."""

    serializer_class = TaskResponseSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        user = self.request.user
        qs = TaskResponse.objects.select_related("task__ngo", "volunteer", "hours").order_by("-created_at")
        if getattr(self, "swagger_fake_view", False):  # Swagger строит схему без пользователя
            return qs.none()
        qs = qs.filter(task__ngo=user) if user.is_ngo else qs.filter(volunteer=user)
        task_id = self.request.query_params.get("task")
        if task_id and task_id.isdigit():
            qs = qs.filter(task_id=task_id)  # ?task=5 — отклики только на эту задачу
        return qs

    @extend_schema(
        summary="Мои отклики (волонтёр) / отклики на мои задачи (НКО)",
        parameters=[OpenApiParameter("task", OpenApiTypes.INT, description="Только отклики на эту задачу")],
    )
    def list(self, request, *args, **kwargs):
        return super().list(request, *args, **kwargs)

    def get_owned(self, by):
        """Достаёт отклик и проверяет, что действие делает нужный человек."""
        response = self.get_object()
        owner_id = response.volunteer_id if by == "volunteer" else response.task.ngo_id
        if owner_id != self.request.user.id:
            raise PermissionDenied("Это действие вам недоступно.")
        return response

    @extend_schema(summary="Отменить свой отклик (волонтёр)", request=None)
    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        response = run(services.cancel, self.get_owned("volunteer"))
        return Response(self.get_serializer(response).data)

    @extend_schema(summary="Подтвердить волонтёра (НКО)", request=None)
    @action(detail=True, methods=["post"])
    def confirm(self, request, pk=None):
        response = run(services.confirm, self.get_owned("ngo"))
        return Response(self.get_serializer(response).data)

    @extend_schema(summary="Отклонить волонтёра (НКО)", request=None)
    @action(detail=True, methods=["post"])
    def reject(self, request, pk=None):
        response = run(services.reject, self.get_owned("ngo"))
        return Response(self.get_serializer(response).data)

    @extend_schema(summary="Отметить часы волонтёра (НКО, после начала задачи)",
                   request=HoursInputSerializer, responses=VolunteerHoursSerializer)
    @action(detail=True, methods=["post"])
    def hours(self, request, pk=None):
        response = self.get_owned("ngo")
        data = HoursInputSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        record = run(services.set_hours, response, data.validated_data["attended"], data.validated_data.get("hours"))
        return Response(VolunteerHoursSerializer(record).data)


# ---------- Часы ----------


@extend_schema(tags=["Часы"], summary="Мои часы (для волонтёра): итого и список", responses=MyHoursSerializer)
class MyHoursView(generics.GenericAPIView):
    permission_classes = [IsVolunteer]
    serializer_class = MyHoursSerializer

    def get(self, request):
        records = services.hours_of(request.user)
        return Response(MyHoursSerializer({"total": services.total_hours(records), "results": records}).data)


# ---------- JWT (вход) ----------
# Свои подклассы нужны только для того, чтобы в Swagger они лежали в разделе «Аккаунт» с понятным описанием.

from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView  # noqa: E402


@extend_schema(tags=["Аккаунт"], summary="Вход: username + password → access и refresh токены")
class LoginView(TokenObtainPairView):
    pass


@extend_schema(tags=["Аккаунт"], summary="Обновить access-токен по refresh-токену")
class RefreshView(TokenRefreshView):
    pass
