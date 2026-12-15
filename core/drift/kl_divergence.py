"""KL-дивергенция по гистограммам."""
from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class KLResult:
    value: float
    drift_detected: bool


def detect_kl(reference: np.ndarray, current: np.ndarray,
              threshold: float, bins: int) -> KLResult:
    if len(current) < 2 or len(reference) < 2:
        return KLResult(0.0, False)

    edges = np.histogram_bin_edges(
        np.concatenate([reference, current]), bins=bins
    )
    eps = 1e-9
    p = np.histogram(reference, bins=edges, density=True)[0] + eps
    q = np.histogram(current, bins=edges, density=True)[0] + eps
    kl = float(np.sum(p * np.log(p / q)))
    return KLResult(kl, bool(kl > threshold))