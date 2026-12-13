"""
Configuración central del proyecto.

Todo lo que se puede cambiar se lee de variables de entorno. En tu PC se
cargan desde el archivo .env (copiá .env.example a .env). En GitHub Actions
vienen de los Secrets y Variables del repositorio.
"""
import os
from pathlib import Path

from dotenv import load_dotenv

# Carpeta raíz del proyecto (la que contiene src/, assets/, output/...)
ROOT = Path(__file__).resolve().parent.parent

# Carga .env si existe (en GitHub Actions no existe y no pasa nada).
load_dotenv(ROOT / ".env")


def env(name: str, default: str = "") -> str:
    """Lee una variable de entorno; si está vacía devuelve el valor por defecto."""
    value = os.getenv(name, "").strip()
    return value or default


# --- Rutas ---
OUTPUT_DIR = ROOT / "output"
MUSIC_DIR = ROOT / "assets" / "music"
STATE_FILE = ROOT / "state.json"

# --- Noticias ---
NEWS_MAX_AGE_HOURS = float(env("NEWS_MAX_AGE_HOURS", "12"))
MAX_NEWS_PER_VIDEO = 3

# --- IA (guion) ---
GEMINI_API_KEY = env("GEMINI_API_KEY")
# Modelo Flash estable y gratuito según ai.google.dev (consultado 12/2026).
GEMINI_MODEL = env("GEMINI_MODEL", "gemini-3.8-flash")
GROQ_API_KEY = env("GROQ_API_KEY")
# llama-3.3-70b-versatile fue dado de baja para el plan gratuito (16/08/2026);
# Groq recomienda openai/gpt-oss-120b como reemplazo.
GROQ_MODEL = env("GROQ_MODEL", "openai/gpt-oss-120b")

# --- Imágenes IA (opcional) ---
CF_ACCOUNT_ID = env("CF_ACCOUNT_ID")
CF_API_TOKEN = env("CF_API_TOKEN")
# Segunda cuenta (opcional): se usa solo cuando la primera se queda sin cuota.
CF_ACCOUNT_ID_2 = env("CF_ACCOUNT_ID_2")
CF_API_TOKEN_2 = env("CF_API_TOKEN_2")
CF_IMAGE_MODEL = env("CF_IMAGE_MODEL", "@cf/black-forest-labs/flux-1-schnell")
# Si es "true" (por defecto), no se sube un video que no tenga NINGUNA imagen IA
# (por ejemplo, porque se agotó la cuota gratis de Cloudflare): el job falla y
# se reintenta a la hora siguiente. Poné "false" para subirlo igual con el fondo animado.
REQUIRE_IMAGES = env("REQUIRE_IMAGES", "true").lower() not in ("false", "0", "no")

# --- Voz ---
TTS_VOICE = env("TTS_VOICE", "es-AR-TomasNeural")
TTS_RATE = env("TTS_RATE", "+8%")  # un poco más rápido que lo normal, ritmo de Short

# --- Video ---
WIDTH, HEIGHT, FPS = 1080, 1920, 30
MAX_DURATION_S = 59.0  # tiene que quedar por debajo de 60 s
WORDS_PER_CAPTION = int(env("WORDS_PER_CAPTION", "3"))  # 1 = estrictamente palabra por palabra
MUSIC_VOLUME = float(env("MUSIC_VOLUME", "0.08"))
FONT_PATH = env("FONT_PATH")  # opcional: forzar una fuente .ttf

# --- YouTube ---
YT_CLIENT_ID = env("YT_CLIENT_ID")
YT_CLIENT_SECRET = env("YT_CLIENT_SECRET")
YT_REFRESH_TOKEN = env("YT_REFRESH_TOKEN")
YT_PRIVACY = env("YT_PRIVACY", "public")  # "public", "unlisted" o "private"
