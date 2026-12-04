from django.contrib import admin

from .models import Task, TaskResponse


@admin.register(Task)
class TaskAdmin(admin.ModelAdmin):
    list_display = ("title", "ngo", "city", "starts_at", "volunteers_needed", "status")
    list_filter = ("status", "city")
    search_fields = ("title", "description", "city")


@admin.register(TaskResponse)
class TaskResponseAdmin(admin.ModelAdmin):
    list_display = ("task", "volunteer", "status", "created_at")
    list_filter = ("status",)
    search_fields = ("task__title", "volunteer__username")
