"""
Генератор тестового Excel-файла с abrupt-дрейфом (20000 точек).
Колонки: time (дата/время) и value (число).

Запуск:
    python scripts/generate_sample_excel.py
    python scripts/generate_sample_excel.py --n 20000 --shift-at 10000 --output my.xlsx
"""
import argparse
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd


def generate_abrupt(
    n: int = 20_000,
    shift_at: int = 10_000,
    mean_before: float = 0.0,
    mean_after: float = 5.0,
    std: float = 1.0,
    seed: int = 42,
) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    t = np.arange(n)

    # abrupt: резкий сдвиг среднего в точке shift_at
    values = np.where(
        t < shift_at,
        rng.normal(mean_before, std, n),
        rng.normal(mean_after, std, n),
    )

    start = datetime(2026, 1, 1, 0, 0, 0)
    timestamps = [start + timedelta(seconds=i) for i in range(n)]

    return pd.DataFrame({
        "time": timestamps,
        "value": np.round(values, 4),
    })


def main():
    parser = argparse.ArgumentParser(description="Generate sample Excel with abrupt drift")
    parser.add_argument("--n", type=int, default=20_000, help="Количество точек")
    parser.add_argument("--shift-at", type=int, default=10_000,
                        help="Индекс точки, в которой происходит сдвиг")
    parser.add_argument("--mean-before", type=float, default=0.0)
    parser.add_argument("--mean-after", type=float, default=5.0)
    parser.add_argument("--std", type=float, default=1.0)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--output", default="abrupt_20000.xlsx")
    args = parser.parse_args()

    df = generate_abrupt(
        n=args.n,
        shift_at=args.shift_at,
        mean_before=args.mean_before,
        mean_after=args.mean_after,
        std=args.std,
        seed=args.seed,
    )

    out_path = Path(args.output)
    df.to_excel(out_path, index=False)

    print(f"Файл создан: {out_path.resolve()}")
    print(f"  строк:        {len(df)}")
    print(f"  сдвиг в точке: {args.shift_at}")
    print(f"  mean до:      {args.mean_before}")
    print(f"  mean после:   {args.mean_after}")
    print(f"  std:          {args.std}")
    print()
    print("Первые 3 строки:")
    print(df.head(3).to_string(index=False))
    print()
    print("Строки около сдвига (10000-10002):")
    print(df.iloc[args.shift_at - 1:args.shift_at + 2].to_string(index=False))


if __name__ == "__main__":
    main()