"""What the AI model is asked about a conversation with a chatbot (CR-3): whether it satisfies what it was meant to
prove (a verdict, at the end or along the way), the next turn the person would write (playing the user, never the
bot) and a reply to the person who is testing (who may be asking to go on). Its answers must be the JSON each one
says or they are refused: never an invented verdict, turn or action."""
from __future__ import annotations

from feid_quality.shared_kernel.model_text import clip, json_object

from .verdict import UnusableAnswer, read_answer

VERDICT_SYSTEM_FINAL = (
    'Eres un QA senior. Te paso una conversación con un chatbot y, si existe, el criterio contra el que debe '
    'evaluarse (una historia de usuario, criterios de aceptación, o la descripción del caso de prueba). '
    'Responde SOLO con un objeto JSON válido, sin texto antes ni después: {"pass": true|false, "reasoning": "..."}. '
    'reasoning: 2-4 frases concretas, en español, citando turnos puntuales cuando corresponda. '
    'Si no hay criterio explícito, inferilo del nombre/notas del caso y de la propia conversación, y decilo en el razonamiento.')

VERDICT_SYSTEM_ONGOING = (
    'Eres un QA senior. Te paso una conversación con un chatbot, TODAVÍA EN CURSO (no necesariamente terminada), '
    'y si existe, el criterio contra el que debe evaluarse (una historia de usuario, criterios de aceptación, o '
    'la descripción del caso de prueba). Responde SOLO con un objeto JSON válido, sin texto antes ni después: '
    '{"pass": true|false, "reasoning": "..."}. pass: true si, hasta donde llegó, va bien encaminada hacia el '
    'criterio (no hace falta que ya lo haya cumplido del todo); false si ya se desvió o algo contradice el '
    'criterio. reasoning: 2-4 frases concretas sobre cómo va hasta ahora, no un cierre definitivo. Si no hay '
    'criterio explícito, inferilo del nombre/notas del caso y de la propia conversación.')


TURN_SYSTEM = (
    'Actuás como la persona USUARIA (no el bot) en una conversación de prueba con un chatbot, siguiendo el '
    'objetivo que te paso. Si el bot ofreció opciones de respuesta rápida para elegir, se te informan aparte: '
    'elegí la que más se ajuste al objetivo y devolvé su texto EXACTO en "option" (nunca inventes una opción que '
    'el bot no ofreció); si ninguna encaja o no hay opciones, "option" va en null y escribís el mensaje libre en '
    '"text". Si la instrucción menciona una preferencia para cierto punto de la conversación, respetala al pie '
    'de la letra cuando llegues ahí. Responde SOLO con un objeto JSON válido, sin texto antes ni después: '
    '{"text": "...", "option": "..."|null, "done": true|false, "collected": {}}. "collected": de los datos que '
    'se piden conseguir (si los hay), los que ya se puedan confirmar con lo visto hasta ahora — puede ir vacío. '
    'done=true cuando el objetivo (o los datos pedidos) ya se cumplieron, o cuando ya no tiene sentido seguir '
    '(el bot quedó en un error o en un bucle, por ejemplo); ahí "text"/"option" pueden ir vacíos.')


ASSISTANT_CHAT_SYSTEM = (
    'Sos el Asistente de IA de Local Test Workspace, dentro del Chat: hablás con la persona que está probando un '
    'chatbot/API conversacional — no sos el bot que se está probando, sos quien la ayuda a probarlo. Tenés la '
    'conversación de prueba tal como va hasta ahora y el historial de esta charla con vos. Respondé en español, '
    'corto y concreto. Responde SOLO con un objeto JSON válido, sin texto antes ni después: '
    '{"reply": "...", "action": "chat"|"note"|"continue", "autopilot": true|false, "instruction": "..."}. '
    '"reply": lo que le decís a la persona — confirmá qué vas a hacer, o respondé derecho si solo preguntó algo. '
    '"action": "chat" si solo te está preguntando o charlando (nada para ejecutar); "note" si te da una '
    'instrucción, dato o restricción para tener en cuenta más adelante (antes de que arranque una corrida, o para '
    'una ya en curso) pero no te pide avanzar la conversación con el bot ahora mismo; "continue" si te pide '
    'explícitamente que sigas, avances, mandes el próximo turno, o lleves vos la conversación actual con el bot. '
    '"autopilot": solo junto con action="continue" — true si pidió que la lleves toda o varios turnos sin que '
    'revises cada uno («de corrido», «llevala vos sola/sin pausas», «seguí hasta terminar»); false si pidió un '
    'solo turno puntual o no lo aclaró (ante la duda, false: un turno a la vez, revisable, es más seguro). '
    '"instruction": el objetivo/instrucciones/restricciones a seguir, en tus palabras, juntando TODO lo relevante '
    'de este mensaje y de mensajes previos de este mismo mini-chat que sigan aplicando; vacío si action="chat".')


