"""AI assistant chrome. Each page declares its contract (`AssistantProfile`/`AssistantIntent`);
`MemoryAdapter` is the persistence port (concrete adapters live outside the design system); the UI
(`assistant_panel`/`assistant_header`/`assistant_memory_menu_items`) is mounted as the `render` of a `Panel`
inside `workspace_layout`."""
from ._types import AssistantIntent, AssistantProfile, InMemoryAdapter, MemoryAdapter
from .panel import assistant_header, assistant_memory_menu_items, assistant_panel

__all__ = ['AssistantIntent', 'AssistantProfile', 'MemoryAdapter', 'InMemoryAdapter',
           'assistant_panel', 'assistant_header', 'assistant_memory_menu_items']
