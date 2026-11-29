"""`TestItem` (CR-5/CR-6): what is tested. Moved from the v1 as it was: a «Módulo» (v1 `module_groups`) is a SYSTEM
item that groups components; a «Componente» (v1 `modules`) is a COMPONENT item — a backend with its API contract
and operations, a frontend, or both. Everything the v1 record carried that the model does not name yet (operations,
the imported contract, its environments and modules, its tap) stays in `definition`, so the v1 reads what it always
did; `api_contracts` and API_OPERATION children come when the contract is redesigned."""
from __future__ import annotations

import dataclasses
import datetime as dt
import enum

from feid_quality.shared_kernel.errors import InvalidValue

from .component import component_flags, component_module_group_ids

MAX_NAME = 255


class TestItemKind(str, enum.Enum):
    __test__ = False
    SYSTEM = 'SYSTEM'                 # a «Módulo»: a business domain that groups components
    COMPONENT = 'COMPONENT'           # a «Componente»: a backend, a frontend or both
    API_OPERATION = 'API_OPERATION'
    SCREEN = 'SCREEN'
    BOT = 'BOT'
    AGENT = 'AGENT'
    MCP_SERVER = 'MCP_SERVER'
    OTHER = 'OTHER'


@dataclasses.dataclass(frozen=True)
class TestItem:
    __test__ = False

    id: str
    project_id: str
    kind: TestItemKind
    name: str
    created_by: str
    created_at: dt.datetime
    updated_by: str
    updated_at: dt.datetime
    parent_id: str | None = None
    description: str = ''
    definition: dict = dataclasses.field(default_factory=dict)
    revision: int = 1

    def __post_init__(self) -> None:
        if not (self.name or '').strip():
            raise InvalidValue('El nombre es obligatorio')
        if len(self.name) > MAX_NAME:
            raise InvalidValue(f'El nombre admite hasta {MAX_NAME} caracteres')

    @property
    def module_ids(self) -> list[str]:
        """The «Módulos» (SYSTEM items) a component belongs to; none for any other kind."""
        return component_module_group_ids(self.definition) if self.kind is TestItemKind.COMPONENT else []

    @property
    def exposes(self) -> tuple[bool, bool]:
        """(backend, frontend) of a component; (False, False) for any other kind."""
        return component_flags(self.definition) if self.kind is TestItemKind.COMPONENT else (False, False)
