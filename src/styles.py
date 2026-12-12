"""
Variedad: cada video elige un FORMATO (cómo se cuenta) y un TIPO DE GANCHO
(cómo arranca), y el diseño cambia según el formato.

Así los Shorts no salen todos iguales, que es justamente lo que YouTube mira
cuando revisa si un canal es "contenido repetitivo".

Para no repetir, se recuerdan los últimos estilos usados en state.json
(clave "recent_styles"). Si querés forzar uno para probar, usá las variables
de entorno SHORT_FORMAT y SHORT_HOOK con el "id" de la lista.
"""
import os
import random
import re

# ----------------------------------------------------------------------------
# Formatos: qué se le pide a la IA y cómo se ve el video
# ----------------------------------------------------------------------------
# Colores RGB
GOLD = (255, 196, 20)
CELESTE = (110, 205, 255)
WHITE = (255, 255, 255)
RED = (235, 50, 50)
NAVY_TXT = (10, 30, 80)

FORMATS = [
    {
        "id": "resumen",
        "label": "LO ÚLTIMO DE BOCA",
        "guide": "Resumen de 2 o 3 noticias, de la más importante a la menos importante, "
                 "con transiciones naturales entre una y otra.",
        "theme": {"pill_bg": GOLD, "pill_fg": NAVY_TXT, "accent": GOLD,
                  "highlight": GOLD, "words": 3, "caption_dy": 0},
    },
    {
        "id": "a_fondo",
        "label": "A FONDO",
        "guide": "Una sola noticia principal, explicada con más detalle usando todo lo que "
                 "dicen el título y el resumen (qué pasó, por qué importa para el hincha y "
                 "qué viene después, solo si la nota lo dice). Como mucho, mencioná al final "
                 "una segunda noticia en una frase.",
        "theme": {"pill_bg": WHITE, "pill_fg": NAVY_TXT, "accent": WHITE,
                  "highlight": CELESTE, "words": 2, "caption_dy": -40},
    },
    {
        "id": "tres_cosas",
        "label": "3 COSAS QUE TENÉS QUE SABER",
        "guide": "Exactamente 3 noticias, contadas como una cuenta en voz alta: "
                 "'primero', 'segundo' y 'tercero' (o 'la primera', 'la segunda', "
                 "'y la tercera'). Una o dos frases por noticia. Si hay menos de 3 noticias "
                 "distintas, contá 2 y decí 'dos cosas'.",
        "theme": {"pill_bg": CELESTE, "pill_fg": NAVY_TXT, "accent": CELESTE,
                  "highlight": GOLD, "words": 3, "caption_dy": 20},
    },
    {
        "id": "ultimo_momento",
        "label": "ÚLTIMO MOMENTO",
        "guide": "Tono de noticia urgente: arrancá por la novedad más reciente y fuerte, "
                 "contala primero y después sumá una o dos noticias más cortas.",
        "theme": {"pill_bg": RED, "pill_fg": WHITE, "accent": RED,
                  "highlight": GOLD, "words": 2, "caption_dy": 0},
    },
    {
        "id": "debate",
        "label": "¿VOS QUÉ OPINÁS?",
        "guide": "Contá 1 o 2 noticias y planteá una pregunta concreta para que el hincha "
                 "opine en los comentarios (por ejemplo, qué haría él en esa situación). "
                 "La pregunta va antes del cierre; no des tu opinión como si fuera un hecho.",
        "theme": {"pill_bg": GOLD, "pill_fg": NAVY_TXT, "accent": CELESTE,
                  "highlight": CELESTE, "words": 3, "caption_dy": -20},
    },
]

HOOKS = [
    {"id": "pregunta", "guide": "una pregunta directa al hincha que despierte curiosidad"},
    {"id": "dato", "guide": "el dato más fuerte de las noticias, dicho de entrada y sin vueltas"},
    {"id": "contraste", "guide": "un contraste o sorpresa (lo que se esperaba contra lo que pasó, "
                                 "o dos noticias opuestas), siempre con hechos de las notas"},
    {"id": "atencion", "guide": "un llamado de atención corto y enérgico al hincha, seguido de la "
                                "noticia"},
    {"id": "numero", "guide": "un número concreto de las noticias (una cifra, una cantidad de "
                              "títulos, de partidos o de días) como primera palabra fuerte"},
    {"id": "si_te_perdiste", "guide": "le hablás al que no estuvo atento: qué se perdió hoy en "
                                      "el mundo Boca"},
]

KEEP_RECENT = 8   # cuántos estilos recordamos
AVOID_FORMATS = 2  # no repetir el formato de los últimos 2 videos
AVOID_HOOKS = 3    # ni el tipo de gancho de los últimos 3


def _by_id(options: list[dict], wanted: str | None) -> dict | None:
    return next((o for o in options if o["id"] == wanted), None) if wanted else None


def pick_style(recent: list[dict] | None = None, rng: random.Random | None = None) -> dict:
    """
    Elige formato + gancho evitando los usados hace poco.
    Devuelve {"format": {...}, "hook": {...}, "avoid_openings": [...]}.
    """
    rng = rng or random.Random()
    recent = recent or []
    last_formats = [r.get("format") for r in recent[-AVOID_FORMATS:]]
    last_hooks = [r.get("hook") for r in recent[-AVOID_HOOKS:]]

    fmt = _by_id(FORMATS, os.getenv("SHORT_FORMAT")) or rng.choice(
        [f for f in FORMATS if f["id"] not in last_formats] or FORMATS)
    hook = _by_id(HOOKS, os.getenv("SHORT_HOOK")) or rng.choice(
        [h for h in HOOKS if h["id"] not in last_hooks] or HOOKS)
    openings = [r["opening"] for r in recent[-5:] if r.get("opening")]
    return {"format": fmt, "hook": hook, "avoid_openings": openings}


def style_prompt(style: dict) -> str:
    """Texto que se agrega al pedido para la IA."""
    lines = [
        f"FORMATO DE ESTE VIDEO: {style['format']['label']}. {style['format']['guide']}",
        f"TIPO DE GANCHO (primera frase): {style['hook']['guide']}.",
        "Variá también el cierre: invitá a suscribirse con palabras distintas a las de "
        "siempre (no uses la fórmula 'suscribite para no perderte nada').",
    ]
    if style["avoid_openings"]:
        lines.append("Estas fueron las primeras frases de los últimos videos. NO las repitas "
                     "ni arranques de forma parecida:")
        lines += [f"- {o}" for o in style["avoid_openings"]]
    return "\n".join(lines)


def opening_of(script: str) -> str:
    """Primera frase del guion (para no repetirla en los próximos videos)."""
    first = re.split(r"(?<=[.!?])\s", script.strip(), maxsplit=1)[0]
    return first[:140]


def remember(state: dict, style: dict, script: str, ts: str) -> None:
    """Agrega el estilo usado a state['recent_styles'] (y recorta la lista)."""
    recent = state.setdefault("recent_styles", [])
    recent.append({"format": style["format"]["id"], "hook": style["hook"]["id"],
                   "opening": opening_of(script), "ts": ts})
    del recent[:-KEEP_RECENT]
