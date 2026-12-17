"""Чистые sync-функции представления данных для дашбордов.

Никакой async-логики и ORM-обвязки — только преобразование объектов модели
в plain dicts. Используются из async-views через sync_to_async.
"""
from django.utils import timezone


# --------------------------------------------------------------------------- #
#  Сессии
# --------------------------------------------------------------------------- #

def session_card(s) -> dict:
    """Краткая карточка сессии для главной."""
    return {
        "id": s.id,
        "name": s.dataset.name,
        "source_type": s.dataset.dataset_type,
        "scenario": s.scenario or s.dataset.dataset_type,
        "status": s.status,
        "started_at": s.started_at,
        "events_count": getattr(s, "events_count", 0),
        "points_count": s.dataset.size_rows,
    }


def session_detailed(s) -> dict:
    """Строка таблицы на странице /sessions/."""
    events_count = getattr(s, "events_count", 0)
    detectors = list(s.detectors.all())
    algorithms = [d.code.upper() for d in detectors] if detectors else []
    return {
        "id": s.id,
        "name": s.dataset.name,
        "source_type": s.dataset.dataset_type,
        "scenario": s.scenario or s.dataset.dataset_type,
        "status": s.status,
        "started_at": s.started_at,
        "has_drift": events_count > 0,
        "events_count": events_count,
        "points_count": s.dataset.size_rows,
        "algorithms": algorithms,
    }


def session_info(s) -> dict:
    """Краткая шапка сессии для /sessions/<id>/."""
    return {
        "id": s.id,
        "status": s.status,
        "source": {"name": s.dataset.name},
    }


# --------------------------------------------------------------------------- #
#  События, детекторы, метрики
# --------------------------------------------------------------------------- #

def event_dict(e) -> dict:
    return {
        "id": e.id,
        "detected_at": e.detected_at,
        "algorithm": e.detector.code if e.detector else "unknown",
        "score": e.score,
        "threshold": e.threshold,
        "confirmed": e.confirmed,
        "session_id": e.session_id,
    }


def detector_dict(d) -> dict:
    return {
        "code": d.code,
        "name": d.name,
        "kind": d.kind,
        "description": d.description,
        "default_threshold": d.default_threshold,
        "params": d.params,
    }


def metrics_dict(metrics) -> dict:
    if not metrics:
        return {"labels": [], "mean": [], "ks": [], "kl": []}
    labels = [timezone.localtime(m.timestamp).strftime("%H:%M:%S") for m in metrics]
    return {
        "labels": labels,
        "mean": [m.mean_value if m.mean_value is not None else 0 for m in metrics],
        "ks": [m.ks_pvalue if m.ks_pvalue is not None else 1 for m in metrics],
        "kl": [m.kl_value if m.kl_value is not None else 0 for m in metrics],
    }


def overview_metrics_dict(metrics) -> dict:
    if not metrics:
        return {"labels": [], "mean": []}
    return {
        "labels": [
            timezone.localtime(m.timestamp).strftime("%H:%M:%S") for m in metrics
        ],
        "mean": [
            round(m.mean_value, 3) if m.mean_value is not None else 0
            for m in metrics
        ],
    }


# --------------------------------------------------------------------------- #
#  Агрегаты для страницы сессии
# --------------------------------------------------------------------------- #

def build_session_stats(db_session, db_events, db_metrics) -> dict:
    total_points = db_session.dataset.size_rows if db_session.dataset else 0
    ks_values = [m.ks_pvalue for m in db_metrics if m.ks_pvalue is not None]
    avg_pvalue = sum(ks_values) / len(ks_values) if ks_values else None

    return {
        "total_points": total_points,
        "events_count": len(db_events),
        "confirmed_count": sum(1 for e in db_events if e.confirmed),
        "avg_pvalue": f"{avg_pvalue:.4f}" if avg_pvalue is not None else "—",
        "snapshots_count": len(db_metrics),
    }


