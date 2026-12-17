from django.urls import path

from . import api

urlpatterns = [
    path("sessions/", api.sessions_list, name="api_sessions_list"),
    path("sessions/<int:pk>/", api.session_detail, name="api_session_detail"),
    path("sessions/<int:pk>/metrics/", api.session_metrics, name="api_session_metrics"),
    path("detectors/", api.detectors_catalog, name="api_detectors"),
    path("detectors/settings/", api.detector_settings, name="api_detector_settings"),
]