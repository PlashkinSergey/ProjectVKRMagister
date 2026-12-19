from django.urls import path

from . import api_views, views

app_name = "ingestion"

urlpatterns = [
    path("upload/", views.upload, name="upload"),
    path("synthetic/", views.synthetic, name="synthetic"),
    path("api/synthetic/", api_views.SyntheticCreateView.as_view(), name="api_synthetic"),
    path("api/excel/", api_views.ExcelCreateView.as_view(), name="api_excel"),
]