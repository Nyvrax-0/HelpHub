from django.contrib import admin

from django.urls import reverse
from django.utils.html import format_html

from .models import Review, Task, TaskPhoto, TaskResponse, VolunteerHours


class TaskPhotoInline(admin.TabularInline):
    model = TaskPhoto
    fields = ("preview", "width", "height", "created_at")
    readonly_fields = fields
    extra = 0
    can_delete = True

    def has_add_permission(self, request, obj=None):
        return False  # фото загружают через сайт/API — там они сжимаются

    @admin.display(description="Фото")
    def preview(self, obj):
        return format_html('<img src="{}" style="height:80px;border-radius:6px">', reverse("api-photo", args=[obj.pk]))


@admin.register(Task)
class TaskAdmin(admin.ModelAdmin):
    list_display = ("title", "ngo", "city", "starts_at", "volunteers_needed", "status")
    list_filter = ("status", "city")
    search_fields = ("title", "description", "city")
    inlines = [TaskPhotoInline]


@admin.register(TaskResponse)
class TaskResponseAdmin(admin.ModelAdmin):
    list_display = ("task", "volunteer", "status", "reminder_sent_at", "created_at")
    list_filter = ("status",)
    search_fields = ("task__title", "volunteer__username")


@admin.register(VolunteerHours)
class VolunteerHoursAdmin(admin.ModelAdmin):
    list_display = ("response", "attended", "hours", "updated_at")
    list_filter = ("attended",)


@admin.register(Review)
class ReviewAdmin(admin.ModelAdmin):
    list_display = ("author", "target", "rating", "response", "created_at")
    list_filter = ("rating",)
    search_fields = ("author__username", "target__username", "text")
