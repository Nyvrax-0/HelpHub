from django.contrib import admin

from .models import Task


@admin.register(Task)
class TaskAdmin(admin.ModelAdmin):
    list_display = ("title", "ngo", "city", "starts_at", "volunteers_needed", "status")
    list_filter = ("status", "city")
    search_fields = ("title", "description", "city")
