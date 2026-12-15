"""KS-тест (критерий согласия Колмогорова)."""
from dataclasses import dataclass

import numpy as np
from scipy import stats


@dataclass(frozen=True)
class KSResult:
    statistic: float
    p_value: float
    drift_detected: bool


def detect_ks(reference: np.ndarray, current: np.ndarray, threshold: float) -> KSResult:
    if len(current) < 2 or len(reference) < 2:
        return KSResult(0.0, 1.0, False)
    stat, p = stats.ks_2samp(reference, current)
    return KSResult(float(stat), float(p), bool(p < threshold))