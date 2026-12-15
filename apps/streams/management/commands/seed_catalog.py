from django.core.management.base import BaseCommand

from apps.streams.seeding import seed_catalog


class Command(BaseCommand):
    help = "Заполняет справочники streams (гипотезы, метрики, детекторы и т.д.)."

    def add_arguments(self, parser):
        parser.add_argument(
            "--update",
            action="store_true",
            help="Обновить существующие записи значениями по умолчанию.",
        )

    def handle(self, *args, **options):
        result = seed_catalog(overwrite=options["update"], verbose=True)
        self.stdout.write(
            self.style.SUCCESS(
                f"Готово: создано {result['created']}, обновлено {result['updated']} записей."
            )
        )