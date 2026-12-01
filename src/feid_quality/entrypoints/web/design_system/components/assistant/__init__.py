"""AI assistant chrome. Each page declares its contract (`AssistantProfile`/`AssistantIntent`); `AssistantMemory` is the
persistence port (`PageMemory` lasts as long as the page); `AssistantChat` is the chat, drawn wherever the page puts it."""
from ._types import AssistantIntent, AssistantMemory, AssistantProfile, PageMemory
from .panel import AssistantChat, assistant_memory_button

__all__ = ['AssistantIntent', 'AssistantProfile', 'AssistantMemory', 'PageMemory', 'AssistantChat', 'assistant_memory_button']
