from django.urls import path

from . import views

app_name = "dashboard"

urlpatterns = [
    path("", views.index, name="index"),
    path("sessions/", views.sessions_list_view, name="sessions"),
    path("sessions/<int:session_id>/", views.session_view, name="session"),
    path(
        "sessions/<int:session_id>/dashboard/",
        views.session_dashboard_view,
        name="session_dashboard",
    ),
]