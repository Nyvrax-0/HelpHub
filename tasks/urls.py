from django.urls import path

from . import views

urlpatterns = [
    path("", views.task_list, name="task_list"),
    path("new/", views.task_create, name="task_create"),
    path("my/", views.my_tasks, name="my_tasks"),
    path("<int:pk>/", views.task_detail, name="task_detail"),
    # отклики
    path("<int:pk>/respond/", views.respond, name="task_respond"),
    path("responses/", views.my_responses, name="my_responses"),
    path("responses/<int:pk>/cancel/", views.cancel_response, name="response_cancel"),
    path("responses/<int:pk>/confirm/", views.confirm_response, name="response_confirm"),
    path("responses/<int:pk>/reject/", views.reject_response, name="response_reject"),
    # часы
    path("responses/<int:pk>/hours/", views.set_hours, name="response_hours"),
    path("hours/", views.my_hours, name="my_hours"),
]
