from django.urls import path

from . import views
from .api import excel_create, synthetic_create

app_name = "ingestion"

urlpatterns = [
    path("upload/", views.upload, name="upload"),
    path("synthetic/", views.synthetic, name="synthetic"),
    path("api/synthetic/", synthetic_create, name="api_synthetic"),
    path("api/excel/", excel_create, name="api_excel"),
]