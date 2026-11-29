"""Test item capabilities (CR-5/CR-6): the project's modules (SYSTEM) and components (COMPONENT), and in time the
rest of what is tested. Moved from the v1 as it was: whatever the v1 record carried travels in `definition`."""
from __future__ import annotations

import datetime as dt

from pydantic import BaseModel, ConfigDict, Field

from feid_quality.modules.test_items import api as test_items
from feid_quality.platform.persistence.schema import utc_now
from feid_quality.shared_kernel.artifacts import ArtifactType
from feid_quality.shared_kernel.effects import EffectClass
from feid_quality.shared_kernel.errors import NotFound

from ..context import CapabilityContext
from ..descriptor import Capability

TEST_ITEM = ArtifactType.TEST_ITEM.value


class _Input(BaseModel):
    model_config = ConfigDict(extra='forbid')


class TestItemOut(BaseModel):
    __test__ = False
    id: str
    project_id: str
    parent_id: str | None
    kind: str
    name: str
    description: str
    definition: dict
    module_ids: list[str] = Field(description='Solo un componente: los módulos a los que pertenece')
    exposes_backend: bool = Field(description='Solo un componente: expone un backend')
    exposes_frontend: bool = Field(description='Solo un componente: expone un frontend')
    revision: int
    created_by: str
    created_at: dt.datetime
    updated_by: str
    updated_at: dt.datetime


def _out(i: test_items.TestItem) -> TestItemOut:
    derived = {'module_ids', 'exposes_backend', 'exposes_frontend'}
    values = {k: getattr(i, k) for k in TestItemOut.model_fields if k not in derived}
    values['kind'] = i.kind.value
    values['module_ids'] = i.module_ids
    values['exposes_backend'], values['exposes_frontend'] = i.exposes
    return TestItemOut(**values)


def _own(ctx: CapabilityContext, item_id: str) -> test_items.TestItem:
    found = test_items.get_item(ctx.connection, item_id)
    if found is None or found.project_id != ctx.project_id:
        raise NotFound('Objeto de prueba inexistente', test_item_id=item_id)
    return found


class ListInput(_Input):
    kind: test_items.TestItemKind | None = None


class ListOutput(BaseModel):
    items: list[TestItemOut] = Field(description='Los más recientes primero')


def _list(ctx: CapabilityContext, data: ListInput) -> ListOutput:
    return ListOutput(items=[_out(i) for i in test_items.list_items(ctx.connection, ctx.project_id, data.kind)])


class ItemRef(_Input):
    test_item_id: str = Field(..., max_length=36)


class ItemOutput(BaseModel):
    item: TestItemOut


def _get(ctx: CapabilityContext, data: ItemRef) -> ItemOutput:
    found = _own(ctx, data.test_item_id)
    ctx.touch(TEST_ITEM, found.id, found.revision)
    return ItemOutput(item=_out(found))


class CreateInput(_Input):
    id: str | None = Field(None, max_length=36)
    kind: test_items.TestItemKind
    name: str = Field(..., max_length=255)
    parent_id: str | None = Field(None, max_length=36)
    description: str = Field('', max_length=20000)
    definition: dict = {}


def _create(ctx: CapabilityContext, data: CreateInput) -> ItemOutput:
    found = test_items.create_item(ctx.connection, project_id=ctx.project_id, kind=data.kind, name=data.name,
                                   by=ctx.actor.id, at=utc_now(), id=data.id, parent_id=data.parent_id,
                                   description=data.description, definition=data.definition)
    ctx.touch(TEST_ITEM, found.id, found.revision)
    return ItemOutput(item=_out(found))


class UpdateInput(_Input):
    test_item_id: str = Field(..., max_length=36)
    name: str | None = Field(None, max_length=255)
    parent_id: str | None = Field(None, max_length=36)
    description: str | None = Field(None, max_length=20000)
    definition: dict | None = None


def _update(ctx: CapabilityContext, data: UpdateInput) -> ItemOutput:
    current = _own(ctx, data.test_item_id)
    values = {k: getattr(data, k) for k in data.model_fields_set - {'test_item_id'}}
    found = test_items.update_item(ctx.connection, current.id, by=ctx.actor.id, at=utc_now(), **values)
    ctx.touch(TEST_ITEM, found.id, found.revision)
    return ItemOutput(item=_out(found))


class DeleteOutput(BaseModel):
    id: str


def _delete(ctx: CapabilityContext, data: ItemRef) -> DeleteOutput:
    found = _own(ctx, data.test_item_id)
    if found.kind is test_items.TestItemKind.COMPONENT:
        from .components import refuse_if_used       # a component in use is never deleted, whoever asks
        refuse_if_used(ctx, found.id, 'eliminar')
    test_items.delete_item(ctx.connection, found.id)
    ctx.touch(TEST_ITEM, found.id)
    return DeleteOutput(id=found.id)


_REF = dict(requires_project=True)
CAPABILITIES = [
    Capability('test_items.items.list', 'Lista los objetos de prueba del proyecto (módulos, componentes…), los más '
               'recientes primero.', EffectClass.READ, ListInput, ListOutput, _list, **_REF),
    Capability('test_items.items.get', 'Devuelve un objeto de prueba.', EffectClass.READ, ItemRef, ItemOutput, _get,
               **_REF),
    Capability('test_items.items.create', 'Registra un objeto de prueba: un módulo (SYSTEM), un componente '
               '(COMPONENT)…', EffectClass.WRITE, CreateInput, ItemOutput, _create, **_REF),
    Capability('test_items.items.update', 'Cambia un objeto de prueba.', EffectClass.WRITE, UpdateInput, ItemOutput,
               _update, **_REF),
    Capability('test_items.items.delete', 'Elimina un objeto de prueba. Irreversible.', EffectClass.DESTRUCTIVE,
               ItemRef, DeleteOutput, _delete, **_REF),
]
