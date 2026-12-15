"""
Идемпотентное заполнение справочников приложения streams.

Используется:
- в data-миграции 0002_seed_catalog.py (передаётся apps из schema_editor);
- в management-команде `python manage.py seed_catalog`;
- при необходимости — в сервисном коде / post_migrate.
"""
from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger(__name__)


# --------------------------------------------------------------------------- #
#  Определения справочников — единый источник правды для всех вызовов.
# --------------------------------------------------------------------------- #

HYPOTHESES: list[dict[str, Any]] = [
    {
        "code": "kolmogorov",
        "name": "Критерий согласия Колмогорова (KS)",
        "null_hypothesis": "Распределения эталонной и текущей выборок совпадают.",
        "alternative_hypothesis": "Распределения различаются.",
        "confidence_level": 0.95,
    },
]

ML_ALGORITHMS: list[dict[str, Any]] = [
    {
        "code": "not_applicable",
        "name": "Не применимо",
        "kind": "none",
        "description": "Детектор не опирается на ML-алгоритм.",
    },
]

ML_TASKS: list[dict[str, Any]] = [
    {
        "code": "classification",
        "name": "Классификация",
        "description": "ML-задача, на которую влияет дрейф данных.",
    },
]

METRICS: list[dict[str, Any]] = [
    {
        "code": "adwin_value",
        "name": "ADWIN delta",
        "formula": "delta ADWIN",
        "unit": "доля",
        "default_threshold": 0.002,
    },
    {
        "code": "adwin_drift",
        "name": "ADWIN: флаг дрейфа",
        "formula": "boolean",
        "unit": "bool",
        "default_threshold": None,
    },
    {
        "code": "ks_statistic",
        "name": "KS statistic",
        "formula": "D",
        "unit": "доля",
        "default_threshold": None,
    },
    {
        "code": "ks_pvalue",
        "name": "KS p-value",
        "formula": "p",
        "unit": "доля",
        "default_threshold": 0.05,
    },
    {
        "code": "kl_value",
        "name": "KL-дивергенция",
        "formula": "D_KL(P||Q)",
        "unit": "нат",
        "default_threshold": 0.1,
    },
    {
        "code": "mean",
        "name": "Среднее значение",
        "formula": "mean(x)",
        "unit": "ед.",
        "default_threshold": None,
    },
    {
        "code": "std",
        "name": "Стандартное отклонение",
        "formula": "std(x)",
        "unit": "ед.",
        "default_threshold": None,
    },
    {
        "code": "window_size",
        "name": "Размер окна",
        "formula": "N",
        "unit": "точек",
        "default_threshold": None,
    },
]

# Detectors ссылаются на справочники по code — резолвим в момент вставки.
DETECTORS: list[dict[str, Any]] = [
    {
        "code": "adwin",
        "name": "ADWIN",
        "kind": "online",
        "description": "Adaptive Windowing — онлайн-детектор изменения среднего.",
        "default_threshold": 0.002,
        "params": {"delta": 0.002},
        "hypothesis_code": None,
        "ml_algorithm_code": "not_applicable",
        "is_active": True,
    },
    {
        "code": "ks",
        "name": "KS-тест",
        "kind": "offline",
        "description": "Критерий согласия Колмогорова между эталоном и окном.",
        "default_threshold": 0.05,
        "params": {},
        "hypothesis_code": "kolmogorov",
        "ml_algorithm_code": "not_applicable",
        "is_active": True,
    },
    {
        "code": "kl",
        "name": "KL-дивергенция",
        "kind": "offline",
        "description": "Информационная мера различия распределений (по гистограммам).",
        "default_threshold": 0.1,
        "params": {"bins": 30},
        "hypothesis_code": None,
        "ml_algorithm_code": "not_applicable",
        "is_active": True,
    },
    {
        "code": "consensus",
        "name": "Consensus",
        "kind": "consensus",
        "description": "Правило подтверждения: ADWIN + (KS или KL) в окне lookback.",
        "default_threshold": None,
        "params": {"lookback": 50, "require": ["adwin", "ks|kl"]},
        "hypothesis_code": None,
        "ml_algorithm_code": "not_applicable",
        "is_active": True,
    },
]


