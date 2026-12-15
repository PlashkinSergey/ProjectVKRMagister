from django.db import migrations

from apps.streams.seeding import seed_catalog


def forwards(apps, schema_editor):
    seed_catalog(apps)


def backwards(apps, schema_editor):
    Detector = apps.get_model("streams", "Detector")
    MetricDefinition = apps.get_model("streams", "MetricDefinition")
    StatisticalHypothesis = apps.get_model("streams", "StatisticalHypothesis")
    MLAlgorithm = apps.get_model("streams", "MLAlgorithm")
    MLTask = apps.get_model("streams", "MLTask")

    Detector.objects.filter(
        code__in=["adwin", "ks", "kl", "consensus"]
    ).delete()
    MetricDefinition.objects.filter(
        code__in=[
            "adwin_value", "adwin_drift", "ks_statistic", "ks_pvalue",
            "kl_value", "mean", "std", "window_size",
        ]
    ).delete()
    StatisticalHypothesis.objects.filter(code="kolmogorov").delete()
    MLAlgorithm.objects.filter(code="not_applicable").delete()
    MLTask.objects.filter(code="classification").delete()


class Migration(migrations.Migration):
    dependencies = [
        ("streams", "0001_initial"),
    ]
    operations = [
        migrations.RunPython(forwards, backwards),
    ]