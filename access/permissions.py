from rest_framework.permissions import SAFE_METHODS, BasePermission

from .roles import allowed


class RolePermission(BasePermission):
    """The default for every endpoint. A view that does not name its resource is refused."""

    message = "Your role does not allow this."

    def has_permission(self, request, view):
        if not (request.user and request.user.is_authenticated):
            return False
        resource = getattr(view, "resource", None)
        if resource == "root":
            return True
        if resource is None:
            return False
        if request.method in SAFE_METHODS or getattr(view, "post_only_reads", False):
            action = "r"
        else:
            action = "d" if request.method == "DELETE" else "w"
        return allowed(request.user, resource, action)
