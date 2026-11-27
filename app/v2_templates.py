"""Moved to feid_quality.entrypoints.web.representation.designer.nodes (E5.4); the v1 keeps importing it here."""
from feid_quality.entrypoints.web.representation.designer.nodes import *  # noqa: F401,F403
from feid_quality.entrypoints.web.representation.designer.nodes import (  # noqa: F401
    document_body_from_nodes, fields_from_nodes, layout_from_nodes, nodes_from_document_body, nodes_from_layout,
    signature, template_from_document, template_from_schema, walk)

# The v1 hands the Designer's format the built-in requirement fields straight from the facade it may import (M3).
from feid_quality.entrypoints.web.representation.designer.nodes import set_builtin_fields as _set_builtin_fields  # noqa: E402
from feid_quality.modules.representation import api as _representation  # noqa: E402

_set_builtin_fields([f.to_dict() for f in _representation.BASE_FIELDS], [f.to_dict() for f in _representation.STORY_FIELDS])
