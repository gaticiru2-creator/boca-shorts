"""
Imágenes generadas con IA para cada escena del Short.

Usa Cloudflare Workers AI (modelo FLUX.1 schnell), que tiene un plan gratuito
diario. Las imágenes son OPCIONALES: si falta la clave o el servicio falla,
esa escena usa el fondo animado y el video se genera igual.

Para cambiar de proveedor, creá otra clase con el método `generate`.
"""
import base64
from pathlib import Path

import requests

from . import config
from .utils import log, retry

# Estilo que se agrega a TODAS las imágenes. Además de dar coherencia visual,
# insiste en que no haya texto, logos ni escudos (FLUX no tiene "prompt negativo").
STYLE_SUFFIX = (
    ", cinematic sports photography, dramatic stadium lighting, deep blue and golden "
    "yellow color palette, shallow depth of field, high detail, square composition with "
    "the subject centered. No text, no letters, no numbers, no logos, no crests, no badges, "
    "no watermarks, no recognizable faces."
)


class QuotaExceeded(Exception):
    """Se agotó la cuota gratis del día: no tiene sentido pedir más imágenes."""


class ImageProvider:
    name = "base"

    def generate(self, prompt: str, out_path: Path) -> Path:  # pragma: no cover
        raise NotImplementedError


class CloudflareFluxProvider(ImageProvider):
    name = "cloudflare"
    URL = "https://api.cloudflare.com/client/v4/accounts/{account}/ai/run/{model}"

    def __init__(self, account_id: str, api_token: str, model: str):
        self.url = self.URL.format(account=account_id, model=model)
        self.headers = {"Authorization": f"Bearer {api_token}"}

    def generate(self, prompt: str, out_path: Path) -> Path:
        def call() -> bytes:
            r = requests.post(self.url, headers=self.headers, timeout=90,
                              json={"prompt": prompt[:2000], "steps": 6})
            if r.status_code == 429 and ("4006" in r.text or "allocation" in r.text):
                # Cuota diaria gratis agotada (se renueva a las 00:00 UTC).
                raise QuotaExceeded("se agotó la cuota gratis diaria de Cloudflare "
                                    "(se renueva a las 00:00 UTC)")
            if r.status_code in (400, 401, 403):
                # Error de clave/permisos/prompt: reintentar no sirve.
                raise PermissionError(f"Cloudflare {r.status_code}: {r.text[:300]}")
            r.raise_for_status()
            data = r.json()
            image_b64 = (data.get("result") or {}).get("image")
            if not image_b64:
                raise RuntimeError(f"Cloudflare no devolvió imagen: {str(data)[:300]}")
            return base64.b64decode(image_b64)

        out_path.write_bytes(retry(call, what="Imagen IA", attempts=3,
                                   retry_on=(requests.RequestException, RuntimeError)))
        return out_path


def get_provider() -> ImageProvider | None:
    if config.CF_ACCOUNT_ID and config.CF_API_TOKEN:
        return CloudflareFluxProvider(config.CF_ACCOUNT_ID, config.CF_API_TOKEN,
                                      config.CF_IMAGE_MODEL)
    log.warning("Faltan CF_ACCOUNT_ID / CF_API_TOKEN: el video va sin imágenes IA")
    return None


def generate_scene_images(scenes: list[dict], out_dir: Path, stem: str,
                          provider: ImageProvider | None = None) -> list[Path | None]:
    """Genera una imagen por escena. Devuelve la ruta o None si esa falló."""
    provider = provider if provider is not None else get_provider()
    if provider is None:
        return [None] * len(scenes)
    paths: list[Path | None] = []
    for n, scene in enumerate(scenes, start=1):
        out = out_dir / f"{stem}_img{n}.jpg"
        try:
            provider.generate(scene["image_prompt"] + STYLE_SUFFIX, out)
            log.info("Imagen %d/%d lista: %s", n, len(scenes), scene["image_prompt"][:70])
            paths.append(out)
        except QuotaExceeded as e:
            log.warning("No se pudo generar la imagen %d: %s. No pido las demás.", n, e)
            paths.extend([None] * (len(scenes) - len(paths)))
            break
        except Exception as e:  # noqa: BLE001
            log.warning("No se pudo generar la imagen %d (uso el fondo animado): %s", n, e)
            paths.append(None)
    return paths
