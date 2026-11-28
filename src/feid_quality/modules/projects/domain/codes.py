"""Human codes of artifacts (HU-001, TC-014, CA-003, DEF-007): assigned by the server, unique in the project and never
reused. A prefix can be chosen only while no code of that type has been handed out (data-model.md section 3,
`artifact_code_counters`)."""
from __future__ import annotations

import dataclasses
import re

from feid_quality.shared_kernel.artifacts import ArtifactType
from feid_quality.shared_kernel.errors import InvalidValue, PreconditionFailed

PREFIX = re.compile(r'[A-Z0-9][A-Z0-9-]{0,9}')
CODED_TYPES = (ArtifactType.REQUIREMENT, ArtifactType.ACCEPTANCE_CRITERION, ArtifactType.TEST_SPECIFICATION,
               ArtifactType.DEFECT)
DEFAULT_PREFIXES = {ArtifactType.DEFECT: 'DEF'}   # a defect always has a code: taken on first use


def clean_prefix(prefix: str | None) -> str:
    prefix = (prefix or '').strip().upper()
    if not PREFIX.fullmatch(prefix):
        raise InvalidValue('El prefijo debe tener entre 1 y 10 caracteres: letras, números o guión')
    return prefix


def format_code(prefix: str, number: int) -> str:
    return f'{prefix}-{number:03d}'


@dataclasses.dataclass(frozen=True)
class CodeCounter:
    project_id: str
    artifact_type: ArtifactType
    prefix: str
    next_value: int = 1

    @property
    def used(self) -> int:
        return self.next_value - 1

    def with_prefix(self, prefix: str) -> 'CodeCounter':
        if self.used:
            raise PreconditionFailed('El identificador de este tipo ya está en uso en este proyecto — '
                                     'no se puede cambiar el prefijo')
        return dataclasses.replace(self, prefix=clean_prefix(prefix))

    def reserve(self, count: int) -> tuple['CodeCounter', list[str]]:
        """Hands out the next `count` codes, in order."""
        if count < 0:
            raise InvalidValue('La cantidad de códigos no puede ser negativa')
        codes = [format_code(self.prefix, n) for n in range(self.next_value, self.next_value + count)]
        return dataclasses.replace(self, next_value=self.next_value + count), codes
