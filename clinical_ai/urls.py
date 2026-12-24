from django.urls import path

from . import views

urlpatterns = [
    path("api/ai/search/", views.SearchView.as_view(), name="ai-search"),
    path("api/ai/normalize/", views.NormalizeView.as_view(), name="ai-normalize"),
    path("demo/", views.demo, name="demo"),
    path("demo/<str:name>", views.demo, name="demo-file"),
]
