from django.urls import path

from . import api_views

urlpatterns = [
    path("sessions/", api_views.SessionsListView.as_view(), name="api_sessions_list"),
    path("sessions/<int:pk>/", api_views.SessionDetailView.as_view(), name="api_session_detail"),
    path("sessions/<int:pk>/metrics/", api_views.SessionMetricsView.as_view(), name="api_session_metrics"),
    path("detectors/", api_views.DetectorsCatalogView.as_view(), name="api_detectors"),
    path("detectors/settings/", api_views.DetectorSettingsView.as_view(), name="api_detector_settings"),
]