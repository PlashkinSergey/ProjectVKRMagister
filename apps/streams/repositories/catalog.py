from typing import Optional

from apps.streams.models import (
    Detector,
    MetricDefinition,
    MLAlgorithm,
    MLTask,
    StatisticalHypothesis,
)
from .base import BaseRepository


class DetectorRepository(BaseRepository):
    async def aget_by_code(self, code: str) -> Optional[Detector]:
        try:
            return await Detector.objects.aget(code=code)
        except Detector.DoesNotExist:
            return None

    async def aget_id_by_code(self, code: str) -> Optional[int]:
        async for pk in Detector.objects.filter(code=code).values_list("id", flat=True)[:1]:
            return pk
        return None

    async def alist_active(self) -> list[Detector]:
        return [
            d async for d in Detector.objects.filter(is_active=True).order_by("kind", "name")
        ]

    async def alist_all(self) -> list[Detector]:
        return [
            d async for d in Detector.objects.all().order_by("kind", "name")
        ]

    async def alist_active_ids(self) -> list[int]:
        return [
            i async for i in Detector.objects.filter(is_active=True)
            .values_list("id", flat=True)
        ]

    async def alist_by_codes(self, codes: list[str]) -> list[Detector]:
        if not codes:
            return []
        return [
            d async for d in Detector.objects.filter(
                is_active=True, code__in=codes
            ).order_by("kind", "name")
        ]


class StatisticalHypothesisRepository(BaseRepository):
    async def aget_by_code(self, code: str) -> Optional[StatisticalHypothesis]:
        try:
            return await StatisticalHypothesis.objects.aget(code=code)
        except StatisticalHypothesis.DoesNotExist:
            return None


class MLAlgorithmRepository(BaseRepository):
    async def aget_by_code(self, code: str) -> Optional[MLAlgorithm]:
        try:
            return await MLAlgorithm.objects.aget(code=code)
        except MLAlgorithm.DoesNotExist:
            return None


class MLTaskRepository(BaseRepository):
    async def aget_by_code(self, code: str) -> Optional[MLTask]:
        try:
            return await MLTask.objects.aget(code=code)
        except MLTask.DoesNotExist:
            return None


class MetricDefinitionRepository(BaseRepository):
    async def aget_by_code(self, code: str) -> Optional[MetricDefinition]:
        try:
            return await MetricDefinition.objects.aget(code=code)
        except MetricDefinition.DoesNotExist:
            return None