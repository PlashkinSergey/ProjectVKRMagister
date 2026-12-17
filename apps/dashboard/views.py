from asgiref.sync import sync_to_async
from django.http import Http404
from django.shortcuts import render

from apps.streams.deps import container
from apps.streams.search import parse_search_query
from apps.users.decorators import async_login_required
from .presenters import (
    build_dashboard_data,
    build_session_stats,
    detector_dict,
    event_dict,
    metrics_dict,
    overview_metrics_dict,
    prepare_session_view,
    session_card,
    session_detailed,
    session_info,
)


# --------------------------------------------------------------------------- #
#  Async-обёртки (одна sync_to_async на список, а не на элемент)
# --------------------------------------------------------------------------- #

@sync_to_async(thread_sensitive=True)
def _render(request, template_name, context):
    return render(request, template_name, context)


@sync_to_async(thread_sensitive=True)
def _render_404(request, template_name, context):
    response = render(request, template_name, context)
    response.status_code = 404
    return response


@sync_to_async(thread_sensitive=True)
def _map_session_cards(sessions):
    return [session_card(s) for s in sessions]


@sync_to_async(thread_sensitive=True)
def _map_sessions_detailed(sessions):
    return [session_detailed(s) for s in sessions]


@sync_to_async(thread_sensitive=True)
def _map_events(events):
    return [event_dict(e) for e in events]


@sync_to_async(thread_sensitive=True)
def _map_detectors(detectors):
    return [detector_dict(d) for d in detectors]


@sync_to_async(thread_sensitive=True)
def _map_overview_metrics(metrics):
    return overview_metrics_dict(metrics)


@sync_to_async(thread_sensitive=True)
def _prepare_session(db_session, db_events, db_metrics):
    return prepare_session_view(db_session, db_events, db_metrics)


@sync_to_async(thread_sensitive=True)
def _build_dashboard(db_session, db_metrics, db_events, detectors):
    return build_dashboard_data(db_session, db_metrics, db_events, detectors)


# --------------------------------------------------------------------------- #
#  Views
# --------------------------------------------------------------------------- #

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

    sessions = await _map_session_cards(db_sessions)
    events = await _map_events(db_events)
    detectors_info = await _map_detectors(detectors)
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
    q = (request.GET.get("q") or "").strip()[:200]

    async with container.uow() as uow:
        db_sessions = await uow.sessions.alist_for_user(
            user, limit=100, q=q or None
        )
        detectors = await uow.detectors.alist_active()

    sessions = await _map_sessions_detailed(db_sessions)
    detectors_info = await _map_detectors(detectors)

    applied_filters: list[str] = []
    unrecognized: list[str] = []
    sort_label = None

    if q:
        parsed = parse_search_query(q)
        applied_filters = parsed.applied
        unrecognized = parsed.unrecognized
        sort_label = parsed.sort

    return await _render(request, "dashboard/sessions.html", {
        "page_title": "Сессии анализа",
        "sessions": sessions,
        "detectors_info": detectors_info,
        "search_query": q,
        "applied_filters": applied_filters,
        "unrecognized_tokens": unrecognized,
        "sort_label": sort_label,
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

    payload = await _prepare_session(db_session, db_events, db_metrics)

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
    def _get_detectors(sess):
        return list(sess.detectors.all())

    session_detectors = await _get_detectors(db_session)
    data = await _build_dashboard(db_session, db_metrics, db_events, session_detectors)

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