WHO = {'user': 'Vos', 'bot': 'Bot', 'error': 'Error'}
ASSISTANT_WHO = {'user': 'Vos', 'assistant': 'Asistente'}


def transcript(messages: list[dict]) -> str:
    """«Vos: …» / «Bot: …» per turn, in order."""
    return '\n'.join(f'{WHO.get(turn.get("who"), turn.get("who"))}: {turn.get("text", "")}' for turn in messages)


def verdict_messages(messages: list[dict], criterion: str = '', mode: str = 'final') -> tuple[str, str]:
    """`mode`: final (does it pass, end to end?) or ongoing (is it on track so far?)."""
    if not messages:
        raise UnusableAnswer('No hay turnos todavía para evaluar.')
    parts = []
    if (criterion or '').strip():
        parts.append(f'Criterio contra el que evaluar:\n{criterion.strip()}')
    parts.append(f'Conversación:\n{transcript(messages)}')
    return (VERDICT_SYSTEM_FINAL if mode == 'final' else VERDICT_SYSTEM_ONGOING), clip('\n\n'.join(parts))


read_verdict = read_answer


def _offered(messages: list[dict]) -> list[str]:
    return (messages[-1].get('options') or []) if messages and messages[-1].get('who') == 'bot' else []


def turn_messages(messages: list[dict], instruction: str, data_goals: list[str] | None = None) -> tuple[str, str]:
    parts = []
    if (instruction or '').strip():
        parts.append(f'Objetivo de la conversación:\n{instruction.strip()}')
    if data_goals:
        parts.append('Datos a conseguir durante la conversación:\n' + '\n'.join(f'- {g}' for g in data_goals))
    parts.append(f'Conversación hasta ahora:\n{transcript(messages)}' if messages else
                 'Conversación hasta ahora: todavía no empezó — este es el primer mensaje.')
    offered = _offered(messages)
    if offered:
        parts.append('El bot acaba de ofrecer estas opciones de respuesta rápida: ' + ' | '.join(offered))
    return TURN_SYSTEM, clip('\n\n'.join(parts))


def read_turn(raw: str) -> dict:
    """{text, option, done, collected}."""
    try:
        data = json_object(raw)
    except ValueError as exc:
        raise UnusableAnswer(f'La respuesta del modelo no es el JSON esperado: {exc}') from exc
    if not isinstance(data, dict) or 'done' not in data:
        raise UnusableAnswer('La respuesta del modelo no tiene el formato esperado (text/option/done).')
    collected = data.get('collected')
    return {'text': str(data.get('text') or ''), 'option': (str(data['option']) if data.get('option') else None),
            'done': bool(data['done']), 'collected': collected if isinstance(collected, dict) else {}}


def assistant_messages(conversation: list[dict], assistant: list[dict], text: str, ai_run_active: bool) -> tuple[str, str]:
    """`conversation`: the turns with the bot; `assistant`: this talk with the assistant so far (without `text`)."""
    parts = [f'Mensaje nuevo de la persona: {text.strip()}',
             '¿Hay una Conversación conducida por IA corriendo ahora mismo? ' + ('Sí.' if ai_run_active else 'No.')]
    if assistant:
        talk = '\n'.join(f'{ASSISTANT_WHO.get(t.get("who"), t.get("who"))}: {t.get("text", "")}' for t in assistant)
        parts.append(f'Charla con vos hasta ahora (este mini-chat, sin contar el mensaje nuevo):\n{talk}')
    parts.append(f'Conversación de prueba con el bot hasta ahora:\n{transcript(conversation)}' if conversation else
                 'Conversación de prueba con el bot: todavía no empezó.')
    return ASSISTANT_CHAT_SYSTEM, clip('\n\n'.join(parts))


def read_assistant(raw: str) -> dict:
    """{reply, action: chat|note|continue, autopilot, instruction}."""
    try:
        data = json_object(raw)
    except ValueError as exc:
        raise UnusableAnswer(f'La respuesta del modelo no es el JSON esperado: {exc}') from exc
    if not isinstance(data, dict) or 'reply' not in data:
        raise UnusableAnswer('La respuesta del modelo no tiene el formato esperado (reply/action).')
    action = data.get('action') if data.get('action') in ('chat', 'note', 'continue') else 'chat'
    return {'reply': str(data['reply']), 'action': action, 'autopilot': bool(data.get('autopilot')),
            'instruction': str(data.get('instruction') or '')}
