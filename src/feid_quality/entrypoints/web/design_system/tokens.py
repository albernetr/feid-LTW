"""Design tokens: the only place where colors are named. Components refer to tones, never to raw colors."""
from nicegui import ui

PRIMARY = '#2563eb'
BORDER = '#e5e7eb'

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


def tone_color(tone: str) -> str:
    """Quasar color for a tone; an unknown tone renders as neutral."""
    return TONES.get(tone, TONES['neutral'])


def apply_theme() -> None:
    ui.colors(primary=PRIMARY)
