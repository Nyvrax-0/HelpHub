from django.urls import path

from . import views

urlpatterns = [
    path("", views.task_list, name="task_list"),
    path("new/", views.task_create, name="task_create"),
    path("my/", views.my_tasks, name="my_tasks"),
    path("<int:pk>/", views.task_detail, name="task_detail"),
]
