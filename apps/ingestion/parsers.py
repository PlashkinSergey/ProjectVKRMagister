"""Строгий парсер Excel-файла с колонками time и value.

Проверки:
- Расширение .xlsx, MIME и magic bytes (PK\\x03\\x04).
- Размер файла ≤ max_size_mb.
- Кол-во строк ≤ max_rows, кол-во столбцов ≤ MAX_COLUMNS.
- Обязательные колонки time / value (case-insensitive), без дублей.
- value — конечное число (не NaN/Inf), |value| ≤ MAX_ABS_VALUE.
- time — даты/числа (Unix epoch) → naive UTC, неубывающая.
- Удаление пустых строк; min_rows.
"""
import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional

import numpy as np
import pandas as pd

ALLOWED_EXTENSIONS = (".xlsx",)
EXCEL_MIMES = {
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "application/octet-stream",
}
XLSX_MAGIC = b"PK\x03\x04"
MAX_COLUMNS = 100
MAX_ABS_VALUE = 1e15

SCENARIO_RE = re.compile(r"^[a-zA-Z0-9_\-]{1,64}$")


@dataclass
class ExcelParseResult:
    ok: bool
    error: Optional[str] = None
    values: list[float] = field(default_factory=list)
    timestamps: list[datetime] = field(default_factory=list)
    n_rows: int = 0


def _check_extension(filename: str) -> Optional[str]:
    if not filename:
        return None
    name = filename.lower()
    for ext in ALLOWED_EXTENSIONS:
        if name.endswith(ext):
            return ext
    return None


def _read_magic(file_obj) -> bytes:
    try:
        file_obj.seek(0)
        magic = file_obj.read(4)
        file_obj.seek(0)
        return magic
    except Exception:
        return b""


def _get_size(file_obj) -> Optional[int]:
    size = getattr(file_obj, "size", None)
    if size is not None:
        return int(size)
    try:
        file_obj.seek(0, 2)
        size = file_obj.tell()
        file_obj.seek(0)
        return int(size)
    except Exception:
        return None


def _numeric_unit(max_abs: float) -> str:
    if max_abs < 1e10:
        return "s"
    if max_abs < 1e13:
        return "ms"
    if max_abs < 1e16:
        return "us"
    return "ns"


def parse_excel(
    file_obj,
    *,
    max_rows: int = 200_000,
    max_size_mb: int = 10,
    min_rows: int = 1,
) -> ExcelParseResult:
    filename = getattr(file_obj, "name", "") or ""
    ext = _check_extension(filename)
    if ext is None:
        return ExcelParseResult(
            ok=False,
            error="Допустимы только файлы формата .xlsx",
        )

    size_bytes = _get_size(file_obj)
    if size_bytes is None:
        return ExcelParseResult(
            ok=False, error="Не удалось определить размер файла"
        )
    if size_bytes == 0:
        return ExcelParseResult(ok=False, error="Файл пуст")
    if size_bytes > max_size_mb * 1024 * 1024:
        return ExcelParseResult(
            ok=False, error=f"Файл больше {max_size_mb} МБ"
        )

    magic = _read_magic(file_obj)
    if not magic.startswith(XLSX_MAGIC):
        return ExcelParseResult(
            ok=False,
            error="Файл повреждён или не является корректным .xlsx",
        )

    ct = getattr(file_obj, "content_type", None)
    if ct and ct not in EXCEL_MIMES:
        return ExcelParseResult(
            ok=False, error="Недопустимый MIME-тип файла"
        )

    try:
        file_obj.seek(0)
        df = pd.read_excel(file_obj, engine="openpyxl")
    except Exception as exc:
        return ExcelParseResult(
            ok=False, error=f"Не удалось прочитать Excel-файл: {exc}"
        )

    if df.shape[1] > MAX_COLUMNS:
        return ExcelParseResult(
            ok=False, error=f"Слишком много столбцов (>{MAX_COLUMNS})"
        )

    df.columns = [str(c).strip().lower() for c in df.columns]

    for required in ("time", "value"):
        if df.columns.tolist().count(required) > 1:
            return ExcelParseResult(
                ok=False,
                error=f"Колонка '{required}' встречается более одного раза",
            )

    missing = {"time", "value"} - set(df.columns)
    if missing:
        return ExcelParseResult(
            ok=False,
            error=f"Отсутствуют обязательные колонки: {', '.join(sorted(missing))}",
        )

    df = df[["time", "value"]].copy()
    df = df.dropna(how="any")
    if df.empty:
        return ExcelParseResult(
            ok=False, error="Файл не содержит данных"
        )

    if len(df) > max_rows:
        return ExcelParseResult(
            ok=False,
            error=f"Слишком много строк: {len(df)} > {max_rows}",
        )
    if len(df) < min_rows:
        return ExcelParseResult(
            ok=False,
            error=f"Слишком мало строк: {len(df)} < {min_rows}",
        )

    # value — строго числа, конечные, в разумных пределах
    try:
        values_series = pd.to_numeric(df["value"], errors="coerce")
    except Exception as exc:
        return ExcelParseResult(
            ok=False, error=f"Колонка 'value' содержит нечисловые значения: {exc}"
        )

    if values_series.isna().any():
        return ExcelParseResult(
            ok=False,
            error="Колонка 'value' содержит пропуски или нечисловые значения",
        )

    values_np = values_series.to_numpy(dtype=float)
    if not np.isfinite(values_np).all():
        return ExcelParseResult(
            ok=False,
            error="Колонка 'value' содержит бесконечные значения",
        )
    if (np.abs(values_np) > MAX_ABS_VALUE).any():
        return ExcelParseResult(
            ok=False,
            error=f"Колонка 'value' содержит значения по модулю больше {MAX_ABS_VALUE:g}",
        )

    # time — datetime
    raw_time = df["time"]

    if pd.api.types.is_datetime64_any_dtype(raw_time):
        parsed = raw_time
    elif pd.api.types.is_numeric_dtype(raw_time):
        try:
            max_abs = float(np.nanmax(np.abs(raw_time.astype(float).to_numpy())))
        except Exception:
            max_abs = 0.0
        unit = _numeric_unit(max_abs)
        try:
            parsed = pd.to_datetime(raw_time, unit=unit, errors="raise")
        except Exception as exc:
            return ExcelParseResult(
                ok=False,
                error=f"Не удалось разобрать колонку 'time': {exc}",
            )
    else:
        try:
            parsed = pd.to_datetime(raw_time, errors="raise")
        except Exception as exc:
            return ExcelParseResult(
                ok=False, error=f"Не удалось разобрать колонку 'time': {exc}"
            )

    if hasattr(parsed, "dt") and getattr(parsed.dt, "tz", None) is not None:
        parsed = parsed.dt.tz_convert("UTC").dt.tz_localize(None)

    if parsed.isna().any():
        return ExcelParseResult(
            ok=False,
            error="Колонка 'time' содержит пустые или некорректные значения",
        )

    ts_ns = parsed.astype("int64").to_numpy()
    if (np.diff(ts_ns) < 0).any():
        return ExcelParseResult(
            ok=False,
            error="Колонка 'time' должна быть неубывающей (строки отсортированы по времени)",
        )

    timestamps = [ts.to_pydatetime() for ts in parsed]
    values = [float(v) for v in values_np]

    return ExcelParseResult(
        ok=True,
        values=values,
        timestamps=timestamps,
        n_rows=len(values),
    )