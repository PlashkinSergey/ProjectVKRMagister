"""Unit of Work: группировка репозиториев без открытия общей транзакции.

ВАЖНО: `async with uow` НЕ открывает transaction.atomic.

Транзакции должны быть внутри sync_to_async-функций, которые выполняют запись
(см. _persist_analysis_tx, _create_session_tx, _create_excel_session_tx,
_apply_detector_settings, StreamProcessor._finalize).

Причина: Django 4.2 не поддерживает async transaction.atomic. Открытие
транзакции в sync-потоке и последующие await-вызовы могут привести к тому,
что транзакция «перемешается» с другими задачами на этом же потоке
(thread_sensitive=True).

Для явных случаев есть `await uow.run(sync_fn, *args)` — открывает atomic
внутри одного sync-вызова.
"""
from asgiref.sync import sync_to_async
from django.db import transaction


class AsyncUnitOfWork:
    def __init__(self, using: str = "default"):
        self.using = using
        self._init_repositories()

    def _init_repositories(self) -> None:
        from .repositories.catalog import (
            DetectorRepository,
            MetricDefinitionRepository,
            MLAlgorithmRepository,
            MLTaskRepository,
            StatisticalHypothesisRepository,
        )
        from .repositories.operational import (
            DataSourceRepository,
            DatasetRepository,
            DriftEventRepository,
            MetricSnapshotRepository,
            StreamSessionRepository,
        )
        self.detectors = DetectorRepository(self)
        self.metric_definitions = MetricDefinitionRepository(self)
        self.ml_algorithms = MLAlgorithmRepository(self)
        self.ml_tasks = MLTaskRepository(self)
        self.hypotheses = StatisticalHypothesisRepository(self)
        self.data_sources = DataSourceRepository(self)
        self.datasets = DatasetRepository(self)
        self.sessions = StreamSessionRepository(self)
        self.metrics = MetricSnapshotRepository(self)
        self.events = DriftEventRepository(self)

    async def __aenter__(self) -> "AsyncUnitOfWork":
        return self

    async def __aexit__(self, exc_type, exc, tb) -> None:
        return None

    async def run(self, func, *args, **kwargs):
        """Выполнить sync-функцию целиком внутри transaction.atomic.

        Использовать, когда нужна явная транзакция вокруг нескольких операций.
        Все await-вызовы должны происходить ДО или ПОСЛЕ, не внутри.
        """
        def _wrap():
            with transaction.atomic(using=self.using):
                return func(*args, **kwargs)
        return await sync_to_async(_wrap, thread_sensitive=True)(*args, **kwargs)