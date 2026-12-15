from dataclasses import dataclass


@dataclass(frozen=True)
class DriftConfig:
    """Конфиг алгоритмов. Приходит из settings.DRIFT_CONFIG."""

    reference_window: int
    current_window: int
    snapshot_every: int
    adwin_delta: float
    ks_threshold: float
    kl_threshold: float
    kl_bins: int
    consensus_enabled: bool
    consensus_lookback: int

    @classmethod
    def from_dict(cls, d: dict) -> "DriftConfig":
        return cls(**d)