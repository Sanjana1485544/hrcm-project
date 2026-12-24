from django.urls import path
from rest_framework.routers import DefaultRouter

from .views import VIEWSETS, AnalyticsView

router = DefaultRouter()
for prefix, viewset in VIEWSETS.items():
    router.register(prefix, viewset)

urlpatterns = [
    path("analytics/", AnalyticsView.as_view(), name="analytics-list"),
    path("analytics/<str:name>/", AnalyticsView.as_view(), name="analytics-detail"),
    *router.urls,
]
