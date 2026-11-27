"""Per-person UI preferences kept in the browser session (moved from the v1, E5.4)."""
from __future__ import annotations

from nicegui import app

def remembered(key, default=False):
    """Preferencia (bool, str, lo que sea JSON-serializable) recordada por usuario (app.storage.user — a
    diferencia de app.storage.browser, que NiceGUI solo deja escribir durante la petición inicial de la página;
    después de esa respuesta queda de solo lectura, así que un botón clickeado ya con la página cargada nunca
    lograría persistir nada con `.browser`). Mismo try/except defensivo que ya usa frame() para la expansión de
    cada grupo de nav. Devuelve (valor, set_valor)."""
    try:
        layout = app.storage.user
    except Exception:
        layout = {}

    def set_value(value):
        try:
            layout[key] = value
        except Exception:
            pass

    return layout.get(key, default) if hasattr(layout, 'get') else default, set_value
