from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils import timezone

from .catalog import Detector, MLTask


class DataSource(models.Model):
    class SourceType(models.TextChoices):
        SYNTHETIC = "synthetic", "Синтетический"
        EXCEL = "excel", "Excel"
        KAFKA = "kafka", "Kafka"

    name = models.CharField(max_length=255)
    source_type = models.CharField(max_length=20, choices=SourceType.choices, db_index=True)
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="data_sources",
    )
    file = models.FileField(upload_to="uploads/%Y/%m/", blank=True, null=True)
    config = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "Источник данных"
        verbose_name_plural = "Источники данных"
        indexes = [models.Index(fields=["source_type", "created_at"])]

    def __str__(self) -> str:
        return self.name


class Dataset(models.Model):
    class DatasetType(models.TextChoices):
        EXCEL_UPLOAD = "excel_upload", "Загрузка Excel"
        SYNTHETIC = "synthetic", "Синтетика"
        REFERENCE = "reference", "Эталон"

    source = models.ForeignKey(
        DataSource,
        on_delete=models.CASCADE,
        related_name="datasets",
    )
    name = models.CharField(max_length=255)
    dataset_type = models.CharField(max_length=20, choices=DatasetType.choices, db_index=True)
    size_rows = models.PositiveIntegerField(default=0)
    ml_task = models.ForeignKey(
        MLTask,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="datasets",
    )
    meta = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "Датасет"
        verbose_name_plural = "Датасеты"
        indexes = [models.Index(fields=["dataset_type", "created_at"])]

    def __str__(self) -> str:
        return self.name


class StreamSession(models.Model):
    class Status(models.TextChoices):
        RUNNING = "running", "Выполняется"
        FINISHED = "finished", "Завершена"
        FAILED = "failed", "Ошибка"

    dataset = models.ForeignKey(
        Dataset,
        on_delete=models.CASCADE,
        related_name="sessions",
    )
    status = models.CharField(
        max_length=16,
        choices=Status.choices,
        default=Status.RUNNING,
        db_index=True,
    )
    scenario = models.CharField(max_length=64, blank=True)
    config = models.JSONField(default=dict, blank=True)
    reference_stats = models.JSONField(default=dict, blank=True)

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="sessions",
    )
    shared_with = models.ManyToManyField(
        settings.AUTH_USER_MODEL,
        blank=True,
        related_name="shared_sessions",
    )
    detectors = models.ManyToManyField(
        Detector,
        blank=True,
        related_name="sessions",
    )

    started_at = models.DateTimeField(auto_now_add=True, db_index=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-started_at"]
        verbose_name = "Сессия анализа"
        verbose_name_plural = "Сессии анализа"
        indexes = [
            models.Index(fields=["status", "started_at"]),
            models.Index(fields=["created_by", "started_at"]),
        ]

    def __str__(self) -> str:
        return f"Сессия #{self.pk} — {self.dataset.name}"


class MetricSnapshot(models.Model):
    session = models.ForeignKey(
        StreamSession,
        on_delete=models.CASCADE,
        related_name="metrics",
    )
    seq = models.PositiveIntegerField(null=True, blank=True)
    timestamp = models.DateTimeField(db_index=True)

    adwin_value = models.FloatField(null=True, blank=True)
    adwin_drift = models.BooleanField(null=True, blank=True)
    ks_statistic = models.FloatField(null=True, blank=True)
    ks_pvalue = models.FloatField(null=True, blank=True)
    ks_drift = models.BooleanField(null=True, blank=True)
    kl_value = models.FloatField(null=True, blank=True)
    kl_drift = models.BooleanField(null=True, blank=True)
    mean_value = models.FloatField(null=True, blank=True)
    std_value = models.FloatField(null=True, blank=True)
    window_size = models.PositiveIntegerField(default=0)
    extra = models.JSONField(default=dict, blank=True)

    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["timestamp"]
        verbose_name = "Срез метрик"
        verbose_name_plural = "Срезы метрик"
        indexes = [models.Index(fields=["session", "timestamp"])]
        constraints = [
            models.UniqueConstraint(
                fields=["session", "timestamp"],
                name="unique_session_timestamp",
            ),
            models.UniqueConstraint(
                fields=["session", "seq"],
                condition=Q(seq__isnull=False),
                name="unique_session_snapshot_seq",
            ),
        ]


class DriftEvent(models.Model):
    class DriftType(models.TextChoices):
        FEATURE = "feature", "Дрейф экземпляров признаков"
        CONCEPT = "concept", "Дрейф концепций"

    session = models.ForeignKey(
        StreamSession,
        on_delete=models.CASCADE,
        related_name="events",
    )
    detector = models.ForeignKey(
        Detector,
        on_delete=models.PROTECT,
        related_name="events",
    )
    seq = models.PositiveIntegerField(null=True, blank=True)
    drift_type = models.CharField(
        max_length=16,
        choices=DriftType.choices,
        default=DriftType.CONCEPT,
        db_index=True,
    )
    detected_at = models.DateTimeField(default=timezone.now, db_index=True)
    window_start = models.DateTimeField(null=True, blank=True)
    window_end = models.DateTimeField(null=True, blank=True)
    score = models.FloatField()
    threshold = models.FloatField()
    confirmed = models.BooleanField(default=False, db_index=True)
    details = models.JSONField(default=dict, blank=True)

    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-detected_at"]
        verbose_name = "Событие дрейфа"
        verbose_name_plural = "События дрейфа"
        indexes = [
            models.Index(fields=["session", "detected_at"]),
            models.Index(fields=["detector", "confirmed"]),
            models.Index(fields=["-detected_at"]),  # НОВЫЙ
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["session", "detector", "seq"],
                condition=Q(seq__isnull=False),
                name="unique_session_detector_event_seq",
            ),
        ]