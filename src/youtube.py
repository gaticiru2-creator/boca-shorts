"""
Paso 5: SUBIDA a YouTube (YouTube Data API v3).

Usa OAuth2 con un "refresh token" (lo obtenés una sola vez con
auth_youtube.py y lo guardás en los Secrets de GitHub).
"""
from pathlib import Path

from . import config
from .utils import PipelineError, log, retry

SCOPES = ["https://www.googleapis.com/auth/youtube.upload"]
TOKEN_URI = "https://oauth2.googleapis.com/token"


def _service():
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build

    missing = [n for n in ("YT_CLIENT_ID", "YT_CLIENT_SECRET", "YT_REFRESH_TOKEN")
               if not getattr(config, n)]
    if missing:
        raise PipelineError(f"Faltan credenciales de YouTube: {', '.join(missing)}")
    creds = Credentials(
        token=None,
        refresh_token=config.YT_REFRESH_TOKEN,
        client_id=config.YT_CLIENT_ID,
        client_secret=config.YT_CLIENT_SECRET,
        token_uri=TOKEN_URI,
        scopes=SCOPES,
    )
    return build("youtube", "v3", credentials=creds, cache_discovery=False)


def build_metadata(script: dict) -> dict:
    """Arma título, descripción (con fuentes) y tags para YouTube."""
    title = f"{script['title']} #Shorts"[:100]
    sources = "\n".join(f"• {it.source}: {it.link}" for it in script["used_items"])
    # Con guion propio no hay notas: no ponemos la sección de fuentes.
    based_on = (f"Fuentes:\n{sources}\n\n"
                "Resumen informativo elaborado a partir de las notas citadas.\n\n"
                if sources else "")
    # Fotos reales (Wikimedia Commons): las licencias piden autor, licencia y link.
    photos = script.get("photos") or []
    photo_credits = "".join(
        f"• {ph.person}: foto de {ph.author}, {ph.license}, vía Wikimedia Commons "
        f"(recortada): {ph.page_url}\n" for ph in photos)
    if photos:
        photo_credits = f"Fotos:\n{photo_credits}\n"
        ai_note = ("Voz e ilustraciones generadas con inteligencia artificial; las fotos de "
                   "personas son de Wikimedia Commons, con licencia libre.\n\n")
    else:
        ai_note = ("Voz e imágenes generadas con inteligencia artificial (ilustrativas, "
                   "no son fotos reales de los hechos).\n\n")
    description = (
        f"{script['description']}\n\n"
        f"{based_on}"
        f"{photo_credits}"
        f"{ai_note}"
        "#Boca #BocaJuniors #Shorts"
    )[:4900]
    tags, total = [], 0
    for t in script["tags"] + ["Boca Juniors", "Boca", "noticias de Boca", "Shorts"]:
        if t.lower() not in (x.lower() for x in tags) and total + len(t) < 450:
            tags.append(t)
            total += len(t) + 1
    return {"title": title, "description": description, "tags": tags}


def upload(video: Path, meta: dict, privacy: str | None = None) -> str:
    """Sube el video y devuelve su ID."""
    from googleapiclient.errors import HttpError
    from googleapiclient.http import MediaFileUpload

    privacy = privacy or config.YT_PRIVACY
    if privacy not in ("public", "unlisted", "private"):
        raise PipelineError(f"YT_PRIVACY inválido: {privacy}")
    yt = _service()
    body = {
        "snippet": {
            "title": meta["title"],
            "description": meta["description"],
            "tags": meta["tags"],
            "categoryId": "17",            # Deportes
            "defaultLanguage": "es",
            "defaultAudioLanguage": "es",
        },
        "status": {
            "privacyStatus": privacy,
            "selfDeclaredMadeForKids": False,
            "containsSyntheticMedia": True,  # la voz es generada por IA
        },
    }
    media = MediaFileUpload(str(video), mimetype="video/mp4",
                            chunksize=8 * 1024 * 1024, resumable=True)
    request = yt.videos().insert(part="snippet,status", body=body, media_body=media)

    def send() -> dict:
        response = None
        while response is None:
            status, response = request.next_chunk()
            if status:
                log.info("  subido %d%%", int(status.progress() * 100))
        return response

    log.info("Subiendo a YouTube como '%s'...", privacy)
    try:
        response = retry(send, what="Subida a YouTube", attempts=4, base_delay=5)
    except HttpError as e:
        raise PipelineError(f"YouTube rechazó la subida: {e}") from e
    video_id = response["id"]
    log.info("Subido: https://youtube.com/shorts/%s", video_id)
    return video_id
