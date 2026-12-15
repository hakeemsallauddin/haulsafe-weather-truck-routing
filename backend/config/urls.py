from django.urls import path, re_path

from trips import views

urlpatterns = [
    path("api/health", views.health),
    path("api/geocode", views.geocode),
    path("api/plan", views.plan),
    path("api/prepare", views.prepare),
    re_path(r"^.*$", views.index),  # React SPA fallback
]
