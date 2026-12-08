from rest_framework.permissions import BasePermission


class IsNGO(BasePermission):
    message = "Это действие доступно только НКО."

    def has_permission(self, request, view):
        return request.user.is_authenticated and request.user.is_ngo


class IsVolunteer(BasePermission):
    message = "Это действие доступно только волонтёрам."

    def has_permission(self, request, view):
        return request.user.is_authenticated and request.user.is_volunteer


class IsTaskOwner(BasePermission):
    """Менять и удалять задачу может только НКО, которая её создала."""

    message = "Это не ваша задача."

    def has_object_permission(self, request, view, obj):
        return obj.ngo_id == request.user.id
