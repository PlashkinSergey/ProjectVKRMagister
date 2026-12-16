from asgiref.sync import sync_to_async
from django.shortcuts import render

from apps.streams.deps import container
from apps.users.decorators import async_login_required


def _serialize_detectors_sync(detectors):
    return [
        {
            "code": d.code,
            "name": d.name,
            "kind": d.kind,
            "description": d.description,
            "default_threshold": d.default_threshold,
            "params": d.params,
        }
        for d in detectors
    ]


@async_login_required
async def upload(request):
    async with container.uow() as uow:
        detectors = await uow.detectors.alist_active()

    detectors_info = await sync_to_async(
        _serialize_detectors_sync, thread_sensitive=True
    )(detectors)

    return await sync_to_async(render, thread_sensitive=True)(
        request,
        "ingestion/upload.html",
        {
            "page_title": "Загрузка Excel",
            "detectors_info": detectors_info,
        },
    )


@async_login_required
async def synthetic(request):
    async with container.uow() as uow:
        detectors = await uow.detectors.alist_active()

    detectors_info = await sync_to_async(
        _serialize_detectors_sync, thread_sensitive=True
    )(detectors)

    return await sync_to_async(render, thread_sensitive=True)(
        request,
        "ingestion/synthetic.html",
        {
            "page_title": "Синтетика",
            "detectors_info": detectors_info,
        },
    )