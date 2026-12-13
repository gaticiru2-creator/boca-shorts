"""
Pipeline completo: noticias -> guion -> voz -> video -> validación -> YouTube.

Uso:
    python -m src.main             # todo, incluida la subida
    python -m src.main --dry-run   # todo menos la subida (deja el MP4 en ./output)

Videos a pedido (el automático no los usa):
    --tema "la renovación de Merentiel"   video solo sobre ese tema, con noticias reales
    --guion "texto..."                     usar tu propio guion tal cual
    --guion-archivo mi_guion.txt           lo mismo, leyendo el texto de un archivo

Opciones útiles para probar:
    --hours 24          buscar noticias de las últimas 24 h en vez de 12
    --ignore-state      no descartar las notas ya usadas
"""
import argparse
import json
import random
import sys
from datetime import datetime, timezone
from pathlib import Path

from . import config, images, news, photos, script_gen, styles, tts, video, youtube
from .utils import PipelineError, log, setup_logging


def _make_script(dry_run: bool, hours: float | None, ignore_state: bool,
                 tema: str | None, guion: str | None) -> tuple[dict | None, dict]:
    """Pasos 1 y 2. Devuelve (guion, estilo); guion=None si no hay nada para subir."""
    recent_styles = news.load_state().get("recent_styles")
    style = styles.pick_style(recent_styles)

    if guion:  # ---- Guion propio: no se buscan noticias ----
        log.info("== 1/5 Noticias OMITIDAS (guion propio) ==")
        log.info("== 2/5 Guion propio ==")
        log.info("Diseño: %s", style["format"]["id"])
        return script_gen.complete_own_script(guion), style

    if tema:  # ---- Tema pedido: noticias solo de ese tema ----
        log.info("== 1/5 Noticias sobre: %s ==", tema)
        items = news.search_topic(tema, hours)
        if not items:
            raise PipelineError(f"No encontré noticias sobre «{tema}» en las últimas "
                                f"{hours or news.TOPIC_MAX_AGE_HOURS:.0f} horas. Probá "
                                "con otras palabras (por ejemplo, el apellido del jugador).")
        news.enrich(items[:script_gen.MAX_CANDIDATES])
        log.info("== 2/5 Guion ==")
        # Un solo tema: formato "A fondo", con un gancho que no se haya usado hace poco.
        style["format"] = styles._by_id(styles.FORMATS, "a_fondo")
        last_hooks = [r.get("hook") for r in (recent_styles or [])[-styles.AVOID_HOOKS:]]
        style["hook"] = random.choice([h for h in styles.HOOKS if h["id"] not in last_hooks]
                                      or styles.HOOKS)
        log.info("Formato: %s | gancho: %s", style["format"]["id"], style["hook"]["id"])
        try:
            return script_gen.generate_script(items, style=style, topic=tema), style
        except script_gen.NoTopicNews:
            raise PipelineError(f"Encontré notas, pero ninguna trata de verdad sobre «{tema}». "
                                "Probá con otras palabras.") from None

    # ---- Automático: noticias nuevas ----
    log.info("== 1/5 Noticias ==")
    items = news.get_fresh_news(hours, ignore_state=ignore_state)
    if not items:
        log.info("No hay noticias nuevas. Nada para subir. ¡Hasta la próxima!")
        return None, style
    news.enrich(items[:script_gen.MAX_CANDIDATES])

    log.info("== 2/5 Guion ==")
    log.info("Formato: %s | gancho: %s", style["format"]["id"], style["hook"]["id"])
    history = [] if ignore_state else news.recent_history()
    log.info("Videos recientes que la IA tiene en cuenta para no repetir: %d", len(history))
    try:
        return script_gen.generate_script(items, style=style, history=history), style
    except script_gen.NothingNew as e:
        log.info("Las notas nuevas son temas ya contados, sin novedades (%s). "
                 "Nada para subir.", e)
        if not dry_run:
            news.mark_used(items)  # no volver a ofrecerlas (no cuenta como subida)
        return None, style


def run(dry_run: bool, hours: float | None, ignore_state: bool,
        tema: str | None = None, guion: str | None = None) -> int:
    config.OUTPUT_DIR.mkdir(exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M")
    tema = (tema or "").strip() or None
    guion = (guion or "").strip() or None
    if tema and guion:
        raise PipelineError("Usá tema O guion propio, no los dos a la vez.")

    script, style = _make_script(dry_run, hours, ignore_state, tema, guion)
    if script is None:
        return 0
    log.info("Guion:\n%s", script["script"])

    # 3. Voz
    log.info("== 3/5 Voz ==")
    mp3 = config.OUTPUT_DIR / f"short_{stamp}.mp3"
    words, dur = tts.make_voiceover(script["script"], mp3)

    # 4. Imágenes (fotos libres de jugadores + imágenes IA) + video + validación
    log.info("== 4/5 Imágenes y video ==")
    scenes = script["scenes"]
    photo_map = photos.fetch_scene_photos(scenes, config.OUTPUT_DIR, f"short_{stamp}")
    ai_idx = [i for i in range(len(scenes)) if i not in photo_map]
    ai_paths = images.generate_scene_images([scenes[i] for i in ai_idx], config.OUTPUT_DIR,
                                            f"short_{stamp}")
    image_paths = [photo_map[i].path if i in photo_map else None for i in range(len(scenes))]
    for i, path in zip(ai_idx, ai_paths):
        image_paths[i] = path
    credits = [photo_map[i].credit_line() if i in photo_map else None
               for i in range(len(scenes))]
    script["photos"] = list({ph.page_url: ph for ph in photo_map.values()}.values())

    meta = youtube.build_metadata(script)
    (config.OUTPUT_DIR / f"short_{stamp}.json").write_text(json.dumps(
        {**{k: v for k, v in script.items() if k not in ("used_items", "photos")},
         "style": {"format": style["format"]["id"], "hook": style["hook"]["id"]},
         "sources_used": news.to_dicts(script["used_items"]),
         "photos": [{"person": ph.person, "author": ph.author, "license": ph.license,
                     "url": ph.page_url} for ph in script["photos"]],
         "youtube": meta},
        ensure_ascii=False, indent=2), encoding="utf-8")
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
                       style=style["format"], credits=credits)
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
                   title=script["title"], manual=bool(tema or guion))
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
    parser.add_argument("--tema", default=None,
                        help="hacer un video solo sobre este tema (con noticias reales)")
    parser.add_argument("--guion", default=None,
                        help="usar este guion tal cual (máximo 150 palabras)")
    parser.add_argument("--guion-archivo", default=None,
                        help="leer el guion propio de un archivo de texto")
    args = parser.parse_args()

    setup_logging()
    try:
        guion = args.guion
        if args.guion_archivo:
            guion = Path(args.guion_archivo).read_text(encoding="utf-8")
        sys.exit(run(args.dry_run, args.hours, args.ignore_state, args.tema, guion))
    except PipelineError as e:
        log.error("FALLÓ EL PIPELINE: %s", e)
        log.error("No se subió nada.")
        sys.exit(1)
    except Exception:  # error inesperado: mostramos el detalle completo
        log.exception("Error inesperado. No se subió nada.")
        sys.exit(1)


if __name__ == "__main__":
    main()
