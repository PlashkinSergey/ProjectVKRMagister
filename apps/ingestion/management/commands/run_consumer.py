import json
import logging
import signal

from django.conf import settings
from django.core.management.base import BaseCommand

from core.kafka.consumer import KafkaConsumerWrapper

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Запускает Kafka-консьюмер для анализа синтетических потоков"

    def handle(self, *args, **options):
        logging.basicConfig(
            level=logging.INFO,
            format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        )

        cfg = settings.KAFKA_CONFIG
        if not cfg["enable_kafka"]:
            self.stderr.write(
                self.style.ERROR(
                    "ENABLE_KAFKA=False. Установите ENABLE_KAFKA=True в .env"
                )
            )
            return

        consumer = KafkaConsumerWrapper(
            bootstrap_servers=cfg["bootstrap_servers"],
            group_id=cfg["consumer_group"],
            topics=[cfg["topic_stream"]],
            auto_offset_reset=cfg["auto_offset_reset"],
        )

        running = {"flag": True}

        def _stop(signum, frame):
            running["flag"] = False

        for sig_name in ("SIGINT", "SIGTERM"):
            sig = getattr(signal, sig_name, None)
            if sig is not None:
                try:
                    signal.signal(sig, _stop)
                except (ValueError, OSError):
                    pass

        self.stdout.write(self.style.SUCCESS("Kafka consumer started"))
        self.stdout.write(f"  broker: {cfg['bootstrap_servers']}")
        self.stdout.write(f"  topic:  {cfg['topic_stream']}")
        self.stdout.write(f"  group:  {cfg['consumer_group']}")

        from apps.ingestion.consumer_handlers import StreamProcessor

        processor = StreamProcessor()

        try:
            while running["flag"]:
                msg = consumer.poll(cfg["poll_timeout"])
                if msg is None:
                    continue

                try:
                    payload = json.loads(msg.value().decode("utf-8"))
                except Exception:
                    logger.exception("Invalid message payload")
                    consumer.commit(msg)
                    continue

                try:
                    done = processor.handle(payload)
                except Exception:
                    logger.exception(
                        "Error handling message for session %s",
                        payload.get("session_id"),
                    )
                    continue

                if done:
                    consumer.commit(msg)
        finally:
            try:
                consumer.close()
            except Exception:
                logger.exception("Error closing Kafka consumer")
            self.stdout.write(self.style.SUCCESS("Kafka consumer stopped"))