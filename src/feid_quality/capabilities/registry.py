"""The registry: capability id -> descriptor. Every entry point (screens, HTTP API, MCP, CLI, agents) finds
capabilities here, and only here (P5)."""
from __future__ import annotations

from typing import Iterable, Iterator

from .descriptor import Capability
from .errors import CapabilityError, ErrorCode


class CapabilityRegistry:
    def __init__(self, capabilities: Iterable[Capability] = ()) -> None:
        self._items: dict[str, Capability] = {}
        for capability in capabilities:
            self.register(capability)

    def register(self, capability: Capability) -> None:
        if capability.id in self._items:
            raise ValueError(f'Capability already registered: {capability.id}')
        self._items[capability.id] = capability

    def get(self, capability_id: str) -> Capability:
        try:
            return self._items[capability_id]
        except KeyError:
            raise CapabilityError(ErrorCode.NOT_FOUND, f'No existe la capacidad {capability_id}.') from None

    def catalog(self) -> list[dict]:
        """Every capability with its JSON Schemas, for the HTTP API, MCP and agents."""
        return [self._items[key].describe() for key in sorted(self._items)]

    def __iter__(self) -> Iterator[Capability]:
        return iter(self._items.values())

    def __len__(self) -> int:
        return len(self._items)

    def __contains__(self, capability_id: object) -> bool:
        return capability_id in self._items
