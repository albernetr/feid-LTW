"""An address field whose {{variables}} and :path parameters are coloured inside it (WB-22): the input stays a plain
input (its text transparent, its caret visible) over a mirror that repeats the text with colours. The browser paints it
on every key and follows its horizontal scroll; the server only says, by name, what each one is."""
from __future__ import annotations

import json

from nicegui import ui

CLASS = 'hl-input'
STATES = {'ok': '#16a34a', 'auto': '#6b7280', 'missing': '#dc2626', 'unknown': '#2563eb'}

SCRIPT = '''<script>
(() => {
  const colors = %s;
  window.__hlStates = window.__hlStates || {};
  const escape = t => t.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
  function paint(input) {
    const box = input.parentElement;
    if (!box) return;
    let mirror = box.querySelector(":scope > .hl-mirror");
    if (!mirror) {
      mirror = document.createElement("div");
      mirror.className = "hl-mirror";
      box.style.position = "relative";
      box.insertBefore(mirror, input);
    }
    const style = getComputedStyle(input);
    for (const p of ["fontFamily", "fontSize", "fontWeight", "letterSpacing", "paddingLeft", "paddingRight",
                     "paddingTop", "paddingBottom", "lineHeight"]) mirror.style[p] = style[p];
    const states = window.__hlStates[input.closest("[data-hl]")?.dataset.hl] || {};
    const pieces = input.value.split(/(\\{\\{[^{}]*\\}\\}|(?<=\\/):[A-Za-z_][\\w-]*)/);
    mirror.innerHTML = pieces.map(piece => {
      let name = null, state = null;
      if (piece.startsWith("{{") && piece.endsWith("}}")) { name = piece.slice(2, -2).trim(); state = states["v:" + name]; }
      else if (/^:[A-Za-z_]/.test(piece)) { name = piece.slice(1); state = states["p:" + name]; }
      if (name === null) return escape(piece);
      return `<span style="color:${colors[state || "unknown"]};font-weight:600">${escape(piece)}</span>`;
    }).join("") + "&nbsp;";
    mirror.scrollLeft = input.scrollLeft;
  }
  window.__hlPaint = () => document.querySelectorAll(".%s input").forEach(paint);
  document.addEventListener("input", e => { if (e.target.closest && e.target.closest(".%s")) paint(e.target); }, true);
  document.addEventListener("scroll", e => { if (e.target.closest && e.target.closest(".%s")) paint(e.target); }, true);
  document.addEventListener("keyup", e => { if (e.target.closest && e.target.closest(".%s")) paint(e.target); }, true);
  // a new field (a tab drawn again) is painted as soon as it appears; the mirror's own changes are not followed
  let pending = false;
  new MutationObserver(changes => {
    if (changes.every(c => c.target.closest && c.target.closest(".hl-mirror"))) return;
    if (!pending) { pending = true; requestAnimationFrame(() => { pending = false; window.__hlPaint(); }); }
  }).observe(document.body, {childList: true, subtree: true});
})();
</script>''' % (json.dumps(STATES), CLASS, CLASS, CLASS, CLASS)

CSS = f'''
.{CLASS} input {{ color: transparent !important; caret-color: var(--ltw-text); background: transparent; position: relative; }}
.{CLASS} input::selection {{ color: transparent; background: rgba(59,130,246,.25); }}
.hl-mirror {{ position: absolute; inset: 0; white-space: pre; overflow: hidden; pointer-events: none;
             color: var(--ltw-text); display: flex; align-items: center; }}
'''


def install() -> None:
    """Once per page that has highlighted inputs."""
    ui.add_body_html(SCRIPT)
    ui.add_css(CSS)


def highlight(element, key: str) -> None:
    """Marks an input to be painted; `key` names whose states it shows (set_states)."""
    element.classes(CLASS).props(f'data-hl={key}')


def set_states(key: str, variables: dict[str, str], parameters: dict[str, str]) -> None:
    """What each {{variable}} (ok · auto · missing) and :parameter (ok · missing) of that input is now."""
    states = {**{f'v:{k}': v for k, v in variables.items()}, **{f'p:{k}': v for k, v in parameters.items()}}
    ui.run_javascript(f'window.__hlStates = window.__hlStates || {{}}; window.__hlStates[{json.dumps(key)}] = '
                      f'{json.dumps(states)}; if (window.__hlPaint) {{ window.__hlPaint(); setTimeout(window.__hlPaint, 150); }}')
