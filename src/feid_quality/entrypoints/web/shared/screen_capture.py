"""Capturing what a screen shows as evidence (CR-3): a picture of a panel (html2canvas) or a «slideshow» video of
it (one picture per second on a hidden canvas, recorded with MediaRecorder). The browser takes it; keeping it is
`execution.captures.record` — its file in the evidence folder and an execution of its own in the history.

`client`, when given, is the page captured before anything in the same handler refreshed a slot: resolving the
«current» client from a refreshed slot can wait forever without any error (seen from «Hablale al Asistente»)."""
from __future__ import annotations

import json

from nicegui import ui

from feid_quality.entrypoints.web import session


def _run_js(client, code: str, timeout: float):
    return client.run_javascript(code, timeout=timeout) if client is not None else ui.run_javascript(code, timeout=timeout)


NO_LIBRARY = 'no-library'
_NEEDS_LIBRARY = 'if (typeof html2canvas === "undefined") return %s; ' % json.dumps(NO_LIBRARY)


def _library_missing(answer) -> None:
    """html2canvas is loaded from the internet (frame.HTML2CANVAS_SCRIPT): without it nothing can be captured."""
    if answer == NO_LIBRARY:
        raise ValueError('La captura usa html2canvas, que se carga de internet (cdn.jsdelivr.net) y no se pudo '
                         'cargar: revisa la conexión o el proxy y recarga la página')


def _keep(kind: str, name: str, content_base64: str, project_id: str | None) -> dict:
    """{id, <kind>: file, execution, saved}: the capture as the history keeps it."""
    out = session.invoke('execution.captures.record', {'kind': kind, 'name': name or '', 'content_base64': content_base64},
                         project_id=project_id)
    return {'id': out['execution']['id'], kind: out['file'], 'execution': out['execution'], 'saved': True}


async def screenshot(selector: str, name: str, project_id: str | None, client=None) -> dict:
    """The panel matching `selector` (CSS), as a picture."""
    data_url = await _run_js(client,
        _NEEDS_LIBRARY + 'const el = document.querySelector(%s); if (!el) return null; '
        'const canvas = await html2canvas(el); return canvas.toDataURL("image/png");' % json.dumps(selector), 15.0)
    _library_missing(data_url)
    if not data_url:
        raise ValueError('No se encontró el panel a capturar')
    return _keep('screenshot', name, data_url.split(',', 1)[1], project_id)


async def start_recording(selector: str, client=None) -> None:
    """Starts the slideshow; its state stays in `window.__ltwVideo` until `stop_recording` (same page)."""
    ok = await _run_js(client,
        _NEEDS_LIBRARY + 'const el = document.querySelector(%s); if (!el) return false; '
        'if (window.__ltwVideo) return false; '
        'const w = el.offsetWidth || 800, h = el.offsetHeight || 600; '
        'const canvas = document.createElement("canvas"); canvas.width = w; canvas.height = h; '
        'const ctx = canvas.getContext("2d"); '
        'const stream = canvas.captureStream(2); '
        'const recorder = new MediaRecorder(stream, {mimeType: "video/webm"}); '
        'const chunks = []; '
        'recorder.ondataavailable = (e) => { if (e.data.size) chunks.push(e.data); }; '
        'recorder.start(); '
        'const tick = async () => { try { '
        '  const shot = await html2canvas(el); ctx.clearRect(0, 0, w, h); ctx.drawImage(shot, 0, 0, w, h); '
        '} catch (e) {} }; '
        'tick(); '
        'const interval = setInterval(tick, 1000); '
        'window.__ltwVideo = {recorder, chunks, interval}; '
        'return true;' % json.dumps(selector), 15.0)
    _library_missing(ok)
    if not ok:
        raise ValueError('No se encontró el panel a grabar, o ya había una grabación en curso')


async def stop_recording(name: str, project_id: str | None, client=None) -> dict:
    """Ends the slideshow in course and keeps it as a video."""
    b64 = await _run_js(client,
        'const state = window.__ltwVideo; if (!state) return null; '
        'clearInterval(state.interval); '
        'const blob = await new Promise((resolve) => { state.recorder.onstop = () => '
        '  resolve(new Blob(state.chunks, {type: "video/webm"})); state.recorder.stop(); }); '
        'delete window.__ltwVideo; '
        'const buf = await blob.arrayBuffer(); const bytes = new Uint8Array(buf); '
        'let binary = ""; for (let i = 0; i < bytes.length; i++) binary += String.fromCharCode(bytes[i]); '
        'return btoa(binary);', 20.0)
    if not b64:
        raise ValueError('No había ninguna grabación en curso')
    return _keep('video', name, b64, project_id)
