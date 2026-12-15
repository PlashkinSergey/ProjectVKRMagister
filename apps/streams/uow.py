"""Асинхронный Unit of Work с транзакцией и репозиториями."""
from asgiref.sync import sync_to_async
from django.db import transaction


class AsyncUnitOfWork:
    """
    Открывает `transaction.atomic` в sync-потоке (thread_sensitive=True)
    и предоставляет репозитории. Все async ORM-вызовы внутри блока
    выполняются в том же потоке (Django async ORM использует
    thread_sensitive=True), поэтому транзакция сохраняется.

    Важно: не делайте долгих `await` внутри блока UoW — иначе поток
    может быть переиспользован другой корутиной, и транзакция
    «перемешается». Для длинных операций используйте `uow.run(...)`.
    """

    def __init__(self, using: str = "default"):
        self.using = using
        self._atomic = None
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
        await sync_to_async(self._enter, thread_sensitive=True)()
        return self

    async def __aexit__(self, exc_type, exc, tb) -> None:
        await sync_to_async(self._exit, thread_sensitive=True)(exc_type, exc, tb)

    def _enter(self) -> None:
        self._atomic = transaction.atomic(using=self.using)
        self._atomic.__enter__()

    def _exit(self, exc_type, exc, tb) -> None:
        self._atomic.__exit__(exc_type, exc, tb)
        self._atomic = None

    async def run(self, func, *args, **kwargs):
        """Выполнить sync-функцию целиком внутри транзакции (безопасно для длинных операций)."""
        def _wrap():
            with transaction.atomic(using=self.using):
                return func(*args, **kwargs)
        return await sync_to_async(_wrap, thread_sensitive=True)(*args, **kwargs)