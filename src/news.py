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
from concurrent.futures import ThreadPoolExecutor
from math import ceil
from urllib.parse import urlencode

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
    # Medios con RSS propio y links directos: de estos se puede leer el texto de la nota.
    ("Planeta Boca Juniors", "https://planetabj.com/rss/feed", True),
    ("Bolavip", "https://bolavip.com/ar/rss/feed", True),
    ("La Número 12", "https://www.lanumero12.com.ar/feed", True),
    ("Infobae", "https://www.infobae.com/arc/outboundfeeds/rss/category/deportes/", True),
]

ARTICLE_CHARS = 700    # cuánto texto de cada nota le pasamos a la IA (Groq gratis
                       # acepta pedidos de hasta ~8000 tokens por minuto)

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
    norm = _normalize(text).replace("boca de urna", "")  # elecciones, no el club
    return "boca" in norm.split() or "xeneize" in norm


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
        # Algunos medios mandan la nota completa en el feed: mejor para la IA.
        content = _clean_html((e.get("content") or [{}])[0].get("value", ""))
        if len(content) > len(summary):
            summary = content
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
        # En los medios generales, la nota tiene que ser de Boca: lo miramos en el
        # título y el comienzo del texto, no en una mención al pasar.
        if only_boca and not _mentions_boca(f"{title} {summary[:200]}"):
            continue
        t = e.get("published_parsed") or e.get("updated_parsed")
        if not t:
            continue  # sin fecha no podemos saber si es nueva
        published = datetime(*t[:6], tzinfo=timezone.utc)
        items.append(NewsItem(
            id=e.link.split("?")[0] if "news.google.com" not in e.link else e.link,
            title=title, summary=summary[:ARTICLE_CHARS], link=e.link,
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


# Memoria de lo que ya contamos: los últimos videos subidos (guion completo),
# para que la IA no repita un tema con la misma información.
KEEP_VIDEOS = 6          # unos 2 días de videos
HISTORY_HOURS = 72       # no le mostramos a la IA videos más viejos que esto


def mark_used(items: list[NewsItem], video_id: str | None = None,
              style: dict | None = None, script: str = "", title: str = "",
              manual: bool = False) -> None:
    """
    Guarda las notas usadas (y el estilo y el guion del video) y borra lo de
    más de 14 días. Con video_id=None las notas quedan marcadas como vistas
    (no se vuelven a ofrecer) pero no cuentan como video subido.
    manual=True marca los videos pedidos a mano (con tema o guion propio):
    la IA igual los tiene en cuenta para no repetir, pero no corren el horario
    del automático (scripts/toca_video.py los ignora).
    """
    state = load_state()
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(days=KEEP_STATE_DAYS)
    state["used"] = [u for u in state["used"]
                     if datetime.fromisoformat(u["ts"]) > cutoff]
    for it in items:
        entry = {"id": it.id, "title": it.title, "ts": now.isoformat(), "video": video_id}
        if manual:
            entry["manual"] = True
        state["used"].append(entry)
    if style:
        from . import styles
        styles.remember(state, style, script, now.isoformat())
        if manual:
            state["recent_styles"][-1]["manual"] = True
    if video_id and script:
        videos = state.setdefault("recent_videos", [])
        entry = {"ts": now.isoformat(), "video": video_id, "title": title,
                 "script": script, "topics": [it.title for it in items]}
        if manual:
            entry["manual"] = True
        videos.append(entry)
        del videos[:-KEEP_VIDEOS]
    config.STATE_FILE.write_text(
        json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")


def recent_history(state: dict | None = None) -> list[dict]:
    """
    Lo que contamos en los videos de las últimas HISTORY_HOURS horas, del más
    viejo al más nuevo: [{ts, title, script, topics}]. Para videos guardados
    antes de que existiera esta memoria, arma la lista con los títulos de las
    notas usadas (sin guion).
    """
    state = load_state() if state is None else state
    cutoff = datetime.now(timezone.utc) - timedelta(hours=HISTORY_HOURS)
    videos = [v for v in state.get("recent_videos") or []
              if datetime.fromisoformat(v["ts"]) > cutoff]
    known = {v.get("video") for v in videos}
    old: dict[str, dict] = {}
    for u in state.get("used") or []:
        vid = u.get("video")
        if not vid or vid in known or datetime.fromisoformat(u["ts"]) <= cutoff:
            continue
        entry = old.setdefault(vid, {"ts": u["ts"], "video": vid, "title": "",
                                     "script": "", "topics": []})
        if u["title"] not in entry["topics"]:
            entry["topics"].append(u["title"])
    return sorted(list(old.values()) + videos, key=lambda v: v["ts"])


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


# ----------------------------------------------------------------------------
# Búsqueda por tema (para los videos pedidos a mano con --tema)
# ----------------------------------------------------------------------------
TOPIC_MAX_AGE_HOURS = 72   # para un tema puntual buscamos más atrás que de costumbre
_STOPWORDS = {"boca", "juniors", "xeneize", "sobre", "para", "como", "entre", "desde",
              "hasta", "esta", "este", "todo", "toda", "cual", "donde", "cuando"}


def search_topic(topic: str, max_age_hours: float | None = None) -> list[NewsItem]:
    """
    Notas recientes sobre un tema puntual (por ejemplo "la renovación de Merentiel").
    Busca el tema en Google News y además filtra los feeds de siempre por las
    palabras del tema. No descarta notas ya usadas: si pedís un tema, es porque
    querés un video de eso. La IA después usa solo las que tratan el tema.
    """
    hours = max_age_hours or TOPIC_MAX_AGE_HOURS
    cutoff = datetime.now(timezone.utc) - timedelta(hours=hours)
    query = topic if _mentions_boca(topic) else f"Boca {topic}"
    url = "https://news.google.com/rss/search?" + urlencode(
        {"q": f"{query} when:{max(1, ceil(hours / 24))}d",
         "hl": "es-419", "gl": "AR", "ceid": "AR:es-419"})
    found: list[NewsItem] = []
    try:
        found = _fetch_feed("Google News", url, False)
        log.info("Búsqueda \"%s\" en Google News -> %d notas", query, len(found))
    except Exception as e:  # noqa: BLE001
        log.warning("La búsqueda en Google News falló: %s", e)

    keywords = [w for w in _normalize(topic).split() if len(w) >= 4 and w not in _STOPWORDS]
    if keywords:
        for it in fetch_all():
            text = _normalize(f"{it.title} {it.summary}")
            if any(k in text for k in keywords):
                found.append(it)

    result: list[NewsItem] = []
    for it in sorted(found, key=lambda x: x.published, reverse=True):
        if datetime.fromisoformat(it.published) < cutoff:
            continue
        dup = next((i for i, f in enumerate(result)
                    if f.id == it.id or _similar(it.title, f.title)), None)
        if dup is not None:
            if it.summary and not result[dup].summary:
                result[dup] = it
            continue
        result.append(it)
    log.info("Notas sobre \"%s\" de las últimas %.0f h: %d", topic, hours, len(result))
    return result


# ----------------------------------------------------------------------------
# Texto de las notas (para que el guion dé los datos concretos)
# ----------------------------------------------------------------------------
BROWSER_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/130 Safari/537.36")
def _article_text(url: str) -> str:
    """Primeros párrafos de una nota (solo links directos al medio)."""
    r = requests.get(url, headers={"User-Agent": BROWSER_UA}, timeout=15)
    r.raise_for_status()
    page = r.text
    m = re.search(r"<article\b.*?</article>", page, re.S | re.I)
    body = m.group(0) if m else page
    paragraphs = [_clean_html(p) for p in re.findall(r"<p\b[^>]*>(.*?)</p>", body, re.S | re.I)]
    text = " ".join(p for p in paragraphs if len(p) > 60)
    return text[:ARTICLE_CHARS]


def enrich(items: list[NewsItem]) -> None:
    """
    Agrega el texto de cada nota a su resumen, para que la IA tenga los datos
    concretos (nombres, torneos, cifras) y no solo el título. Solo se puede con
    los links directos al medio (Olé, ESPN); las de Google News quedan con el
    título. Si una nota no se puede leer, queda como estaba.
    """
    direct = [it for it in items if "news.google.com" not in it.link]
    if not direct:
        return

    def read(it: NewsItem) -> None:
        try:
            text = _article_text(it.link)
        except Exception as e:  # noqa: BLE001
            log.info("No pude leer la nota de %s (%s): sigo con el resumen", it.source, e)
            return
        if len(text) > len(it.summary):
            it.summary = text

    with ThreadPoolExecutor(max_workers=6) as pool:
        list(pool.map(read, direct))
    log.info("Texto completo leído de %d notas con link directo", len(direct))


# Medios que priorizamos cuando hay muchas notas (el resto va después).
PREFERRED_SOURCES = ["Olé", "ESPN", "TyC Sports", "Infobae", "Clarín", "La Nación",
                     "TNT Sports", "Página/12", "Doble Amarilla", "La Número 12",
                     "Bolavip", "Planeta Boca Juniors"]


def _source_rank(source: str) -> int:
    for n, s in enumerate(PREFERRED_SOURCES):
        if _normalize(s) in _normalize(source):
            return n
    return len(PREFERRED_SOURCES)


def to_dicts(items: list[NewsItem]) -> list[dict]:
    return [asdict(i) for i in items]
