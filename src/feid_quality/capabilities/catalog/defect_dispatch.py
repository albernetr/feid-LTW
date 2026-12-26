"""Delivering a defect to the project's tracker (E6.4b, CR-22): a work item of Azure DevOps or an issue of Jira, where the
project's defects go (`connectors`). Its evidence leaves only if the installation and the project both allow it (P12).
The tracker's state is read back on demand; «fixed there» moves the defect to RESOLVED, and verifying in LTW can close or
reactivate it there."""
from __future__ import annotations

import dataclasses
import datetime as dt
import html
import json
import logging
import uuid

from pydantic import BaseModel, Field

from feid_quality.modules.defects import api as defects
from feid_quality.modules.governance import api as governance
from feid_quality.platform import trackers
from feid_quality.platform.persistence.schema import utc_now
from feid_quality.shared_kernel.effects import EffectClass
from feid_quality.shared_kernel.errors import PreconditionFailed

from ..context import CapabilityContext
from ..descriptor import Capability
from .connectors import tracker_client
from .defect_documents import as_file, field_labels
from .defects import DEFECT, DefectOut, DefectRef, out, versioned

_log = logging.getLogger(__name__)
_REF = dict(requires_project=True)
LABEL = 'LTW'   # how what comes from here is tagged there
_EVENTS = ('defect.reported', 'defect.changed')


class DispatchOut(BaseModel):
    id: str
    connector_id: str
    connector_name: str
    provider: str
    target: str
    status: str
    external_id: str | None
    external_url: str | None
    external_status: str
    external_category: str
    fixed_outside: bool
    linked: bool
    error: str
    dispatched_by: str
    dispatched_at: dt.datetime
    last_synced_at: dt.datetime | None


def _dispatch_out(ctx: CapabilityContext, x: defects.DefectDispatch) -> DispatchOut:
    connector = governance.find_connector(ctx.connection, x.connector_id)
    return DispatchOut(id=x.id, connector_id=x.connector_id, connector_name=connector.name if connector else '(eliminado)',
                       provider=connector.provider if connector else '', target=x.target, status=x.status.value,
                       external_id=x.external_id, external_url=x.external_url, external_status=x.external_status,
                       external_category=x.external_category, fixed_outside=x.fixed_outside, linked=x.linked,
                       error=x.error, dispatched_by=x.dispatched_by, dispatched_at=x.dispatched_at,
                       last_synced_at=x.last_synced_at)


class DispatchesOutput(BaseModel):
    dispatches: list[DispatchOut] = Field(description='La más reciente al final: es la entrega vigente')


def _dispatches(ctx: CapabilityContext, data: DefectRef) -> DispatchesOutput:
    return DispatchesOutput(dispatches=[_dispatch_out(ctx, x) for x in
                                        defects.dispatches(ctx.connection, data.defect_id, ctx.project_id)])


def _destination(ctx: CapabilityContext):
    found = governance.defect_destination(ctx.connection, ctx.project_id)
    if found is None:
        raise PreconditionFailed('Este proyecto no tiene a dónde entregar sus defectos: elige un gestor en '
                                 '«Integraciones» (destino de defectos del proyecto)')
    connector, policy, access = found
    if not access.allowed:
        raise PreconditionFailed(access.reason)
    return connector, policy, governance.EVIDENCE in access.data_policy.allowed_data


class PreviewOutput(BaseModel):
    connector_name: str
    provider: str
    target: str
    work_item_type: str
    evidence_allowed: bool = Field(description='La instalación y el proyecto dejan salir la evidencia')
    has_evidence: bool = Field(description='Tiene el ltw.failure/1 de una ejecución')
    title: str
    text: str = Field(description='Lo que se envía como descripción o pasos para reproducir')


def _preview(ctx: CapabilityContext, data: DefectRef) -> PreviewOutput:
    found = defects.get(ctx.connection, data.defect_id, ctx.project_id)
    connector, connection, evidence = _destination(ctx)
    sent = defects.dispatch_content(found, field_labels(ctx, found))
    return PreviewOutput(connector_name=connector.name, provider=connector.provider, target=connection.target,
                         work_item_type=connection.work_item_type, evidence_allowed=evidence,
                         has_evidence=bool(found.failure_brief), title=sent['title'], text=sent['text'])


class DispatchInput(DefectRef):
    existing_id: str | None = Field(None, max_length=64, description='Vincular a un work item o issue que ya existe')
    include_evidence: bool = Field(True, description='Adjuntar la evidencia (solo si la política lo permite)')


class DispatchOutput(BaseModel):
    ok: bool
    message: str
    warning: bool = Field(False, description='Se entregó, pero algo de lo que iba con él no')
    defect: DefectOut
    dispatch: DispatchOut | None


