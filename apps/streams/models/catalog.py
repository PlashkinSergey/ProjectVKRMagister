from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models


class StatisticalHypothesis(models.Model):
    """Статистические гипотезы, лежащие в основе оффлайн-детекторов."""

    code = models.SlugField(max_length=64, unique=True)
    name = models.CharField(max_length=255)
    null_hypothesis = models.TextField(blank=True)
    alternative_hypothesis = models.TextField(blank=True)
    confidence_level = models.FloatField(
        default=0.95,
        validators=[MinValueValidator(0.0), MaxValueValidator(1.0)],
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]
        verbose_name = "Статистическая гипотеза"
        verbose_name_plural = "Статистические гипотезы"

    def __str__(self) -> str:
        return self.name


class MLAlgorithm(models.Model):
    """ML-алгоритм, лежащий в основе детектора (для расширяемости)."""

    code = models.SlugField(max_length=64, unique=True)
    name = models.CharField(max_length=255)
    kind = models.CharField(max_length=64, blank=True)
    description = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]
        verbose_name = "ML-алгоритм"
        verbose_name_plural = "ML-алгоритмы"

    def __str__(self) -> str:
        return self.name


class MLTask(models.Model):
    """ML-задача, на которую влияет дрейф (например, классификация)."""

    code = models.SlugField(max_length=64, unique=True)
    name = models.CharField(max_length=255)
    description = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]
        verbose_name = "ML-задача"
        verbose_name_plural = "ML-задачи"

    def __str__(self) -> str:
        return self.name


class MetricDefinition(models.Model):
    """Определение метрики (для отображения и валидации)."""

    code = models.SlugField(max_length=64, unique=True)
    name = models.CharField(max_length=255)
    formula = models.CharField(max_length=512, blank=True)
    description = models.TextField(blank=True)
    unit = models.CharField(max_length=32, blank=True)
    default_threshold = models.FloatField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]
        verbose_name = "Метрика"
        verbose_name_plural = "Метрики"

    def __str__(self) -> str:
        return self.name


class Detector(models.Model):
    """Алгоритм детектирования дрейфа (ADWIN, KS, KL, Consensus)."""

    class Kind(models.TextChoices):
        ONLINE = "online", "Онлайн"
        OFFLINE = "offline", "Оффлайн"
        CONSENSUS = "consensus", "Консенсус"

    code = models.SlugField(max_length=64, unique=True)
    name = models.CharField(max_length=255)
    kind = models.CharField(max_length=16, choices=Kind.choices, db_index=True)
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True, db_index=True)
    default_threshold = models.FloatField(null=True, blank=True)
    params = models.JSONField(default=dict, blank=True)

    statistical_hypothesis = models.ForeignKey(
        StatisticalHypothesis,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="detectors",
    )
    ml_algorithm = models.ForeignKey(
        MLAlgorithm,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="detectors",
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["kind", "name"]
        verbose_name = "Детектор дрейфа"
        verbose_name_plural = "Детекторы дрейфа"
        constraints = [
            models.CheckConstraint(
                check=models.Q(kind__in=["online", "offline", "consensus"]),
                name="detector_kind_valid",
            ),
            models.CheckConstraint(
                check=models.Q(default_threshold__isnull=True) | models.Q(default_threshold__gte=0),
                name="detector_threshold_non_negative",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.name} ({self.get_kind_display()})"