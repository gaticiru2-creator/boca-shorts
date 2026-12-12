"""
Paso 1: NOTICIAS.

Lee varios feeds RSS, se queda con las notas de Boca de las últimas N horas,
descarta las que ya usamos en videos anteriores (state.json) y las repetidas
entre medios (misma noticia contada por Olé y por ESPN, por ejemplo).
"""
import html
import json
import re
import unicodedata
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from difflib import SequenceMatcher

import feedparser
import requests

from . import config
from .utils import log, retry

# Cada feed: nombre visible, URL y si hay que filtrar por la palabra "Boca"
# (los feeds generales traen noticias de todos los clubes).
# TyC Sports no publica RSS propio, así que lo leemos a través de Google News.
FEEDS = [
    ("Google News", "https://news.google.com/rss/search?q=%22Boca+Juniors%22+when:1d&hl=es-419&gl=AR&ceid=AR:es-419", False),
    ("Olé", "https://www.ole.com.ar/rss/boca-juniors/", False),
    ("TyC Sports", "https://news.google.com/rss/search?q=Boca+site:tycsports.com+when:1d&hl=es-419&gl=AR&ceid=AR:es-419", True),
    ("ESPN", "https://www.espn.com.ar/espn/rss/futbol/argentina/news", True),
]

USER_AGENT = "Mozilla/5.0 (compatible; BocaShortsBot/1.0)"
KEEP_STATE_DAYS = 14  # cuánto tiempo recordamos las notas usadas


@dataclass
class NewsItem:
    id: str           # identificador único (la URL)
    title: str
    summary: str
    link: str
    source: str       # medio (Olé, ESPN, ...)
    published: str    # fecha ISO en UTC


# ----------------------------------------------------------------------------
# Utilidades de texto
# ----------------------------------------------------------------------------
def _clean_html(text: str) -> str:
    text = re.sub(r"<[^>]+>", " ", text or "")
    return re.sub(r"\s+", " ", html.unescape(text)).strip()


def _normalize(text: str) -> str:
    """Minúsculas, sin acentos ni signos: sirve para comparar títulos."""
    text = unicodedata.normalize("NFKD", text.lower())
    text = "".join(c for c in text if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9 ]+", " ", text).strip()


def _similar(a: str, b: str) -> bool:
    return SequenceMatcher(None, _normalize(a), _normalize(b)).ratio() > 0.75


def _mentions_boca(text: str) -> bool:
    return "boca" in _normalize(text).split() or "xeneize" in _normalize(text)


# ----------------------------------------------------------------------------
# Lectura de feeds
# ----------------------------------------------------------------------------
def _fetch_feed(name: str, url: str, only_boca: bool) -> list[NewsItem]:
    def download() -> bytes:
        r = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=20)
        r.raise_for_status()
        return r.content

    parsed = feedparser.parse(retry(download, what=f"Feed {name}"))
    items = []
    for e in parsed.entries:
        title = _clean_html(e.get("title", ""))
        summary = _clean_html(e.get("summary", ""))
        source = name
        # Google News pone el medio al final del título: "Título - Olé"
        if "news.google.com" in url:
            src = e.get("source", {}).get("title") if e.get("source") else None
            if src:
                source = src
                title = re.sub(rf"\s+-\s+{re.escape(src)}$", "", title)
            # El "resumen" de Google News es solo el título repetido: lo descartamos.
            summary = ""
        if not title or not e.get("link"):
            continue
        if only_boca and not _mentions_boca(f"{title} {summary}"):
            continue
        t = e.get("published_parsed") or e.get("updated_parsed")
        if not t:
            continue  # sin fecha no podemos saber si es nueva
        published = datetime(*t[:6], tzinfo=timezone.utc)
        items.append(NewsItem(
            id=e.link.split("?")[0] if "news.google.com" not in e.link else e.link,
            title=title, summary=summary[:600], link=e.link,
            source=source, published=published.isoformat(),
        ))
    return items


def fetch_all() -> list[NewsItem]:
    """Lee todos los feeds. Si uno falla, sigue con los demás."""
    all_items: list[NewsItem] = []
    for name, url, only_boca in FEEDS:
        try:
            items = _fetch_feed(name, url, only_boca)
            log.info("Feed %-12s -> %d notas", name, len(items))
            all_items.extend(items)
        except Exception as e:  # noqa: BLE001
            log.warning("Feed %s no disponible, lo salteo: %s", name, e)
    return all_items


# ----------------------------------------------------------------------------
# Estado (notas ya usadas)
# ----------------------------------------------------------------------------
def load_state() -> dict:
    if config.STATE_FILE.exists():
        try:
            return json.loads(config.STATE_FILE.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            log.warning("state.json estaba corrupto; empiezo de cero")
    return {"used": []}


def mark_used(items: list[NewsItem], video_id: str | None = None,
              style: dict | None = None, script: str = "") -> None:
    """Guarda las notas usadas (y el estilo del video) y borra lo de más de 14 días."""
    state = load_state()
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(days=KEEP_STATE_DAYS)
    state["used"] = [u for u in state["used"]
                     if datetime.fromisoformat(u["ts"]) > cutoff]
    for it in items:
        state["used"].append({"id": it.id, "title": it.title,
                              "ts": now.isoformat(), "video": video_id})
    if style:
        from . import styles
        styles.remember(state, style, script, now.isoformat())
    config.STATE_FILE.write_text(
        json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")


# ----------------------------------------------------------------------------
# Función principal del módulo
# ----------------------------------------------------------------------------
def get_fresh_news(max_age_hours: float | None = None,
                   ignore_state: bool = False) -> list[NewsItem]:
    """Devuelve las notas nuevas, sin repetidas, de la más reciente a la más vieja."""
    max_age = max_age_hours or config.NEWS_MAX_AGE_HOURS
    cutoff = datetime.now(timezone.utc) - timedelta(hours=max_age)
    used = [] if ignore_state else load_state()["used"]
    used_ids = {u["id"] for u in used}
    used_titles = [u["title"] for u in used]

    fresh: list[NewsItem] = []
    for it in sorted(fetch_all(), key=lambda x: x.published, reverse=True):
        if datetime.fromisoformat(it.published) < cutoff:
            continue
        if it.id in used_ids or any(_similar(it.title, t) for t in used_titles):
            continue
        dup = next((i for i, f in enumerate(fresh) if _similar(it.title, f.title)), None)
        if dup is not None:
            # Misma noticia en otro medio: nos quedamos con la que trae resumen
            # (le da más contexto a la IA).
            if it.summary and not fresh[dup].summary:
                fresh[dup] = it
            continue
        fresh.append(it)

    # Primero los medios grandes (y las notas con resumen), después el resto;
    # dentro de cada grupo, las más recientes primero.
    fresh.sort(key=lambda it: (not it.summary, _source_rank(it.source)))
    log.info("Notas nuevas de las últimas %.0f h: %d", max_age, len(fresh))
    return fresh


# Medios que priorizamos cuando hay muchas notas (el resto va después).
PREFERRED_SOURCES = ["Olé", "ESPN", "TyC Sports", "Infobae", "Clarín", "La Nación",
                     "TNT Sports", "Página/12", "Doble Amarilla", "La Número 12"]


def _source_rank(source: str) -> int:
    for n, s in enumerate(PREFERRED_SOURCES):
        if _normalize(s) in _normalize(source):
            return n
    return len(PREFERRED_SOURCES)


def to_dicts(items: list[NewsItem]) -> list[dict]:
    return [asdict(i) for i in items]
