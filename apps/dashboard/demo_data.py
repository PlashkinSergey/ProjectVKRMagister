"""Синтетические данные для фронтенд-прототипа."""
import math
import random
from datetime import datetime, timedelta

random.seed(42)


def demo_sessions(n=6):
    """Краткая информация для карточек на главной."""
    scenarios = ["abrupt", "gradual", "variance", "seasonal"]
    statuses = ["running", "finished", "finished", "finished"]
    out = []
    for i in range(n):
        out.append({
            "id": i + 1,
            "name": f"Сессия #{i+1} — {random.choice(scenarios)}",
            "source_type": random.choice(["synthetic", "excel"]),
            "scenario": random.choice(scenarios),
            "status": random.choice(statuses),
            "started_at": datetime.now() - timedelta(hours=i * 3),
            "events_count": random.randint(0, 8),
            "points_count": random.randint(500, 5000),
        })
    return out


def demo_sessions_detailed(n=15):
    """Детальная информация для таблицы 'Сессии анализа'."""
    scenarios = ["abrupt", "gradual", "variance", "seasonal", "excel_upload"]
    statuses = ["running", "finished", "finished", "finished"]
    out = []
    for i in range(n):
        # Генерируем логику: примерно в 75% случаев дрейф есть
        has_drift = random.choice([True, False, True, True])
        events_count = random.randint(1, 12) if has_drift else 0

        out.append({
            "id": 100 + i,
            "name": f"Сессия #{100 + i}",
            "source_type": random.choice(["synthetic", "excel"]),
            "scenario": random.choice(scenarios),
            "status": random.choice(statuses),
            "started_at": datetime.now() - timedelta(days=i, hours=random.randint(1, 23)),
            "has_drift": has_drift,
            "events_count": events_count,
            "points_count": random.randint(1500, 10000),
            "algorithms": random.sample(["ADWIN", "KS", "KL", "Consensus"], k=random.randint(1, 3)) if has_drift else [],
        })
    return out


def demo_metrics(points=200):
    labels, mean, ks, kl = [], [], [], []
    base = datetime.now() - timedelta(seconds=points * 2)
    for i in range(points):
        shift = 1 if i > points // 2 else 0
        labels.append((base + timedelta(seconds=i * 2)).strftime("%H:%M:%S"))
        mean.append(round(random.gauss(0 + shift * 4, 1), 3))
        ks.append(round(max(0.001, min(1.0, (0.7 if shift else 0.85) + random.gauss(0, 0.05))), 4))
        kl.append(round(max(0.0, 0.05 + random.gauss(0, 0.02) + shift * 0.35), 4))
    return {"labels": labels, "mean": mean, "ks": ks, "kl": kl}


def demo_events(n=12):
    algos = ["adwin", "ks", "kl", "consensus"]
    out = []
    for i in range(n):
        algo = random.choice(algos)
        out.append({
            "id": i + 1,
            "detected_at": datetime.now() - timedelta(minutes=i * 7),
            "algorithm": algo,
            "score": round(random.uniform(0.01, 0.9), 4),
            "threshold": 0.05 if algo == "ks" else 0.1,
            "confirmed": random.random() > 0.35,
            "session_id": random.randint(1, 6),
        })
    return out


def demo_stat_cards():
    return [
        {"icon": "bi-collection", "value": "128", "label": "Всего сессий", "accent": "indigo",
         "trend": "12%", "trend_positive": True},
        {"icon": "bi-broadcast-pin", "value": "42", "label": "События дрейфа", "accent": "amber",
         "trend": "8%", "trend_positive": True},
        {"icon": "bi-check-circle", "value": "31", "label": "Подтверждено", "accent": "green",
         "trend": "5%", "trend_positive": True},
        {"icon": "bi-speedometer2", "value": "0.05", "label": "Средний p-value", "accent": "purple",
         "trend": "2%", "trend_positive": False},
    ]


def demo_dashboard_bundle():
    points = 120
    labels = [f"T{i}" for i in range(points)]
    synthetic_stream = [
        round(math.sin(i / 8) * 2 + random.gauss(0, 0.6) + (3 if i > 60 else 0), 3)
        for i in range(points)
    ]
    ks_series = [
        round(max(0.001, min(1.0, 0.9 - (i / points) * 0.85 + random.gauss(0, 0.03))), 4)
        for i in range(points)
    ]
    kl_series = [
        round(max(0.0, 0.05 + (i / points) * 0.4 + random.gauss(0, 0.03)), 4)
        for i in range(points)
    ]
    adwin_flags = [1 if abs(random.gauss(0, 1)) > 2.2 else 0 for _ in range(points)]

    return {
        "labels": labels,
        "stream": synthetic_stream,
        "ks": ks_series,
        "kl": kl_series,
        "adwin": adwin_flags,
        "algo_distribution": {
            "labels": ["ADWIN", "KS", "KL", "Consensus"],
            "values": [18, 32, 22, 9],
        },
        "session_bars": {
            "labels": ["Сессия 1", "Сессия 2", "Сессия 3", "Сессия 4", "Сессия 5"],
            "values": [12, 27, 8, 19, 5],
        },
        "sparklines": [
            [round(random.gauss(0, 1), 2) for _ in range(20)],
            [round(1 + random.gauss(0, 1), 2) for _ in range(20)],
            [round(2 + random.gauss(0, 1), 2) for _ in range(20)],
        ],
    }