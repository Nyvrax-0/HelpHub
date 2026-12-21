from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularRedocView, SpectacularSwaggerView
from rest_framework.routers import DefaultRouter

from . import views

router = DefaultRouter()
router.register("tasks", views.TaskViewSet, basename="api-tasks")
router.register("responses", views.ResponseViewSet, basename="api-responses")

urlpatterns = [
    # аккаунт
    path("auth/register/", views.RegisterView.as_view(), name="api-register"),
    path("auth/login/", views.LoginView.as_view(), name="api-login"),
    path("auth/refresh/", views.RefreshView.as_view(), name="api-refresh"),
    path("auth/me/", views.MeView.as_view(), name="api-me"),
    path("auth/me/avatar/", views.AvatarView.as_view(), name="api-me-avatar"),
    # публичные профили
    path("users/<int:pk>/", views.PublicProfileView.as_view(), name="api-profile"),
    path("users/<int:pk>/avatar.jpg", views.avatar_file, name="api-avatar"),
    # часы волонтёра
    path("hours/", views.MyHoursView.as_view(), name="api-my-hours"),
    # рейтинг волонтёров по часам
    path("leaderboard/", views.LeaderboardView.as_view(), name="api-leaderboard"),
    # фото объекта: сама картинка и удаление
    path("photos/<int:pk>.jpg", views.photo_file, name="api-photo"),
    path("photos/<int:pk>/", views.PhotoDeleteView.as_view(), name="api-photo-delete"),
    # задачи и отклики (ViewSet'ы через router)
    path("", include(router.urls)),
    # документация
    path("schema/", SpectacularAPIView.as_view(), name="api-schema"),
    path("docs/", SpectacularSwaggerView.as_view(url_name="api-schema"), name="api-docs"),
    path("redoc/", SpectacularRedocView.as_view(url_name="api-schema"), name="api-redoc"),
]
