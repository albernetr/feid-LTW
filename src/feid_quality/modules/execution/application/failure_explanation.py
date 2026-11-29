"""What the AI model is asked about a failed run (CR-3): its ltw.failure/1 brief, to explain what happened, the most
likely cause, where to fix it and the next step. Its answer is advice in Markdown, shown as it came."""
from __future__ import annotations

from feid_quality.shared_kernel.model_text import clip

SYSTEM = (
    'Eres un ingeniero senior de QA y backend. Recibes el informe de una prueba de API que falló, generado por Local Test Workspace. '
    'Responde en español, breve y concreto, con estas secciones en Markdown: **Qué pasó**, **Causa más probable**, **Dónde corregir** y **Siguiente paso**. '
    'Reglas: la corrección va en el servicio, nunca debilitando ni borrando aserciones (salvo que el contrato haya cambiado a propósito, y entonces dilo). '
    'El diagnóstico del informe es heurístico: contrástalo con la evidencia. No inventes archivos ni funciones que no aparezcan en el informe; si falta información, di cuál.')


def messages(failure: dict) -> tuple[str, str]:
    """(system, user) as they will be sent, before keeping secrets out of the user part."""
    return SYSTEM, clip(failure['brief_markdown'])
