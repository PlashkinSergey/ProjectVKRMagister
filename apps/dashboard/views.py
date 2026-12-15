from asgiref.sync import sync_to_async
from django.http import Http404
from django.shortcuts import render
from django.utils import timezone

from apps.streams.deps import container
from apps.users.decorators import async_login_required


@sync_to_async(thread_sensitive=True)
def _render(request, template_name, context):
    return render(request, template_name, context)


@sync_to_async(thread_sensitive=True)
def _render_404(request, template_name, context):
    response = render(request, template_name, context)
    response.status_code = 404
    return response


def _detector_dict(d):
    return {
        "code": d.code,
        "name": d.name,
        "kind": d.kind,
        "description": d.description,
        "default_threshold": d.default_threshold,
        "params": d.params,
    }


def _event_dict(e):
    return {
        "id": e.id,
        "detected_at": e.detected_at,
        "algorithm": e.detector.code if e.detector else "unknown",
        "score": e.score,
        "threshold": e.threshold,
        "confirmed": e.confirmed,
        "session_id": e.session_id,
    }


@sync_to_async(thread_sensitive=True)
def _map_session_card(s):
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


@sync_to_async(thread_sensitive=True)
def _map_session_detailed(s):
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


@sync_to_async(thread_sensitive=True)
def _map_event(e):
    return _event_dict(e)


@sync_to_async(thread_sensitive=True)
def _map_detector(d):
    return _detector_dict(d)


@sync_to_async(thread_sensitive=True)
def _map_overview_metrics(metrics):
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


@sync_to_async(thread_sensitive=True)
def _prepare_session_view(db_session, db_events, db_metrics):
    detectors = list(db_session.detectors.all())
    selected_set = {d.code for d in detectors}
    detectors_info = [_detector_dict(d) for d in detectors]

    session = {
        "id": db_session.id,
        "status": db_session.status,
        "source": {"name": db_session.dataset.name},
    }
    events = [_event_dict(e) for e in db_events]

    if db_metrics:
        labels = [timezone.localtime(m.timestamp).strftime("%H:%M:%S") for m in db_metrics]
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


@sync_to_async(thread_sensitive=True)
def _build_dashboard_data(session, metrics, events, detectors):
    selected_set = {d.code for d in detectors}
    detectors_info = [_detector_dict(d) for d in detectors]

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

    session_info = {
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
        "session": session_info,
        "stats": stats,
        "metrics": metrics_data,
        "events": events_data,
        "algo_distribution": algo_distribution,
        "detectors_info": detectors_info,
        "flags": flags,
    }


@async_login_required
async def index(request):
    user = request.auth_user

    async with container.uow() as uow:
        total_sessions = await uow.sessions.acount_for_user(user)
        db_sessions = await uow.sessions.alist_for_user(user, limit=6)
        db_events = await uow.events.alist_recent_for_user(user, limit=5)
        event_stats = await uow.events.astats_for_user(user)
        avg_pvalue = await uow.metrics.aavg_ks_pvalue_for_user(user)
        algo_dist_rows = await uow.events.aalgo_distribution_for_user(user)
        latest_session = await uow.sessions.alatest_with_metrics_for_user(user)
        overview_raw = (
            await uow.metrics.alist_since(latest_session.id)
            if latest_session else []
        )
        detectors = await uow.detectors.alist_active()

    sessions = [await _map_session_card(s) for s in db_sessions]
    events = [await _map_event(e) for e in db_events]
    detectors_info = [await _map_detector(d) for d in detectors]
    overview_metrics = await _map_overview_metrics(overview_raw)

    algo_distribution = {
        "labels": [r["code"].upper() for r in algo_dist_rows],
        "values": [r["count"] for r in algo_dist_rows],
    }

    avg_pvalue_str = f"{avg_pvalue:.4f}" if avg_pvalue is not None else "—"

    stats = [
        {
            "icon": "bi-collection",
            "value": str(total_sessions),
            "label": "Всего сессий",
            "accent": "indigo",
        },
        {
            "icon": "bi-broadcast-pin",
            "value": str(event_stats["total"]),
            "label": "События дрейфа",
            "accent": "amber",
        },
        {
            "icon": "bi-check-circle",
            "value": str(event_stats["confirmed"]),
            "label": "Подтверждено",
            "accent": "green",
        },
        {
            "icon": "bi-speedometer2",
            "value": avg_pvalue_str,
            "label": "Средний p-value",
            "accent": "purple",
        },
    ]

    return await _render(request, "dashboard/index.html", {
        "page_title": "Общая статистика",
        "stats": stats,
        "sessions": sessions,
        "events": events,
        "overview_metrics": overview_metrics,
        "algo_distribution": algo_distribution,
        "detectors_info": detectors_info,
    })


@async_login_required
async def sessions_list_view(request):
    user = request.auth_user

    async with container.uow() as uow:
        db_sessions = await uow.sessions.alist_for_user(user, limit=100)
        detectors = await uow.detectors.alist_active()

    sessions = [await _map_session_detailed(s) for s in db_sessions]
    detectors_info = [await _map_detector(d) for d in detectors]

    return await _render(request, "dashboard/sessions.html", {
        "page_title": "Сессии анализа",
        "sessions": sessions,
        "detectors_info": detectors_info,
    })


@async_login_required
async def session_view(request, session_id):
    user = request.auth_user

    async with container.uow() as uow:
        db_session = await uow.sessions.aget_for_user(user, session_id)
        if not db_session:
            raise Http404("Сессия не найдена")
        db_events = await uow.events.alist_for_session(session_id)
        db_metrics = await uow.metrics.alist_since(session_id)

    payload = await _prepare_session_view(db_session, db_events, db_metrics)

    return await _render(request, "dashboard/session.html", {
        "page_title": f"Сессия #{session_id}",
        "session": payload["session"],
        "metrics": payload["metrics"],
        "events": payload["events"],
        "detectors_info": payload["detectors_info"],
        "stats": payload["stats"],
        **payload["flags"],
    })


@async_login_required
async def session_dashboard_view(request, session_id):
    user = request.auth_user

    async with container.uow() as uow:
        db_session = await uow.sessions.aget_for_user(user, session_id)
        if not db_session:
            return await _render_404(request, "dashboard/session_dashboard.html", {
                "page_title": f"Дашборд сессии #{session_id}",
                "not_found": True,
                "session_id": session_id,
            })

        db_events = await uow.events.alist_for_session(session_id)
        db_metrics = await uow.metrics.alist_since(session_id)

    @sync_to_async(thread_sensitive=True)
    def _get_session_detectors(sess):
        return list(sess.detectors.all())

    session_detectors = await _get_session_detectors(db_session)
    data = await _build_dashboard_data(db_session, db_metrics, db_events, session_detectors)

    return await _render(request, "dashboard/session_dashboard.html", {
        "page_title": f"Дашборд сессии #{session_id}",
        "session_id": session_id,
        "session": data["session"],
        "stats": data["stats"],
        "metrics": data["metrics"],
        "events": data["events"],
        "algo_distribution": data["algo_distribution"],
        "detectors_info": data["detectors_info"],
        "not_found": False,
        **data["flags"],
    })