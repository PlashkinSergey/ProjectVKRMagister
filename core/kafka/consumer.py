import logging
from typing import Optional

from confluent_kafka import Consumer as _Consumer, KafkaError

logger = logging.getLogger(__name__)


class KafkaConsumerWrapper:
    def __init__(
        self,
        bootstrap_servers: str,
        group_id: str,
        topics: list[str],
        auto_offset_reset: str = "earliest",
        **extra,
    ):
        conf = {
            "bootstrap.servers": bootstrap_servers,
            "group.id": group_id,
            "auto.offset.reset": auto_offset_reset,
            "enable.auto.commit": False,
            "max.poll.interval.ms": 300000,
            "session.timeout.ms": 30000,
            **extra,
        }
        self._consumer = _Consumer(conf)
        self._consumer.subscribe(topics)

    def poll(self, timeout: float = 1.0):
        msg = self._consumer.poll(timeout)
        if msg is None:
            return None
        if msg.error():
            if msg.error().code() == KafkaError._PARTITION_EOF:
                return None
            logger.error("Kafka consumer error: %s", msg.error())
            return None
        return msg

    def commit(self, message=None) -> None:
        if message is not None:
            self._consumer.commit(message=message, asynchronous=False)
        else:
            self._consumer.commit(asynchronous=False)

    def close(self) -> None:
        self._consumer.close()