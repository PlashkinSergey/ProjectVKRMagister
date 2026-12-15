from django.contrib import admin

from .models import (
    DataSource,
    Dataset,
    Detector,
    DriftEvent,
    MetricDefinition,
    MetricSnapshot,
    MLAlgorithm,
    MLTask,
    StatisticalHypothesis,
    StreamSession,
)


@admin.register(Detector)
class DetectorAdmin(admin.ModelAdmin):
    list_display = ("code", "name", "kind", "is_active", "default_threshold")
    list_filter = ("kind", "is_active")
    search_fields = ("code", "name")


@admin.register(StatisticalHypothesis)
class StatisticalHypothesisAdmin(admin.ModelAdmin):
    list_display = ("code", "name", "confidence_level")
    search_fields = ("code", "name")


@admin.register(MLAlgorithm)
class MLAlgorithmAdmin(admin.ModelAdmin):
    list_display = ("code", "name", "kind")
    search_fields = ("code", "name")


@admin.register(MLTask)
class MLTaskAdmin(admin.ModelAdmin):
    list_display = ("code", "name")
    search_fields = ("code", "name")


@admin.register(MetricDefinition)
class MetricDefinitionAdmin(admin.ModelAdmin):
    list_display = ("code", "name", "unit", "default_threshold")
    search_fields = ("code", "name")


@admin.register(DataSource)
class DataSourceAdmin(admin.ModelAdmin):
    list_display = ("id", "name", "source_type", "uploaded_by", "created_at")
    list_filter = ("source_type",)


@admin.register(Dataset)
class DatasetAdmin(admin.ModelAdmin):
    list_display = ("id", "name", "dataset_type", "size_rows", "source", "created_at")
    list_filter = ("dataset_type",)


@admin.register(StreamSession)
class StreamSessionAdmin(admin.ModelAdmin):
    list_display = ("id", "dataset", "status", "scenario", "created_by", "started_at")
    list_filter = ("status", "scenario")
    filter_horizontal = ("shared_with", "detectors")


@admin.register(MetricSnapshot)
class MetricSnapshotAdmin(admin.ModelAdmin):
    list_display = ("id", "session", "timestamp", "ks_pvalue", "kl_value", "adwin_value")
    list_filter = ("session",)


@admin.register(DriftEvent)
class DriftEventAdmin(admin.ModelAdmin):
    list_display = ("id", "session", "detector", "drift_type", "score", "confirmed", "detected_at")
    list_filter = ("detector", "drift_type", "confirmed")