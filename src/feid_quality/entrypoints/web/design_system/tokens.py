"""Design tokens: the only place where colors are named. Components refer to tones, never to raw colors.

The surfaces, borders and texts are CSS variables (WB-24): one value in the light theme and another in the dark
one, so an inline style written with a token (`border:1px solid {BORDER}`) follows the theme by itself. The Tailwind
classes the screens use for greys and soft backgrounds get their dark counterpart here too."""
from nicegui import ui

PRIMARY = '#2563eb'
BORDER = 'var(--ltw-border)'                 # lines, cell borders
BORDER_STRONG = 'var(--ltw-border-strong)'
SURFACE = 'var(--ltw-surface)'               # cards, inputs: white in the light theme
SURFACE_MUTED = 'var(--ltw-surface-muted)'   # table headers, soft rows
SURFACE_SOFT = 'var(--ltw-surface-soft)'     # bars, empty tracks
TEXT = 'var(--ltw-text)'
TEXT_MUTED = 'var(--ltw-text-muted)'

# Semantic tones, mapped to Quasar color names. Business code decides WHICH tone a state gets; the design
# system only knows how each tone looks.
TONES = {
    'primary': 'primary',
    'positive': 'positive',
    'negative': 'negative',
    'warning': 'warning',
    'neutral': 'grey',
    'accent': 'purple',
    'attention': 'orange',
}

THEMES = {'auto': 'Como el sistema', 'light': 'Claro', 'dark': 'Oscuro'}
THEME_ICONS = {'auto': 'brightness_auto', 'light': 'light_mode', 'dark': 'dark_mode'}

THEME_CSS = '''<style>
:root{--ltw-border:#e5e7eb;--ltw-border-strong:#d1d5db;--ltw-surface:#ffffff;--ltw-surface-muted:#f9fafb;
 --ltw-surface-soft:#f3f4f6;--ltw-text:#111827;--ltw-text-muted:#6b7280;--ltw-page:#f3f4f6;
 --ltw-warning-soft:#fffbeb;--ltw-danger-soft:#fef2f2;--ltw-info-soft:#eff6ff}
body.body--dark{--ltw-border:#374151;--ltw-border-strong:#4b5563;--ltw-surface:#1f2937;--ltw-surface-muted:#1a2230;
 --ltw-surface-soft:#273244;--ltw-text:#e5e7eb;--ltw-text-muted:#9ca3af;--ltw-page:#111827;
 --ltw-warning-soft:#3b2f12;--ltw-danger-soft:#3b1a1a;--ltw-info-soft:#1e3a5f;background:#111827}
/* the greys and soft backgrounds of Tailwind and Quasar the screens use, in the dark theme. In the FIRST layer: the
   !important utilities of Quasar live in the last one, and between layers the earliest !important wins */
@layer theme {
body.body--dark .bg-white{background-color:var(--ltw-surface)!important}
body.body--dark .bg-gray-50{background-color:#161e2b!important}
body.body--dark .bg-gray-100{background-color:#1f2937!important}
body.body--dark .bg-blue-50{background-color:#1e3a5f!important}
body.body--dark .bg-amber-50{background-color:#3b2f12!important}
body.body--dark .bg-green-50{background-color:#12352a!important}
body.body--dark .bg-red-50{background-color:#3b1a1a!important}
body.body--dark .hover\\:bg-gray-100:hover{background-color:#273244!important}
body.body--dark .text-gray-800,body.body--dark .text-gray-900{color:#f3f4f6!important}
body.body--dark .text-gray-700{color:#d1d5db!important}
body.body--dark .text-gray-600{color:#b6bdc8!important}
body.body--dark .text-gray-500{color:#9ca3af!important}
body.body--dark .text-gray-400{color:#7b8494!important}
body.body--dark .text-grey-8,body.body--dark .text-grey-7{color:#c9ced6!important}
body.body--dark .text-amber-600,body.body--dark .text-amber-700{color:#fbbf24!important}
body.body--dark .text-amber-800,body.body--dark .text-amber-900{color:#fcd34d!important}
body.body--dark .text-red-700,body.body--dark .text-red-800{color:#f87171!important}
body.body--dark .text-green-700,body.body--dark .text-green-800{color:#4ade80!important}
body.body--dark .text-blue-800{color:#93c5fd!important}
body.body--dark .border-b,body.body--dark .border{border-color:var(--ltw-border)!important}
}
/* compact density, everywhere: the fields are thin grey lines and a smaller text (as the tables) */
.q-field--outlined .q-field__control:before{border-color:var(--ltw-border)}
.q-field--outlined:hover .q-field__control:before{border-color:var(--ltw-border-strong)}
.q-field--outlined .q-field__native,.q-field--outlined .q-field__input{font-size:13px}
.q-field--outlined.q-field--dense .q-field__label{font-size:12px}
/* what the app shows of a document (Historias, Casos de prueba) and its cards */
body.body--dark .ltw-live-doc{color:#e5e7eb}
body.body--dark .ltw-live-doc h1,body.body--dark .ltw-live-doc h2,body.body--dark .ltw-live-doc h3{color:#d1d5db;border-color:var(--ltw-border)}
body.body--dark .ltw-live-doc th{background:var(--ltw-surface-muted);color:#d1d5db}
body.body--dark .ltw-live-doc th,body.body--dark .ltw-live-doc td{border-color:var(--ltw-border)}
body.body--dark .ltw-doc .q-card,body.body--dark .ltw-doc .q-table{border-color:var(--ltw-border)}
body.body--dark .cm-editor{background:#0f172a;color:#e5e7eb}
body.body--dark .cm-gutters{background:#111827;color:#6b7280;border-color:var(--ltw-border)}
</style>'''


def tone_color(tone: str) -> str:
    """Quasar color for a tone; an unknown tone renders as neutral."""
    return TONES.get(tone, TONES['neutral'])


def dark_value(theme: str):
    """What ui.dark_mode takes: True, False, or None to follow the system."""
    return {'dark': True, 'light': False}.get(theme)


def apply_theme(theme: str = 'auto'):
    """The colors of the app and its theme (light, dark or the system's); returns the dark mode element, to change
    it without reloading."""
    ui.colors(primary=PRIMARY)
    ui.add_head_html(THEME_CSS)
    return ui.dark_mode(dark_value(theme))
