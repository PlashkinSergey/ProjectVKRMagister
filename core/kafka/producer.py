import json
import logging
from typing import Callable, Optional

from confluent_kafka import Producer as _Producer

logger = logging.getLogger(__name__)


class KafkaProducerWrapper:
    def __init__(self, bootstrap_servers: str, topic: str, **extra):
        conf = {
            "bootstrap.servers": bootstrap_servers,
            "enable.idempotence": True,
            "acks": "all",
            "retries": 5,
            "max.in.flight.requests.per.connection": 5,
            "linger.ms": 5,
            "delivery.timeout.ms": 15000,
            "request.timeout.ms": 5000,
            **extra,
        }
        self._producer = _Producer(conf)
        self.topic = topic
        self._delivery_errors = 0

    def _on_delivery(self, err, msg) -> None:
        if err is not None:
            self._delivery_errors += 1
            logger.error(
                "Kafka delivery failed (topic=%s): %s",
                self.topic, err,
            )

    def send(
        self,
        key: str,
        payload: dict,
        on_delivery: Optional[Callable] = None,
    ) -> None:
        encoded_key = key.encode("utf-8")
        encoded_value = json.dumps(payload).encode("utf-8")
        cb = on_delivery or self._on_delivery

        last_err: Optional[Exception] = None
        for _ in range(3):
            try:
                self._producer.produce(
                    self.topic,
                    key=encoded_key,
                    value=encoded_value,
                    on_delivery=cb,
                )
                self._producer.poll(0)
                return
            except BufferError as exc:
                last_err = exc
                self._producer.poll(0.5)

        raise RuntimeError(
            f"Kafka producer buffer full — broker unreachable? ({last_err})"
        )

    def flush(self, timeout: float = 15.0) -> None:
        remaining = self._producer.flush(timeout)
        if remaining > 0:
            raise RuntimeError(
                f"Kafka producer: {remaining} messages not delivered within {timeout}s"
            )
        if self._delivery_errors > 0:
            raise RuntimeError(
                f"Kafka producer: {self._delivery_errors} delivery errors"
            )

    def close(self) -> None:
        try:
            self.flush()
        except RuntimeError:
            pass