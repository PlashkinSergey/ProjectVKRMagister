"""Простой DI-контейнер: собирает зависимости для сервисов/представлений."""
from .uow import AsyncUnitOfWork


class DependencyContainer:
    def __init__(self, using: str = "default"):
        self.using = using

    def uow(self) -> AsyncUnitOfWork:
        return AsyncUnitOfWork(using=self.using)


container = DependencyContainer()