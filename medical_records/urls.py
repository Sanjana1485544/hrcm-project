from django.urls import path
from rest_framework.routers import APIRootView, DefaultRouter

from access.views import EmergencyAccessView

from .views import VIEWSETS, AnalyticsView

class RootView(APIRootView):
    """Healthcare Revenue Cycle Management API. What you can open depends on your role."""

    resource = "root"


class Router(DefaultRouter):
    APIRootView = RootView


router = Router()
for prefix, viewset in VIEWSETS.items():
    router.register(prefix, viewset)

urlpatterns = [
    path("analytics/", AnalyticsView.as_view(), name="analytics-list"),
    path("analytics/<str:name>/", AnalyticsView.as_view(), name="analytics-detail"),
    path("patients/<int:patient_id>/emergency-access/", EmergencyAccessView.as_view(), name="emergency-access"),
    *router.urls,
]