# --------------------------------------------------------------------------- #
#  Ядро
# --------------------------------------------------------------------------- #

def _upsert(model, *, lookup: dict, defaults: dict, overwrite: bool, created_counter: list[int], updated_counter: list[int]):
    """
    Универсальный upsert.
    - overwrite=False: get_or_create (существующие не трогаем)
    - overwrite=True:  update_or_create (обновляем поля defaults)
    """
    if overwrite:
        obj, created = model.objects.update_or_create(**lookup, defaults=defaults)
        if created:
            created_counter.append(1)
        else:
            updated_counter.append(1)
    else:
        obj, created = model.objects.get_or_create(**lookup, defaults=defaults)
        if created:
            created_counter.append(1)
    return obj


def seed_catalog(app_registry=None, *, overwrite: bool = False, verbose: bool = False) -> dict[str, int]:
    """
    Заполняет все справочники приложения streams.

    :param app_registry: объект с методом get_model(app_label, model_name).
                         Если None — используется django.apps.apps (рантайм).
                         В data-миграции передавайте `apps` из RunPython.
    :param overwrite:    True — обновлять существующие записи полями по умолчанию.
                         False — только создавать отсутствующие (idempotent).
    :param verbose:      логировать итоговые счётчики.
    :return:             словарь {created, updated}.
    """
    if app_registry is None:
        from django.apps import apps as app_registry  # noqa: F401

    StatisticalHypothesis = app_registry.get_model("streams", "StatisticalHypothesis")
    MLAlgorithm = app_registry.get_model("streams", "MLAlgorithm")
    MLTask = app_registry.get_model("streams", "MLTask")
    MetricDefinition = app_registry.get_model("streams", "MetricDefinition")
    Detector = app_registry.get_model("streams", "Detector")

    created: list[int] = []
    updated: list[int] = []

    # 1. Гипотезы
    hyp_by_code: dict[str, Any] = {}
    for row in HYPOTHESES:
        data = dict(row)
        code = data.pop("code")
        hyp_by_code[code] = _upsert(
            StatisticalHypothesis,
            lookup={"code": code},
            defaults=data,
            overwrite=overwrite,
            created_counter=created,
            updated_counter=updated,
        )

    # 2. ML-алгоритмы
    ml_by_code: dict[str, Any] = {}
    for row in ML_ALGORITHMS:
        data = dict(row)
        code = data.pop("code")
        ml_by_code[code] = _upsert(
            MLAlgorithm,
            lookup={"code": code},
            defaults=data,
            overwrite=overwrite,
            created_counter=created,
            updated_counter=updated,
        )

    # 3. ML-задачи
    for row in ML_TASKS:
        data = dict(row)
        code = data.pop("code")
        _upsert(
            MLTask,
            lookup={"code": code},
            defaults=data,
            overwrite=overwrite,
            created_counter=created,
            updated_counter=updated,
        )

    # 4. Метрики
    for row in METRICS:
        data = dict(row)
        code = data.pop("code")
        _upsert(
            MetricDefinition,
            lookup={"code": code},
            defaults=data,
            overwrite=overwrite,
            created_counter=created,
            updated_counter=updated,
        )

    # 5. Детекторы (резолвим FK по code)
    for row in DETECTORS:
        data = dict(row)
        code = data.pop("code")
        hyp_code = data.pop("hypothesis_code")
        ml_code = data.pop("ml_algorithm_code")

        defaults = {
            **data,
            "statistical_hypothesis": hyp_by_code.get(hyp_code) if hyp_code else None,
            "ml_algorithm": ml_by_code.get(ml_code) if ml_code else None,
        }
        _upsert(
            Detector,
            lookup={"code": code},
            defaults=defaults,
            overwrite=overwrite,
            created_counter=created,
            updated_counter=updated,
        )

    result = {"created": len(created), "updated": len(updated)}
    if verbose:
        logger.info(
            "seed_catalog: created=%d, updated=%d",
            result["created"], result["updated"],
        )
    return result