def _evidence_files(ctx: CapabilityContext, found: defects.Defect) -> tuple[list[tuple[str, bytes, str]], str]:
    """([(name, content, media type)], what could not be prepared): its ltw.failure/1 and the defect as a PDF. They are
    prepared before anything is created there."""
    files = [(f'{found.code or found.id[:8]}.ltw.json',
              json.dumps(found.failure_brief, indent=2, ensure_ascii=False, default=str).encode('utf-8'), 'application/json')]
    try:
        files.append((*as_file(ctx, found, 'pdf'), 'application/pdf'))
    except Exception as exc:   # no browser to print it with: the rest is delivered all the same
        _log.warning('The PDF of %s could not be made', found.code, exc_info=True)
        return files, f'el PDF no se pudo generar ({type(exc).__name__})'
    return files, ''


def _placed(client, target: str, item_type: str, found: defects.Defect, sent: dict, existing_id: str | None) -> tuple[dict, str]:
    """(the item there, its category): a new one, or the one that already existed."""
    if not existing_id:
        item = client.create(target, item_type, sent['title'], sent['html'], sent['text'], found.severity.value,
                             found.priority.value, [LABEL])
        return item, 'open'
    state = client.state(target, existing_id)
    return {'id': existing_id, 'url': client.url(target, existing_id), 'state': state['name']}, state['category']


def _dispatch(ctx: CapabilityContext, data: DispatchInput) -> DispatchOutput:
    """The item there is what counts: once it exists (or was found) the defect is delivered, and what could not go with
    it —a comment, its evidence— is told."""
    found = defects.get(ctx.connection, data.defect_id, ctx.project_id)
    if found.status not in (defects.DefectStatus.DETECTED, defects.DefectStatus.CONFIRMED):
        raise PreconditionFailed('Solo se entrega un defecto detectado o confirmado')
    connector, connection, evidence = _destination(ctx)
    target, existing_id = connection.target, (data.existing_id or '').strip() or None
    client = tracker_client(connector)
    sent = defects.dispatch_content(found, field_labels(ctx, found))
    wanted = data.include_evidence and evidence and bool(found.failure_brief)
    files, problem = _evidence_files(ctx, found) if wanted else ([], '')
    at = utc_now()
    base = dict(id=str(uuid.uuid4()), defect_id=found.id, connector_id=connector.id, target=target,
                dispatched_by=ctx.actor.id, dispatched_at=at)
    try:
        item, category = _placed(client, target, connection.work_item_type, found, sent, existing_id)
    except trackers.TrackerError as exc:
        failed = defects.DefectDispatch(status=defects.DispatchStatus.FAILED, error=str(exc), **base)
        defects.record_dispatch(ctx.connection, found.id, project_id=ctx.project_id, dispatch=failed,
                                by=ctx.actor.id, at=at)
        ctx.touch(DEFECT, found.id, found.version)
        return DispatchOutput(ok=False, message=str(exc), defect=out(found), dispatch=_dispatch_out(ctx, failed))
    attached, problems = 0, [problem] if problem else []
    try:
        if existing_id:
            client.comment(target, item['id'], sent['html'], sent['text'])
        for filename, content, media_type in files:
            client.attach(target, item['id'], filename, content, media_type)
            attached += 1
    except trackers.TrackerError as exc:
        problems.append(str(exc))
    dispatch = defects.DefectDispatch(
        status=defects.DispatchStatus.SENT, external_id=item['id'], external_url=item['url'],
        external_status=item.get('state') or '', external_category=category, linked=bool(existing_id),
        error='Se entregó, pero ' + '; '.join(problems) if problems else '', **base)
    before, after = defects.record_dispatch(ctx.connection, found.id, project_id=ctx.project_id, dispatch=dispatch,
                                            by=ctx.actor.id, at=at)
    versioned(ctx, before, after, f'Entregado a {connector.name}: {item["id"]}')
    note = f'{"Vinculado a" if existing_id else "Creado"} {item["id"]} en {connector.name}'
    note += f' con {attached} adjunto(s)' if attached else ''
    note += '; sin evidencia (la política no la deja salir)' if data.include_evidence and found.failure_brief and not evidence else ''
    note += '. Pero ' + '; '.join(problems) if problems else ''
    return DispatchOutput(ok=True, message=note, warning=bool(problems), defect=out(after),
                          dispatch=_dispatch_out(ctx, dispatch))


def _current(ctx: CapabilityContext, found: defects.Defect):
    dispatch = defects.current_dispatch(ctx.connection, found.id)
    if dispatch is None:
        raise PreconditionFailed('El defecto no se ha entregado a ningún gestor')
    connector = governance.find_connector(ctx.connection, dispatch.connector_id)
    if connector is None:
        raise PreconditionFailed('El gestor al que se entregó ya no existe en la instalación')
    access = governance.connector_access(ctx.connection, connector, None)   # what the installation allows today
    if not access.allowed:
        raise PreconditionFailed(access.reason)
    return dispatch, connector


