from rest_framework import serializers

ALGORITHM_CHOICES = ["adwin", "ks", "kl", "consensus"]


class DetectorSerializer(serializers.Serializer):
    code = serializers.CharField()
    name = serializers.CharField()
    kind = serializers.CharField()
    description = serializers.CharField()
    default_threshold = serializers.FloatField(allow_null=True)
    params = serializers.JSONField()
    is_active = serializers.BooleanField()


class SessionListItemSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    name = serializers.CharField()
    source_type = serializers.CharField()
    scenario = serializers.CharField()
    status = serializers.CharField()
    started_at = serializers.DateTimeField()
    points_count = serializers.IntegerField()
    events_count = serializers.IntegerField()
    detectors = DetectorSerializer(many=True)


class MetricPointSerializer(serializers.Serializer):
    seq = serializers.IntegerField(allow_null=True)
    timestamp = serializers.DateTimeField()
    adwin_value = serializers.FloatField(allow_null=True)
    adwin_drift = serializers.BooleanField(allow_null=True)
    ks_statistic = serializers.FloatField(allow_null=True)
    ks_pvalue = serializers.FloatField(allow_null=True)
    ks_drift = serializers.BooleanField(allow_null=True)
    kl_value = serializers.FloatField(allow_null=True)
    kl_drift = serializers.BooleanField(allow_null=True)
    mean_value = serializers.FloatField(allow_null=True)
    std_value = serializers.FloatField(allow_null=True)
    window_size = serializers.IntegerField()


class DriftEventSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    seq = serializers.IntegerField(allow_null=True)
    detected_at = serializers.DateTimeField()
    algorithm = serializers.CharField()
    drift_type = serializers.CharField()
    score = serializers.FloatField()
    threshold = serializers.FloatField()
    confirmed = serializers.BooleanField()
    details = serializers.JSONField()


class SyntheticRequestSerializer(serializers.Serializer):
    scenario = serializers.ChoiceField(
        choices=["abrupt", "gradual", "variance", "seasonal"]
    )
    n = serializers.IntegerField(min_value=100, max_value=50000, default=3000)
    seed = serializers.IntegerField(required=False, allow_null=True)
    algorithms = serializers.ListField(
        child=serializers.ChoiceField(choices=ALGORITHM_CHOICES),
        min_length=1,
    )