"""Парсер Excel-файла с колонками time и value."""
from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional

import pandas as pd


@dataclass
class ExcelParseResult:
    ok: bool
    error: Optional[str] = None
    values: list[float] = field(default_factory=list)
    timestamps: list[datetime] = field(default_factory=list)


def _parse_timestamps(series: pd.Series) -> list[datetime]:
    try:
        if pd.api.types.is_numeric_dtype(series):
            max_val = float(series.abs().max())
            if max_val < 1e10:
                parsed = pd.to_datetime(series, unit="s")
            elif max_val < 1e13:
                parsed = pd.to_datetime(series, unit="ms")
            else:
                parsed = pd.to_datetime(series, unit="ns")
        else:
            parsed = pd.to_datetime(series)
    except Exception as exc:
        raise ValueError(f"Не удалось разобрать колонку time: {exc}") from exc

    if hasattr(parsed, "dt"):
        tz = getattr(parsed.dt, "tz", None)
        if tz is not None:
            parsed = parsed.dt.tz_convert("UTC").dt.tz_localize(None)

    return [ts.to_pydatetime() for ts in parsed]


def parse_excel(
    file_obj,
    *,
    max_rows: int = 200_000,
    max_size_mb: int = 10,
) -> ExcelParseResult:
    try:
        file_obj.seek(0)
    except Exception:
        pass

    size_bytes = getattr(file_obj, "size", None)
    if size_bytes is None:
        try:
            file_obj.seek(0, 2)
            size_bytes = file_obj.tell()
            file_obj.seek(0)
        except Exception:
            size_bytes = None

    if size_bytes and size_bytes > max_size_mb * 1024 * 1024:
        return ExcelParseResult(
            ok=False, error=f"Файл больше {max_size_mb} MB"
        )

    try:
        df = pd.read_excel(file_obj)
    except Exception as exc:
        return ExcelParseResult(
            ok=False, error=f"Не удалось прочитать Excel: {exc}"
        )

    df.columns = [str(c).strip().lower() for c in df.columns]
    missing = {"time", "value"} - set(df.columns)
    if missing:
        return ExcelParseResult(
            ok=False,
            error=f"В файле отсутствуют колонки: {', '.join(sorted(missing))}",
        )

    if len(df) > max_rows:
        return ExcelParseResult(
            ok=False,
            error=f"Слишком много строк ({len(df)} > {max_rows})",
        )

    df = df[["time", "value"]].dropna()
    if df.empty:
        return ExcelParseResult(ok=False, error="Файл не содержит данных")

    try:
        values = df["value"].astype(float).tolist()
    except Exception as exc:
        return ExcelParseResult(
            ok=False, error=f"Колонка value должна быть числом: {exc}"
        )

    try:
        timestamps = _parse_timestamps(df["time"])
    except ValueError as exc:
        return ExcelParseResult(ok=False, error=str(exc))

    if len(values) != len(timestamps):
        return ExcelParseResult(
            ok=False, error="Разная длина колонок time и value"
        )

    return ExcelParseResult(
        ok=True, values=values, timestamps=timestamps
    )