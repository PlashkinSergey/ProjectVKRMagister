"""Пайплайн детекции: ADWIN (онлайн) + KS и KL (батч) + Consensus."""
from collections import deque
from dataclasses import dataclass, field
from typing import Optional

import numpy as np

from .adwin import ADWIN
from .config import DriftConfig
from .kl_divergence import detect_kl
from .ks_test import detect_ks

# Сколько подряд идущих "не-дрейфовых" снимков нужно, чтобы выйти из состояния дрейфа.
# Защищает от дребезга p-value / KL около порога в переходный период.
KS_KL_HYSTERESIS = 3


@dataclass
class DriftSignal:
    seq: int = 0
    adwin_fired: bool = False
    adwin_width: int = 0
    ks_statistic: Optional[float] = None
    ks_pvalue: Optional[float] = None
    ks_drift: Optional[bool] = None
    kl_value: Optional[float] = None
    kl_drift: Optional[bool] = None
    mean: Optional[float] = None
    std: Optional[float] = None
    window_size: int = 0
    snapshot_due: bool = False
    events: list[dict] = field(default_factory=list)


class DriftPipeline:
    def __init__(
        self,
        reference: np.ndarray,
        cfg: DriftConfig,
        enabled_algorithms: Optional[list[str]] = None,
    ):
        self.cfg = cfg
        self.reference = np.asarray(reference, dtype=float)

        if enabled_algorithms:
            self.enabled = set(enabled_algorithms)
        else:
            self.enabled = {"adwin", "ks", "kl", "consensus"}

        self.need_adwin = "adwin" in self.enabled or "consensus" in self.enabled
        self.need_ks = "ks" in self.enabled or "consensus" in self.enabled
        self.need_kl = "kl" in self.enabled or "consensus" in self.enabled

        self.adwin = ADWIN(delta=cfg.adwin_delta) if self.need_adwin else None
        self.buffer: deque[float] = deque(maxlen=cfg.current_window)
        self._n = 0

        # Эпизоды + счётчики гистерезиса
        self._ks_in_drift = False
        self._ks_non_drift_streak = 0
        self._kl_in_drift = False
        self._kl_non_drift_streak = 0

        # Консенсус
        self._last_adwin_fire_n: Optional[int] = None
        self._adwin_last_event_n: Optional[int] = None
        self._consensus_armed = False
        self._consensus_pending_until_n: Optional[int] = None

    def push(self, value: float) -> DriftSignal:
        self._n += 1
        self.buffer.append(float(value))
        sig = DriftSignal(seq=self._n - 1)

        # ---------- ADWIN ----------
        if self.adwin is not None:
            self.adwin.update(value)
            sig.adwin_width = self.adwin.width

            if self.adwin.drift_detected:
                sig.adwin_fired = True
                self._last_adwin_fire_n = self._n

                if "consensus" in self.enabled:
                    self._consensus_armed = True
                    verify_window = max(
                        self.cfg.consensus_lookback,
                        self.cfg.current_window,
                    )
                    self._consensus_pending_until_n = self._n + verify_window

                if "adwin" in self.enabled:
                    cooldown = max(25, self.cfg.snapshot_every)
                    if (self._adwin_last_event_n is None
                            or (self._n - self._adwin_last_event_n) >= cooldown):
                        sig.events.append({
                            "detector_code": "adwin",
                            "drift_type": "concept",
                            "score": float(self.adwin.width),
                            "threshold": float(self.cfg.adwin_delta),
                            "confirmed": True,
                            "details": {
                                "n": self._n,
                                "width": self.adwin.width,
                                "delta": self.cfg.adwin_delta,
                            },
                        })
                        self._adwin_last_event_n = self._n

        # ---------- Батчевые тесты и консенсус ----------
        if (len(self.buffer) == self.cfg.current_window
                and self._n % self.cfg.snapshot_every == 0):

            cur = np.asarray(self.buffer, dtype=float)
            sig.snapshot_due = True
            sig.mean = float(cur.mean())
            sig.std = float(cur.std())
            sig.window_size = len(cur)

            ks_result = None
            kl_result = None

            # ---------- KS ----------
            if self.need_ks:
                ks_result = detect_ks(self.reference, cur, self.cfg.ks_threshold)
                sig.ks_statistic = ks_result.statistic
                sig.ks_pvalue = ks_result.p_value
                sig.ks_drift = ks_result.drift_detected

                if "ks" in self.enabled:
                    if ks_result.drift_detected:
                        self._ks_non_drift_streak = 0
                        if not self._ks_in_drift:
                            sig.events.append({
                                "detector_code": "ks",
                                "drift_type": "concept",
                                "score": float(ks_result.p_value),
                                "threshold": float(self.cfg.ks_threshold),
                                "confirmed": True,
                                "details": {
                                    "statistic": ks_result.statistic,
                                    "p_value": ks_result.p_value,
                                    "n": self._n,
                                },
                            })
                            self._ks_in_drift = True
                    else:
                        if self._ks_in_drift:
                            self._ks_non_drift_streak += 1
                            if self._ks_non_drift_streak >= KS_KL_HYSTERESIS:
                                self._ks_in_drift = False
                                self._ks_non_drift_streak = 0

            # ---------- KL ----------
            if self.need_kl:
                kl_result = detect_kl(
                    self.reference,
                    cur,
                    self.cfg.kl_threshold,
                    self.cfg.kl_bins,
                )
                sig.kl_value = kl_result.value
                sig.kl_drift = kl_result.drift_detected

                if "kl" in self.enabled:
                    if kl_result.drift_detected:
                        self._kl_non_drift_streak = 0
                        if not self._kl_in_drift:
                            sig.events.append({
                                "detector_code": "kl",
                                "drift_type": "concept",
                                "score": float(kl_result.value),
                                "threshold": float(self.cfg.kl_threshold),
                                "confirmed": True,
                                "details": {
                                    "value": kl_result.value,
                                    "n": self._n,
                                },
                            })
                            self._kl_in_drift = True
                    else:
                        if self._kl_in_drift:
                            self._kl_non_drift_streak += 1
                            if self._kl_non_drift_streak >= KS_KL_HYSTERESIS:
                                self._kl_in_drift = False
                                self._kl_non_drift_streak = 0

            # ---------- Консенсус ----------
            if "consensus" in self.enabled and self._consensus_armed:
                if (self._consensus_pending_until_n is not None
                        and self._n <= self._consensus_pending_until_n):
                    ks_confirms = bool(ks_result and ks_result.drift_detected)
                    kl_confirms = bool(kl_result and kl_result.drift_detected)

                    if ks_confirms or kl_confirms:
                        supporting = []
                        if ks_confirms:
                            supporting.append("ks")
                        if kl_confirms:
                            supporting.append("kl")

                        sig.events.append({
                            "detector_code": "consensus",
                            "drift_type": "concept",
                            "score": 1.0,
                            "threshold": 0.0,
                            "confirmed": True,
                            "details": {
                                "adwin": True,
                                "ks": ks_confirms,
                                "kl": kl_confirms,
                                "supporting": supporting,
                                "n": self._n,
                                "adwin_fire_n": self._last_adwin_fire_n,
                            },
                        })
                        self._consensus_armed = False
                        self._consensus_pending_until_n = None
                else:
                    self._consensus_armed = False
                    self._consensus_pending_until_n = None

        return sig