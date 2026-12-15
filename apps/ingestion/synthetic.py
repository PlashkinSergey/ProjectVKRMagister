"""Генератор синтетических потоков с разными типами дрейфа."""
import numpy as np

SCENARIOS = ("abrupt", "gradual", "variance", "seasonal")


def generate_scenario(name: str, n: int, seed: int | None = None) -> list[float]:
    """
    Генерирует список из n чисел для заданного сценария дрейфа:
      - abrupt:   резкий сдвиг среднего в середине потока
      - gradual:  постепенный рост среднего
      - variance: рост дисперсии во времени
      - seasonal: сезонная (синусоидальная) составляющая + шум
    """
    rng = np.random.default_rng(seed)
    t = np.arange(n)
    shift = n // 2

    if name == "abrupt":
        data = np.where(t < shift, rng.normal(0, 1, n), rng.normal(5, 1, n))
    elif name == "gradual":
        data = rng.normal(0 + t * (5 / max(n, 1)), 1)
    elif name == "variance":
        data = rng.normal(0, 1 + t * (2 / max(n, 1)))
    elif name == "seasonal":
        data = rng.normal(np.sin(t / 100) * 3, 1)
    else:
        raise ValueError(f"Unknown scenario: {name}")

    return data.tolist()