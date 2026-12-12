"""Cross-cutting artifact vocabulary (domain-model.md section 3.1)."""
from __future__ import annotations

import enum


class ArtifactType(str, enum.Enum):
    """A code enumeration, not a table (data-model.md section 3)."""
    PROJECT = 'PROJECT'
    REQUIREMENT = 'REQUIREMENT'
    ACCEPTANCE_CRITERION = 'ACCEPTANCE_CRITERION'
    TEST_SPECIFICATION = 'TEST_SPECIFICATION'
    TEST_STEP = 'TEST_STEP'
    TEST_IMPLEMENTATION = 'TEST_IMPLEMENTATION'
    TEST_WORKFLOW = 'TEST_WORKFLOW'
    TEST_SUITE = 'TEST_SUITE'
    TEST_RUN = 'TEST_RUN'                # not versioned: a run and its executions are a record
    TEST_EXECUTION = 'TEST_EXECUTION'
    SCHEDULE = 'SCHEDULE'                # not versioned: configuration with audit
    EXPLORATION_RECORD = 'EXPLORATION_RECORD'   # not versioned: free trial work of its owner
    EXPLORATION_COLLECTION = 'EXPLORATION_COLLECTION'   # not versioned: kept at hand, never counts
    DEFECT = 'DEFECT'
    CONNECTOR = 'CONNECTOR'             # not versioned: configuration with audit
    TEST_PLAN = 'TEST_PLAN'
    TEST_ITEM = 'TEST_ITEM'              # a module, a component… (CR-5/CR-6)
    ENVIRONMENT = 'ENVIRONMENT'          # not versioned yet: configuration with audit (CR-7)
    FEATURE = 'FEATURE'
    SEQUENCE = 'SEQUENCE'
    DATASET = 'DATASET'
    TAP = 'TAP'
    MOCK = 'MOCK'
    OBSERVED_INTERFACE = 'OBSERVED_INTERFACE'
    CONVERSATION_EXPLORATION = 'CONVERSATION_EXPLORATION'
    USER_ACCOUNT = 'USER_ACCOUNT'


class LifecycleStatus(str, enum.Enum):
    DRAFT = 'DRAFT'
    IN_REVIEW = 'IN_REVIEW'
    APPROVED = 'APPROVED'
    ACTIVE = 'ACTIVE'
    DEPRECATED = 'DEPRECATED'
    ARCHIVED = 'ARCHIVED'


LIFECYCLE_LABELS = {'DRAFT': 'Borrador', 'IN_REVIEW': 'En revisión', 'APPROVED': 'Aprobado', 'ACTIVE': 'Activo',
                    'DEPRECATED': 'Obsoleto', 'ARCHIVED': 'Archivado'}   # the same words on screens and in documents


class Priority(str, enum.Enum):
    CRITICAL = 'CRITICAL'
    HIGH = 'HIGH'
    MEDIUM = 'MEDIUM'
    LOW = 'LOW'