class SyncOutput(BaseModel):
    ok: bool
    message: str
    changed: bool = Field(description='El defecto cambió de estado por lo que dice el gestor')
    defect: DefectOut
    dispatch: DispatchOut | None


def _sync(ctx: CapabilityContext, data: DefectRef) -> SyncOutput:
    found = defects.get(ctx.connection, data.defect_id, ctx.project_id)
    dispatch = defects.current_dispatch(ctx.connection, found.id)
    try:
        dispatch, connector = _current(ctx, found)
        state = tracker_client(connector).state(dispatch.target, dispatch.external_id)
    except (trackers.TrackerError, PreconditionFailed) as exc:
        ctx.touch(DEFECT, found.id, found.version)
        return SyncOutput(ok=False, message=str(exc), changed=False, defect=out(found),
                          dispatch=_dispatch_out(ctx, dispatch) if dispatch else None)
    synced = dataclasses.replace(dispatch, status=defects.DispatchStatus.SYNCED, external_status=state['name'],
                                 external_category=state['category'], last_synced_at=utc_now())
    before, after = defects.record_sync(ctx.connection, found.id, project_id=ctx.project_id, dispatch=synced,
                                        by=ctx.actor.id, at=utc_now())
    versioned(ctx, before, after, f'Corregido según {connector.name}')
    return SyncOutput(ok=True, message=f'{dispatch.external_id}: {state["name"]}', changed=after.version != before.version,
                      defect=out(after), dispatch=_dispatch_out(ctx, synced))


class NotifyInput(DefectRef):
    action: str = Field(..., pattern='^(close|reactivate)$', description='close: verificado; reactivate: sigue fallando')
    note: str = ''


def _notify(ctx: CapabilityContext, data: NotifyInput) -> SyncOutput:
    """After a verification in LTW: closes the item there (it passed) or reactivates it with a comment (it did not)."""
    found = defects.get(ctx.connection, data.defect_id, ctx.project_id)
    dispatch, connector = _current(ctx, found)
    client = tracker_client(connector)
    last = found.verifications[-1] if found.verifications else None
    passed = data.action == 'close'
    text = (f'Verificado en LTW: la prueba que detectó {found.code or "el defecto"} pasó.' if passed else
            f'Verificado en LTW: la prueba que detectó {found.code or "el defecto"} sigue fallando.') + \
        (f' Ejecución {last.execution_id}.' if last else '') + (f' {data.note}' if data.note else '')
    try:
        client.comment(dispatch.target, dispatch.external_id, f'<p>{html.escape(text)}</p>', text)
        name = client.move(dispatch.target, dispatch.external_id, 'done' if passed else 'open')
    except trackers.TrackerError as exc:
        ctx.touch(DEFECT, found.id, found.version)
        return SyncOutput(ok=False, message=str(exc), changed=False, defect=out(found),
                          dispatch=_dispatch_out(ctx, dispatch))
    synced = dataclasses.replace(dispatch, status=defects.DispatchStatus.SYNCED, external_status=name,
                                 external_category='done' if passed else 'open', last_synced_at=utc_now())
    defects.record_sync(ctx.connection, found.id, project_id=ctx.project_id, dispatch=synced, by=ctx.actor.id,
                        at=utc_now())
    ctx.touch(DEFECT, found.id, found.version)
    return SyncOutput(ok=True, message=f'{dispatch.external_id}: {name}', changed=False, defect=out(found),
                      dispatch=_dispatch_out(ctx, synced))


CAPABILITIES = [
    Capability('defects.dispatches', 'Lista las entregas de un defecto a gestores externos.', EffectClass.READ,
               DefectRef, DispatchesOutput, _dispatches, **_REF),
    Capability('defects.dispatch_preview', 'Muestra lo que saldría hacia el gestor del proyecto, y si la evidencia '
               'puede salir.', EffectClass.READ, DefectRef, PreviewOutput, _preview, **_REF),
    Capability('defects.dispatch', 'Entrega el defecto al gestor del proyecto: crea el work item o el issue (o lo '
               'vincula a uno existente) y adjunta la evidencia si la política lo permite.', EffectClass.EXECUTE,
               DispatchInput, DispatchOutput, _dispatch, events=_EVENTS, **_REF),
    Capability('defects.sync', 'Lee el estado del work item o issue; si el gestor lo da por corregido, el defecto '
               'queda corregido esperando la verificación.', EffectClass.EXECUTE, DefectRef, SyncOutput, _sync,
               events=_EVENTS, **_REF),
    Capability('defects.notify_tracker', 'Tras verificar en LTW: cierra el work item (pasó) o lo reactiva con un '
               'comentario (sigue fallando).', EffectClass.EXECUTE, NotifyInput, SyncOutput, _notify,
               events=_EVENTS, **_REF),
]
