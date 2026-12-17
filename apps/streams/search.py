"""Парсер поискового запроса для списка сессий анализа.

Поддерживаемые операторы (все через Django ORM, без raw-SQL):

    #42                 — точный ID
    id:42               — точный ID
    id:10-20            — диапазон ID (включительно)
    scenario:abrupt     — сценарий (icontains)
    status:finished     — статус (exact)
    type:synthetic      — тип источника (exact), синоним source:
    algo:ks             — используется алгоритм (по коду детектора)
    user:admin          — автор сессии (icontains по username)
    drift:yes|no        — есть ли дрейф (наличие событий), синонимы has:drift, no:drift
    events:>5           — количество событий (>, >=, <, <=, =)
    points:>1000        — количество точек в датасете
    after:2026-01-01    — started_at >= дата
    before:2026-12-31   — started_at <= дата (включительно)
    date:2026-12-17     — конкретный день
    sort:events         — сортировка: started_at, -started_at, events, -events, points, -points
    Простые слова (без ":") — OR по сценарию, статусу, имени/типу датасета,
        автору, коду детектора и точному ID (если число).

Разные токены объединяются по AND.
"""
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Optional

from django.db.models import Q

MAX_QUERY_LENGTH = 200
MAX_TOKENS = 12

ID_EXACT_RE = re.compile(r"^#(\d{1,18})$")
ID_KV_RE = re.compile(r"^id:(\d{1,18})$")
ID_RANGE_RE = re.compile(r"^id:(\d{1,18})-(\d{1,18})$")
EVENTS_RE = re.compile(r"^events:(>=|<=|>|<)?(\d{1,18})$")
POINTS_RE = re.compile(r"^points:(>=|<=|>|<)?(\d{1,18})$")
DATE_ISO_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

SORT_MAP = {
    "started_at": "started_at",
    "-started_at": "-started_at",
    "events": "events",
    "-events": "-events",
    "points": "points",
    "-points": "-points",
}


@dataclass
class SearchParseResult:
    query: Q = field(default_factory=Q)
    applied: list[str] = field(default_factory=list)
    unrecognized: list[str] = field(default_factory=list)
    sort: Optional[str] = None


def _parse_date(value: str) -> Optional[datetime]:
    if not DATE_ISO_RE.match(value):
        return None
    try:
        return datetime.strptime(value, "%Y-%m-%d")
    except ValueError:
        return None


def _num_condition(prefix: str, op: Optional[str], n: int) -> Q:
    if op == ">":
        return Q(**{f"{prefix}__gt": n})
    if op == ">=":
        return Q(**{f"{prefix}__gte": n})
    if op == "<":
        return Q(**{f"{prefix}__lt": n})
    if op == "<=":
        return Q(**{f"{prefix}__lte": n})
    return Q(**{prefix: n})


def _simple_token_q(term: str) -> Q:
    cond = (
        Q(scenario__icontains=term)
        | Q(status__icontains=term)
        | Q(dataset__name__icontains=term)
        | Q(dataset__dataset_type__icontains=term)
        | Q(created_by__username__icontains=term)
        | Q(detectors__code__icontains=term)
    )
    if term.isdigit() and len(term) <= 18:
        cond |= Q(pk=int(term))
    return cond


def parse_search_query(raw: Optional[str]) -> SearchParseResult:
    result = SearchParseResult()
    if not raw:
        return result

    text = raw.strip()[:MAX_QUERY_LENGTH]
    if not text:
        return result

    tokens = text.split()
    if len(tokens) > MAX_TOKENS:
        tokens = tokens[:MAX_TOKENS]

    for token in tokens:
        # --- #42 ---
        m = ID_EXACT_RE.match(token)
        if m:
            result.query &= Q(pk=int(m.group(1)))
            result.applied.append(f"id={m.group(1)}")
            continue

        # --- id:42 ---
        m = ID_KV_RE.match(token)
        if m:
            result.query &= Q(pk=int(m.group(1)))
            result.applied.append(f"id={m.group(1)}")
            continue

        # --- id:10-20 ---
        m = ID_RANGE_RE.match(token)
        if m:
            lo, hi = int(m.group(1)), int(m.group(2))
            if lo > hi:
                lo, hi = hi, lo
            result.query &= Q(pk__gte=lo, pk__lte=hi)
            result.applied.append(f"id={lo}..{hi}")
            continue

        # --- events:>5 ---
        m = EVENTS_RE.match(token)
        if m:
            op, n = m.group(1), int(m.group(2))
            result.query &= _num_condition("events_count", op, n)
            result.applied.append(f"events{op or '='}{n}")
            continue

        # --- points:>1000 ---
        m = POINTS_RE.match(token)
        if m:
            op, n = m.group(1), int(m.group(2))
            result.query &= _num_condition("dataset__size_rows", op, n)
            result.applied.append(f"points{op or '='}{n}")
            continue

        # --- key:value ---
        if ":" in token:
            key, _, value = token.partition(":")
            key = key.lower().strip()
            value = value.strip()
            if not value:
                result.unrecognized.append(token)
                continue

            if key == "scenario":
                result.query &= Q(scenario__icontains=value)
                result.applied.append(f"scenario~{value}")
                continue

            if key == "status":
                result.query &= Q(status=value.lower())
                result.applied.append(f"status={value.lower()}")
                continue

            if key in ("type", "source"):
                result.query &= Q(dataset__dataset_type=value.lower())
                result.applied.append(f"type={value.lower()}")
                continue

            if key == "algo":
                result.query &= Q(detectors__code__iexact=value)
                result.applied.append(f"algo={value.lower()}")
                continue

            if key == "user":
                result.query &= Q(created_by__username__icontains=value)
                result.applied.append(f"user~{value}")
                continue

            if key == "drift":
                v = value.lower()
                if v in ("yes", "true", "1"):
                    result.query &= Q(events_count__gt=0)
                    result.applied.append("drift=yes")
                elif v in ("no", "false", "0"):
                    result.query &= Q(events_count=0)
                    result.applied.append("drift=no")
                else:
                    result.unrecognized.append(token)
                continue

            if key == "has":
                v = value.lower()
                if v == "drift":
                    result.query &= Q(events_count__gt=0)
                    result.applied.append("drift=yes")
                else:
                    result.unrecognized.append(token)
                continue

            if key == "no":
                v = value.lower()
                if v == "drift":
                    result.query &= Q(events_count=0)
                    result.applied.append("drift=no")
                else:
                    result.unrecognized.append(token)
                continue

            if key == "after":
                dt = _parse_date(value)
                if dt is None:
                    result.unrecognized.append(token)
                    continue
                result.query &= Q(started_at__gte=dt)
                result.applied.append(f"after={value}")
                continue

            if key == "before":
                dt = _parse_date(value)
                if dt is None:
                    result.unrecognized.append(token)
                    continue
                result.query &= Q(started_at__lt=dt + timedelta(days=1))
                result.applied.append(f"before={value}")
                continue

            if key == "date":
                dt = _parse_date(value)
                if dt is None:
                    result.unrecognized.append(token)
                    continue
                result.query &= Q(
                    started_at__gte=dt,
                    started_at__lt=dt + timedelta(days=1),
                )
                result.applied.append(f"date={value}")
                continue

            if key == "sort":
                v = value.lower()
                if v in SORT_MAP:
                    result.sort = v
                else:
                    result.unrecognized.append(token)
                continue

            result.unrecognized.append(token)
            continue

        # --- простое слово ---
        result.query &= _simple_token_q(token)
        result.applied.append(token)

    return result