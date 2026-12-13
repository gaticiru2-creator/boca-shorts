"""
Pipeline completo: noticias -> guion -> voz -> video -> validación -> YouTube.

Uso:
    python -m src.main             # todo, incluida la subida
    python -m src.main --dry-run   # todo menos la subida (deja el MP4 en ./output)

Opciones útiles para probar:
    --hours 24          buscar noticias de las últimas 24 h en vez de 12
    --ignore-state      no descartar las notas ya usadas
"""
import argparse
import json
import sys
from datetime import datetime, timezone

from . import config, images, news, script_gen, styles, tts, video, youtube
from .utils import PipelineError, log, setup_logging


def run(dry_run: bool, hours: float | None, ignore_state: bool) -> int:
    config.OUTPUT_DIR.mkdir(exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M")

    # 1. Noticias
    log.info("== 1/5 Noticias ==")
    items = news.get_fresh_news(hours, ignore_state=ignore_state)
    if not items:
        log.info("No hay noticias nuevas. Nada para subir. ¡Hasta la próxima!")
        return 0

    # 2. Guion
    log.info("== 2/5 Guion ==")
    style = styles.pick_style(news.load_state().get("recent_styles"))
    log.info("Formato: %s | gancho: %s", style["format"]["id"], style["hook"]["id"])
    history = [] if ignore_state else news.recent_history()
    log.info("Videos recientes que la IA tiene en cuenta para no repetir: %d", len(history))
    try:
        script = script_gen.generate_script(items, style=style, history=history)
    except script_gen.NothingNew as e:
        log.info("Las notas nuevas son temas ya contados, sin novedades (%s). "
                 "Nada para subir.", e)
        if not dry_run:
            news.mark_used(items)  # no volver a ofrecerlas (no cuenta como subida)
        return 0
    meta = youtube.build_metadata(script)
    (config.OUTPUT_DIR / f"short_{stamp}.json").write_text(json.dumps(
        {**{k: v for k, v in script.items() if k != "used_items"},
         "style": {"format": style["format"]["id"], "hook": style["hook"]["id"]},
         "sources_used": news.to_dicts(script["used_items"]), "youtube": meta},
        ensure_ascii=False, indent=2), encoding="utf-8")
    log.info("Guion:\n%s", script["script"])

    # 3. Voz
    log.info("== 3/5 Voz ==")
    mp3 = config.OUTPUT_DIR / f"short_{stamp}.mp3"
    words, dur = tts.make_voiceover(script["script"], mp3)

    # 4. Imágenes IA (opcionales) + video + validación
    log.info("== 4/5 Imágenes y video ==")
    image_paths = images.generate_scene_images(script["scenes"], config.OUTPUT_DIR,
                                               f"short_{stamp}")
    if script["scenes"] and not any(image_paths):
        msg = ("No se pudo generar ninguna imagen IA (mirá los avisos de arriba: "
               "puede ser la cuota diaria de Cloudflare o las claves CF_*).")
        if config.REQUIRE_IMAGES and not dry_run:
            raise PipelineError(msg + " No subo un video sin imágenes; "
                                "se reintenta en la próxima ejecución.")
        log.warning("%s Sigo con el fondo animado.", msg)
    mp4 = config.OUTPUT_DIR / f"short_{stamp}.mp4"
    video.render_video(script["title"], words, mp3, dur, mp4,
                       scenes=script["scenes"], image_paths=image_paths,
                       style=style["format"])
    video.validate_video(mp4)

    # 5. Subida
    if dry_run:
        log.info("== 5/5 Subida OMITIDA (--dry-run) ==")
        log.info("Revisá el video en: %s", mp4)
        log.info("Título YouTube: %s", meta["title"])
        return 0
    log.info("== 5/5 Subida ==")
    video_id = youtube.upload(mp4, meta)
    # Solo si se subió bien: notas usadas + estilo (para no repetirlo)
    news.mark_used(script["used_items"], video_id, style=style, script=script["script"],
                   title=script["title"])
    log.info("Listo. Estado actualizado en state.json")
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(description="YouTube Shorts automáticos de Boca")
    parser.add_argument("--dry-run", action="store_true",
                        help="hacer todo menos subir a YouTube")
    parser.add_argument("--hours", type=float, default=None,
                        help="antigüedad máxima de las noticias (por defecto 12)")
    parser.add_argument("--ignore-state", action="store_true",
                        help="no descartar noticias ya usadas")
    args = parser.parse_args()

    setup_logging()
    try:
        sys.exit(run(args.dry_run, args.hours, args.ignore_state))
    except PipelineError as e:
        log.error("FALLÓ EL PIPELINE: %s", e)
        log.error("No se subió nada.")
        sys.exit(1)
    except Exception:  # error inesperado: mostramos el detalle completo
        log.exception("Error inesperado. No se subió nada.")
        sys.exit(1)


if __name__ == "__main__":
    main()
