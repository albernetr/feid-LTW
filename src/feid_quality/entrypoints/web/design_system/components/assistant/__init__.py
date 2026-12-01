"""AI assistant chrome. Each page declares its contract (`AssistantProfile`/`AssistantIntent`); `AssistantMemory` is the
persistence port (`PageMemory` lasts as long as the page); the UI (`assistant_panel`/`assistant_header`/
`assistant_memory_button`) is mounted as the `render` of a `Panel` inside `workspace_layout`."""
from ._types import AssistantIntent, AssistantMemory, AssistantProfile, PageMemory
from .panel import assistant_header, assistant_memory_button, assistant_panel

__all__ = ['AssistantIntent', 'AssistantProfile', 'AssistantMemory', 'PageMemory', 'assistant_panel', 'assistant_header',
           'assistant_memory_button']