def prepare_session_view(db_session, db_events, db_metrics) -> dict:
    """Собирает контекст для краткого просмотра сессии."""
    detectors = list(db_session.detectors.all())
    selected_set = {d.code for d in detectors}
    detectors_info = [detector_dict(d) for d in detectors]

    session = session_info(db_session)
    events = [event_dict(e) for e in db_events]

    if db_metrics:
        labels = [
            timezone.localtime(m.timestamp).strftime("%H:%M:%S")
            for m in db_metrics
        ]
        metrics = {
            "labels": labels,
            "mean": [m.mean_value if m.mean_value is not None else 0 for m in db_metrics],
            "ks": [m.ks_pvalue if m.ks_pvalue is not None else 1 for m in db_metrics],
            "kl": [m.kl_value if m.kl_value is not None else 0 for m in db_metrics],
        }
    else:
        metrics = {"labels": [], "mean": [], "ks": [], "kl": []}

    ks_values = [m.ks_pvalue for m in db_metrics if m.ks_pvalue is not None]
    avg_pvalue = sum(ks_values) / len(ks_values) if ks_values else None

    stats = {
        "total_points": db_session.dataset.size_rows if db_session.dataset else 0,
        "events_count": len(db_events),
        "confirmed_count": sum(1 for e in db_events if e.confirmed),
        "avg_pvalue": f"{avg_pvalue:.4f}" if avg_pvalue is not None else "—",
        "snapshots_count": len(db_metrics),
    }

    flags = {
        "show_ks_chart": bool({"ks", "consensus"} & selected_set),
        "show_kl_chart": bool({"kl", "consensus"} & selected_set),
    }

    return {
        "session": session,
        "events": events,
        "metrics": metrics,
        "detectors_info": detectors_info,
        "stats": stats,
        "flags": flags,
    }


def build_dashboard_data(session, metrics, events, detectors) -> dict:
    """Собирает полный контекст для /sessions/<id>/dashboard/."""
    selected_set = {d.code for d in detectors}
    detectors_info = [detector_dict(d) for d in detectors]

    total_points = session.dataset.size_rows if session.dataset else 0
    ks_values = [m.ks_pvalue for m in metrics if m.ks_pvalue is not None]
    avg_pvalue = sum(ks_values) / len(ks_values) if ks_values else None

    stats = {
        "total_points": total_points,
        "events_count": len(events),
        "confirmed_count": sum(1 for e in events if e.confirmed),
        "avg_pvalue": f"{avg_pvalue:.4f}" if avg_pvalue is not None else "—",
        "snapshots_count": len(metrics),
    }

    metrics_data = None
    if metrics:
        labels = [
            timezone.localtime(m.timestamp).strftime("%H:%M:%S") for m in metrics
        ]
        metrics_data = {
            "labels": labels,
            "mean": [m.mean_value if m.mean_value is not None else 0 for m in metrics],
            "std": [m.std_value if m.std_value is not None else 0 for m in metrics],
            "ks_pvalue": [m.ks_pvalue if m.ks_pvalue is not None else 1 for m in metrics],
            "ks_statistic": [m.ks_statistic if m.ks_statistic is not None else 0 for m in metrics],
            "kl_value": [m.kl_value if m.kl_value is not None else 0 for m in metrics],
            "adwin_value": [m.adwin_value if m.adwin_value is not None else 0 for m in metrics],
            "window_size": [m.window_size for m in metrics],
        }

    algo_counts: dict[str, int] = {}
    events_data = []
    for e in events:
        code = e.detector.code if e.detector else "unknown"
        algo_counts[code] = algo_counts.get(code, 0) + 1
        events_data.append({
            "id": e.id,
            "detected_at": timezone.localtime(e.detected_at).strftime("%d.%m.%Y %H:%M:%S"),
            "algorithm": code,
            "drift_type": e.drift_type,
            "score": e.score,
            "threshold": e.threshold,
            "confirmed": e.confirmed,
        })

    algo_distribution = {
        "labels": [c.upper() for c in algo_counts.keys()],
        "values": list(algo_counts.values()),
    }

    session_data = {
        "id": session.id,
        "status": session.status,
        "source_name": session.dataset.name if session.dataset else "—",
        "source_type": session.dataset.dataset_type if session.dataset else "unknown",
        "scenario": session.scenario or "—",
        "started_at": session.started_at,
        "finished_at": session.finished_at,
    }

    flags = {
        "show_adwin_chart": bool({"adwin", "consensus"} & selected_set),
        "show_ks_chart": bool({"ks", "consensus"} & selected_set),
        "show_kl_chart": bool({"kl", "consensus"} & selected_set),
    }

    return {
        "session": session_data,
        "stats": stats,
        "metrics": metrics_data,
        "events": events_data,
        "algo_distribution": algo_distribution,
        "detectors_info": detectors_info,
        "flags": flags,
    }