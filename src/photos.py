"""
Fotos reales de jugadores desde Wikimedia Commons (las fotos de Wikipedia).

Cuando una escena habla de una persona puntual (la IA lo indica con "person"),
buscamos su artículo en Wikipedia en español, tomamos la foto principal y la
usamos SOLO si está en Wikimedia Commons con licencia libre (dominio público,
CC0, CC BY o CC BY-SA). Los créditos (autor, licencia y link) van en la
descripción del video y en pantalla.

Si no hay foto libre, esa escena usa la imagen IA de siempre. Nunca usamos
fotos de agencias, diarios ni capturas de TV.
"""
import re
from dataclasses import dataclass
from html import unescape
from pathlib import Path

import requests

from .utils import log, retry

WIKI_API = "https://es.wikipedia.org/w/api.php"
COMMONS_API = "https://commons.wikimedia.org/w/api.php"
# Wikimedia pide un User-Agent que identifique al programa.
HEADERS = {"User-Agent": "BocaShortsBot/1.0 (generador de YouTube Shorts; python-requests)"}
MAX_PHOTO_SCENES = 2          # como mucho 2 escenas con foto real por video
# Palabras que confirman que el artículo es de alguien del fútbol.
FOOTBALL_WORDS = ("futbol", "fútbol", "entrenador", "arquero", "portero", "director técnico",
                  "dirigente", "presidente del club")


@dataclass
class Photo:
    path: Path
    person: str
    author: str
    license: str
    page_url: str     # página del archivo en Commons (para el crédito)

    def credit_line(self) -> str:
        """Crédito para la pantalla, corto."""
        return f"Foto: {self.author} · {self.license} · Wikimedia Commons"


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", " ", text or ""))).strip()


def is_free_license(name: str) -> bool:
    """True para dominio público, CC0, CC BY y CC BY-SA (sin NC ni ND)."""
    n = name.lower().replace("-", " ")
    if " nc" in n or " nd" in n or "fair use" in n:
        return False
    return n.startswith(("cc by", "cc0", "public domain", "pd", "dominio público"))


def _get(url: str, params: dict) -> dict:
    def call() -> dict:
        r = requests.get(url, params={**params, "format": "json", "formatversion": 2},
                         headers=HEADERS, timeout=20)
        r.raise_for_status()
        return r.json()
    return retry(call, what="Wikimedia", attempts=2)


def find_photo(person: str, out_path: Path) -> Photo | None:
    """Busca y descarga una foto libre de `person`. None si no hay una que sirva."""
    data = _get(WIKI_API, {"action": "query", "generator": "search", "gsrsearch": person,
                           "gsrlimit": 3, "prop": "pageimages|description",
                           "piprop": "name"})
    pages = sorted((data.get("query") or {}).get("pages") or [],
                   key=lambda p: p.get("index", 99))
    last_name = person.split()[-1].lower()
    for page in pages:
        title, desc = page.get("title", ""), page.get("description", "").lower()
        if last_name not in title.lower():
            continue  # el artículo no es de esa persona
        if desc and not any(w in desc for w in FOOTBALL_WORDS):
            continue  # otra persona con el mismo nombre (un actor, un político...)
        image = page.get("pageimage")
        if not image:
            continue
        info = _get(COMMONS_API, {"action": "query", "titles": f"File:{image}",
                                  "prop": "imageinfo", "iiprop": "url|extmetadata",
                                  "iiurlwidth": 1200})
        file_page = ((info.get("query") or {}).get("pages") or [{}])[0]
        if file_page.get("missing") or not file_page.get("imageinfo"):
            continue  # no está en Commons: puede no ser libre, no la usamos
        ii = file_page["imageinfo"][0]
        meta = ii.get("extmetadata") or {}
        lic = _clean((meta.get("LicenseShortName") or {}).get("value", ""))
        if not is_free_license(lic):
            log.info("Foto de %s descartada: licencia '%s' no es libre", person, lic)
            continue
        author = _clean((meta.get("Artist") or {}).get("value", ""))
        author = re.sub(r"\s+\d{1,2}:\d{2}.*$", "", author)[:80].strip()
        if not author or re.search(r"unknown|desconocid", author, re.I):
            # Sin autor conocido suele ser una foto subida sin permiso: no la usamos.
            log.info("Foto de %s descartada: autor desconocido", person)
            continue
        url = ii.get("thumburl") or ii.get("url")

        def download() -> bytes:
            r = requests.get(url, headers=HEADERS, timeout=30)
            r.raise_for_status()
            return r.content
        out_path.write_bytes(retry(download, what="Foto Commons", attempts=2))
        from PIL import Image
        with Image.open(out_path) as im:
            if min(im.size) < 350:
                log.info("Foto de %s descartada: muy chica %s", person, im.size)
                continue
        log.info("Foto real de %s: %s (%s, %s)", person, image, author, lic)
        return Photo(out_path, person, author, lic, ii.get("descriptionurl", ""))
    return None


def fetch_scene_photos(scenes: list[dict], out_dir: Path, stem: str) -> dict[int, Photo]:
    """
    Para las escenas que nombran a una persona, intenta conseguir su foto libre.
    Devuelve {número de escena: Photo}. Lo que falle se ignora (va imagen IA).
    """
    found: dict[int, Photo] = {}
    cache: dict[str, Photo | None] = {}
    for n, scene in enumerate(scenes):
        person = scene.get("person")
        if not person or len(found) >= MAX_PHOTO_SCENES:
            continue
        if person not in cache:
            try:
                cache[person] = find_photo(person, out_dir / f"{stem}_foto{n + 1}.jpg")
            except Exception as e:  # noqa: BLE001
                log.warning("No pude buscar foto de %s (uso imagen IA): %s", person, e)
                cache[person] = None
            if cache[person] is None:
                log.info("Sin foto libre de %s: esa escena va con imagen IA", person)
        if cache[person]:
            found[n] = cache[person]
    return found
