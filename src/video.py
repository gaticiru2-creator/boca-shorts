"""
Paso 4: VIDEO.

Dibuja cada cuadro con numpy + Pillow y se lo pasa a ffmpeg por una tubería
(pipe), que lo codifica en MP4 junto con la voz y la música opcional.

Elementos del video (1080x1920, 30 fps):
  - Fondo animado: degradado azul con una franja dorada que ondula suave.
  - Arriba: rótulo del formato (por ejemplo "A FONDO") y el título en una caja.
  - Los colores, el rótulo y el tamaño de los subtítulos cambian según el
    formato elegido en styles.py, para que los videos no sean todos iguales.
  - Centro: subtítulos grandes, con contorno, palabra resaltada en dorado.
  - Abajo: barra de progreso dorada.
No usa fotos, capturas ni escudos: todo se genera por código.
"""
import glob
import json
import os
import random
import subprocess
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from . import config, styles
from .tts import WordTiming
from .utils import PipelineError, log

W, H, FPS = config.WIDTH, config.HEIGHT, config.FPS

# Colores (RGB)
NAVY = np.array([4, 22, 64], dtype=np.float32)
BLUE = np.array([13, 59, 150], dtype=np.float32)
GOLD = np.array([243, 183, 0], dtype=np.float32)
GOLD_T = (255, 196, 20)
WHITE = (255, 255, 255)
BLACK = (0, 0, 0)


# ----------------------------------------------------------------------------
# Fuentes
# ----------------------------------------------------------------------------
FONT_CANDIDATES = [
    # Linux (GitHub Actions instala fonts-montserrat y fonts-dejavu)
    "/usr/share/fonts/**/Montserrat-Black.*",
    "/usr/share/fonts/**/Montserrat-ExtraBold.*",
    "/usr/share/fonts/**/DejaVuSans-Bold.ttf",
    # Windows
    "C:/Windows/Fonts/ariblk.ttf",
    "C:/Windows/Fonts/arialbd.ttf",
    # macOS
    "/System/Library/Fonts/Supplemental/Arial Black.ttf",
]


@lru_cache(maxsize=1)
def find_font() -> str:
    if config.FONT_PATH and Path(config.FONT_PATH).exists():
        return config.FONT_PATH
    for pattern in FONT_CANDIDATES:
        hits = sorted(glob.glob(pattern, recursive=True))
        if hits:
            return hits[0]
    raise PipelineError("No encontré ninguna fuente bold. Instalá fonts-dejavu "
                        "o indicá FONT_PATH con la ruta a un .ttf")


@lru_cache(maxsize=16)
def font(size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(find_font(), size)


# ----------------------------------------------------------------------------
# Fondo animado
# ----------------------------------------------------------------------------
# Lo calculamos en baja resolución (1/8) y lo agrandamos: es suave por
# naturaleza, así que no se nota y es muchísimo más rápido.
_SW, _SH = W // 8, H // 8
_yy, _xx = np.mgrid[0:_SH, 0:_SW].astype(np.float32)
_xn, _yn = _xx / _SW, _yy / _SH


def background(t: float) -> Image.Image:
    # Degradado vertical azul oscuro -> azul, con "nubes" que se mueven lento.
    waves = (np.sin(_xn * 3.0 + t * 0.35) * np.cos(_yn * 2.2 - t * 0.25)
             + 0.5 * np.sin((_xn + _yn) * 5.0 - t * 0.5)) * 0.18
    base = np.clip(_yn * 0.9 + waves + 0.1, 0, 1)[..., None]
    img = NAVY * (1 - base) + BLUE * base

    # Franja dorada diagonal que ondula (a la altura media del cuadro).
    center = 0.52 + 0.04 * np.sin(t * 0.4) + 0.05 * np.sin(_xn * 4.0 + t * 0.8) - (_xn - 0.5) * 0.18
    dist = np.abs(_yn - center)
    band = np.clip(1.0 - dist / 0.075, 0, 1) ** 1.6
    glow = np.clip(1.0 - dist / 0.22, 0, 1) ** 3 * 0.35
    img = img * (1 - band[..., None]) + GOLD * band[..., None]
    img = img + GOLD * glow[..., None] * 0.35

    # Viñeta: bordes más oscuros para que resalte el texto.
    vign = 1.0 - 0.45 * (((_xn - 0.5) * 1.6) ** 2 + ((_yn - 0.5) * 1.2) ** 2)
    img = np.clip(img * vign[..., None], 0, 255).astype(np.uint8)
    return Image.fromarray(img, "RGB").resize((W, H), Image.BICUBIC)


# ----------------------------------------------------------------------------
# Textos
# ----------------------------------------------------------------------------
def _wrap(text: str, fnt: ImageFont.FreeTypeFont, max_w: int) -> list[str]:
    lines, line = [], ""
    for word in text.split():
        test = f"{line} {word}".strip()
        if fnt.getlength(test) <= max_w:
            line = test
        else:
            if line:
                lines.append(line)
            line = word
    if line:
        lines.append(line)
    return lines


DEFAULT_STYLE = styles.FORMATS[0]


def header_layer(title: str, style: dict = DEFAULT_STYLE) -> Image.Image:
    """Capa transparente con el rótulo y el título (no cambia en todo el video)."""
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    theme = style["theme"]

    # Rótulo del formato
    tag = style["label"]
    tag_font = font(46)
    while tag_font.getlength(tag) > W - 220 and tag_font.size > 30:
        tag_font = font(tag_font.size - 4)
    tw = tag_font.getlength(tag)
    x0 = (W - tw) / 2 - 34
    d.rounded_rectangle((x0, 150, x0 + tw + 68, 230), radius=40, fill=theme["pill_bg"])
    d.text((W / 2, 190), tag, font=tag_font, fill=theme["pill_fg"], anchor="mm")

    # Título: hasta 3 líneas; achicamos la letra si no entra.
    for size in (76, 68, 60, 54):
        tfont = font(size)
        lines = _wrap(title.upper(), tfont, W - 160)
        if len(lines) <= 3:
            break
    lines = lines[:3]
    line_h = int(size * 1.2)
    box_h = line_h * len(lines) + 60
    d.rounded_rectangle((50, 260, W - 50, 260 + box_h), radius=36,
                        fill=(4, 18, 52, 215), outline=theme["accent"], width=6)
    for i, ln in enumerate(lines):
        d.text((W / 2, 260 + 30 + line_h * i + line_h / 2), ln, font=tfont,
               fill=WHITE, anchor="mm")
    return layer


def caption_groups(words: list[WordTiming], per_group: int) -> list[list[WordTiming]]:
    """Agrupa palabras de a `per_group`, cortando también en pausas largas."""
    groups, cur = [], []
    for w in words:
        if cur and (len(cur) >= per_group or w.start - cur[-1].end > 0.35):
            groups.append(cur)
            cur = []
        cur.append(w)
    if cur:
        groups.append(cur)
    return groups


@lru_cache(maxsize=512)
def caption_image(group_text: tuple[str, ...], active: int,
                  highlight: tuple = GOLD_T) -> Image.Image:
    """Dibuja un grupo de palabras; la palabra `active` va en el color `highlight`."""
    layer = Image.new("RGBA", (W, 700), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    words = [w.upper() for w in group_text]
    size = 112
    while size > 60:  # achicamos si la línea más larga no entra
        f = font(size)
        lines = _wrap(" ".join(words), f, W - 120)
        if len(lines) <= 2 and all(f.getlength(ln) <= W - 120 for ln in lines):
            break
        size -= 8
    f = font(size)
    line_h = int(size * 1.25)
    y = 350 - line_h * len(lines) / 2
    idx = 0
    for ln in lines:
        lw = ln.split()
        total = f.getlength(" ".join(lw))
        x = (W - total) / 2
        for word in lw:
            color = highlight if idx == active else WHITE
            d.text((x, y), word, font=f, fill=color, stroke_width=10, stroke_fill=BLACK)
            x += f.getlength(word + " ")
            idx += 1
        y += line_h
    return layer


# ----------------------------------------------------------------------------
# Render
# ----------------------------------------------------------------------------
def _pick_music() -> Path | None:
    tracks = [p for p in config.MUSIC_DIR.glob("*")
              if p.suffix.lower() in (".mp3", ".wav", ".ogg", ".m4a")]
    return random.choice(tracks) if tracks else None


# ----------------------------------------------------------------------------
# Escenas con imagen IA
# ----------------------------------------------------------------------------
CARD = 960                      # tamaño de la tarjeta con la imagen
CARD_X, CARD_Y = (W - CARD) // 2, 620
CROSSFADE = 0.3                 # segundos de fundido entre escenas
CAPTION_Y = 1230                # y de la capa de subtítulos (centro en y=1580)


def _rounded_mask(size: int, radius: int) -> Image.Image:
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, size - 1, size - 1), radius=radius, fill=255)
    return mask


@lru_cache(maxsize=8)
def _card_assets(accent: tuple = GOLD_T):
    """Máscara redondeada de la tarjeta y su borde del color del formato."""
    mask = _rounded_mask(CARD, 40)
    border = Image.new("RGBA", (CARD + 16, CARD + 16), (0, 0, 0, 0))
    ImageDraw.Draw(border).rounded_rectangle((0, 0, CARD + 15, CARD + 15), radius=48,
                                             outline=accent, width=8)
    return mask, border


def _credit_strip(text: str) -> Image.Image:
    """Texto chico con el crédito de una foto real (lo piden sus licencias)."""
    fnt = font(26)
    while fnt.getlength(text) > CARD and len(text) > 20:
        text = text[:-2].rstrip() + "…"
    img = Image.new("RGBA", (CARD, 40), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    x = (CARD - fnt.getlength(text)) / 2
    d.text((x, 4), text, font=fnt, fill=(235, 235, 235, 230),
           stroke_width=2, stroke_fill=(0, 0, 0, 200))
    return img


# Movimientos de cámara ("efecto Ken Burns"). Cada escena usa uno distinto.
MOVES = ["zoom_in", "pan_right", "zoom_out", "pan_left", "pan_up"]


def _ease(x: float) -> float:
    """Suaviza el movimiento: arranca y termina despacio."""
    return x * x * (3 - 2 * x)


class SceneVisual:
    """Prepara una imagen: fondo desenfocado (fijo) + tarjeta con movimiento de cámara."""

    def __init__(self, path: Path, move: str = "zoom_in", accent: tuple = GOLD_T,
                 credit: str | None = None):
        self.move = move
        self.accent = accent
        self.credit = _credit_strip(credit) if credit else None
        # Las fotos reales suelen ser verticales: recortamos más cerca de arriba
        # para no cortarle la cabeza al jugador.
        self.focus_y = 0.25 if credit else 0.5
        from PIL import ImageEnhance, ImageFilter, ImageOps
        img = ImageOps.exif_transpose(Image.open(path)).convert("RGB")
        side = min(img.size)  # recorte cuadrado
        self.src = ImageOps.fit(img, (side, side), Image.LANCZOS,
                                centering=(0.5, self.focus_y))
        bg = ImageOps.fit(img, (W // 4, H // 4), Image.BILINEAR)
        bg = bg.filter(ImageFilter.GaussianBlur(10))
        bg = ImageEnhance.Brightness(bg).enhance(0.45)
        tint = Image.new("RGB", bg.size, (6, 30, 90))
        self.bg = Image.blend(bg, tint, 0.35).resize((W, H), Image.BICUBIC)

    def detail_shot(self, move: str) -> "SceneVisual":
        """Copia de esta escena como 'plano de detalle': más cerca y con otro movimiento."""
        import copy
        shot = copy.copy(self)
        side = self.src.size[0]
        crop = int(side / 1.45)  # recorte más cerrado (en fotos, hacia la cara)
        x, y = (side - crop) // 2, int((side - crop) * (0.15 if self.credit else 0.6))
        shot.src = self.src.crop((x, y, x + crop, y + crop))
        shot.move = move
        return shot

    def _box(self, p: float) -> tuple[float, float, float, float]:
        """Qué parte de la imagen se ve, según el movimiento y el avance p (0 a 1)."""
        side = self.src.size[0]
        if self.move in ("zoom_in", "zoom_out"):
            z = 1.0 + 0.16 * (p if self.move == "zoom_in" else 1 - p)
            crop = side / z
            x = y = (side - crop) / 2
        else:  # paneos: imagen un poco ampliada que se desplaza
            crop = side / 1.18
            margin = side - crop
            x, y = margin / 2, margin / 2
            if self.move == "pan_right":
                x = margin * p
            elif self.move == "pan_left":
                x = margin * (1 - p)
            elif self.move == "pan_up":
                y = margin * (1 - p)
        return (x, y, x + crop, y + crop)

    def frame(self, progress: float, punch: float = 0.0) -> Image.Image:
        """progress: 0 a 1 durante la escena. punch: zoom extra al entrar (0 a 1)."""
        mask, border = _card_assets(self.accent)
        x0, y0, x1, y1 = self._box(_ease(progress))
        if punch:  # "golpe" de zoom al aparecer la imagen
            k = (x1 - x0) * 0.08 * punch
            x0, y0, x1, y1 = x0 + k, y0 + k, x1 - k, y1 - k
        card = self.src.resize((CARD, CARD), Image.BICUBIC, box=(x0, y0, x1, y1))
        out = self.bg.copy()
        out.paste(card, (CARD_X, CARD_Y), mask)
        out.paste(border, (CARD_X - 8, CARD_Y - 8), border)
        if self.credit:  # crédito de la foto, justo arriba de la tarjeta
            out.paste(self.credit, (CARD_X, CARD_Y - 48), self.credit)
        return out


def scene_start_times(scenes: list[dict], words: list[WordTiming]) -> list[float]:
    """
    Busca en qué momento la voz dice las 'start_words' de cada escena.
    Si no las encuentra, reparte las escenas en partes iguales.
    """
    from .news import _normalize
    spoken = [_normalize(w.word) for w in words]
    starts, last_idx = [], 0
    for n, sc in enumerate(scenes):
        if n == 0:
            starts.append(0.0)
            continue
        target = _normalize(sc.get("start_words", "")).split()[:3]
        found = None
        if target:
            for i in range(last_idx + 1, len(spoken) - len(target) + 1):
                if spoken[i:i + len(target)] == target:
                    found = i
                    break
        if found is None:
            log.warning("No encontré dónde empieza la escena %d; reparto el tiempo", n + 1)
            total = words[-1].end
            return [total * k / len(scenes) for k in range(len(scenes))]
        starts.append(words[found].start)
        last_idx = found
    return starts


MAX_SHOT = 7.0  # segundos máximos de un plano antes de cortar a un detalle


def split_long_shots(starts: list[float], visuals: list, duration: float):
    """Parte las escenas largas en dos planos (general + detalle de la misma imagen)."""
    new_starts, new_visuals = [], []
    for i, (s, vis) in enumerate(zip(starts, visuals)):
        end = starts[i + 1] if i + 1 < len(starts) else duration
        new_starts.append(s)
        new_visuals.append(vis)
        if vis is not None and end - s > MAX_SHOT:
            other = MOVES[(MOVES.index(vis.move) + 2) % len(MOVES)]
            new_starts.append(s + (end - s) / 2)
            new_visuals.append(vis.detail_shot(other))
    return new_starts, new_visuals


def _base_frame(t: float, scene_idx: int, starts: list[float], visuals: list,
                duration: float) -> Image.Image:
    vis = visuals[scene_idx] if visuals else None
    if vis is None:
        return background(t)
    end = starts[scene_idx + 1] if scene_idx + 1 < len(starts) else duration
    elapsed = t - starts[scene_idx]
    progress = elapsed / max(end - starts[scene_idx], 0.1)
    # Golpe de zoom en los primeros 0,5 s de cada escena (menos la primera)
    punch = max(0.0, 1 - elapsed / 0.5) if scene_idx > 0 else 0.0
    return vis.frame(min(max(progress, 0), 1), punch)


def render_frame(t: float, duration: float, header: Image.Image,
                 groups: list[list[WordTiming]],
                 starts: list[float] | None = None,
                 visuals: list | None = None,
                 theme: dict = DEFAULT_STYLE["theme"]) -> Image.Image:
    starts = starts or [0.0]
    visuals = visuals or []
    idx = max(i for i, s in enumerate(starts) if s <= t) if t >= starts[0] else 0
    frame = _base_frame(t, idx, starts, visuals, duration)
    # Fundido con la escena anterior durante los primeros instantes de cada escena
    if idx > 0 and t - starts[idx] < CROSSFADE:
        prev = _base_frame(t, idx - 1, starts, visuals, duration)
        frame = Image.blend(prev, frame, (t - starts[idx]) / CROSSFADE)
    frame = frame.convert("RGBA")
    frame.alpha_composite(header)

    # Subtítulo: el grupo cuyo intervalo contiene a t (o el último que empezó,
    # para que no "parpadee" entre palabras).
    current = None
    for g in groups:
        if g[0].start <= t:
            current = g
        else:
            break
    if current and t <= current[-1].end + 0.6:
        active = max(i for i, w in enumerate(current) if w.start <= t)
        img = caption_image(tuple(w.word for w in current), active, theme["highlight"])
        frame.alpha_composite(img, (0, CAPTION_Y + theme["caption_dy"]))

    # Barra de progreso
    d = ImageDraw.Draw(frame)
    d.rectangle((0, H - 18, int(W * min(t / duration, 1)), H), fill=theme["accent"])
    return frame.convert("RGB")


def render_video(title: str, words: list[WordTiming], voice_mp3: Path,
                 audio_dur: float, out_mp4: Path,
                 scenes: list[dict] | None = None,
                 image_paths: list[Path | None] | None = None,
                 style: dict | None = None,
                 credits: list[str | None] | None = None) -> Path:
    style = style or DEFAULT_STYLE
    theme = style["theme"]
    duration = round(audio_dur + 0.8, 2)  # pequeña cola al final
    n_frames = int(duration * FPS)
    header = header_layer(title, style)
    # WORDS_PER_CAPTION en .env manda; si no está, cada formato usa su tamaño.
    per_group = int(os.getenv("WORDS_PER_CAPTION") or theme["words"])
    groups = caption_groups(words, per_group)
    log.info("Diseño: rótulo '%s', subtítulos de a %d palabras", style["label"], per_group)
    music = _pick_music()

    # Escenas: cuándo empieza cada una y su imagen (None = fondo animado)
    starts, visuals = [0.0], []
    if scenes and image_paths and any(image_paths):
        starts = scene_start_times(scenes, words)
        shift = random.randrange(len(MOVES))  # cada video arranca con otro movimiento
        for n, p in enumerate(image_paths):
            try:
                move = MOVES[(n + shift) % len(MOVES)]
                credit = credits[n] if credits and n < len(credits) else None
                visuals.append(SceneVisual(p, move, theme["accent"], credit) if p else None)
            except Exception as e:  # noqa: BLE001  (imagen corrupta)
                log.warning("Imagen inválida %s, uso fondo animado: %s", p, e)
                visuals.append(None)
        starts, visuals = split_long_shots(starts, visuals, duration)
        log.info("Planos: %s", ", ".join(f"{s:.1f}s" for s in starts))

    cmd = ["ffmpeg", "-y", "-loglevel", "error",
           "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS),
           "-i", "-",                       # entrada 0: cuadros desde Python
           "-i", str(voice_mp3)]            # entrada 1: locución
    if music:
        log.info("Música de fondo: %s", music.name)
        cmd += ["-stream_loop", "-1", "-i", str(music),  # entrada 2: música en loop
                "-filter_complex",
                f"[2:a]volume={config.MUSIC_VOLUME},afade=t=out:st={duration - 1.5}:d=1.5[m];"
                f"[1:a][m]amix=inputs=2:duration=first:normalize=0[a]",
                "-map", "0:v", "-map", "[a]"]
    else:
        log.info("Sin música (assets/music está vacía)")
        cmd += ["-map", "0:v", "-map", "1:a"]
    cmd += ["-t", str(duration),
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
            "-pix_fmt", "yuv420p", "-profile:v", "high",
            "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
            "-movflags", "+faststart", str(out_mp4)]

    log.info("Renderizando %d cuadros (%.1f s)...", n_frames, duration)
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        for i in range(n_frames):
            frame = render_frame(i / FPS, duration, header, groups, starts, visuals, theme)
            proc.stdin.write(frame.tobytes())
            if i and i % (FPS * 10) == 0:
                log.info("  %d/%d cuadros", i, n_frames)
        proc.stdin.close()
    except BrokenPipeError:
        pass
    err = proc.stderr.read().decode(errors="replace")
    if proc.wait() != 0:
        raise PipelineError(f"ffmpeg falló al crear el video:\n{err}")
    log.info("Video listo: %s", out_mp4)
    return out_mp4


# ----------------------------------------------------------------------------
# Validación antes de subir
# ----------------------------------------------------------------------------
def probe(path: Path) -> dict:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries",
         "format=duration:stream=codec_type,width,height,r_frame_rate",
         "-of", "json", str(path)],
        capture_output=True, text=True, check=True)
    return json.loads(out.stdout)


def validate_video(path: Path) -> dict:
    """Controla duración < 60 s, 1080x1920 y que haya audio. Si no, error."""
    if not path.exists() or os.path.getsize(path) < 100_000:
        raise PipelineError(f"El video {path} no existe o está vacío")
    info = probe(path)
    dur = float(info["format"]["duration"])
    v = [s for s in info["streams"] if s["codec_type"] == "video"]
    a = [s for s in info["streams"] if s["codec_type"] == "audio"]
    problems = []
    if dur >= 60:
        problems.append(f"dura {dur:.1f} s (debe ser < 60 s)")
    if not v or (v[0]["width"], v[0]["height"]) != (W, H):
        problems.append(f"la resolución no es {W}x{H}")
    if not a:
        problems.append("no tiene audio")
    if problems:
        raise PipelineError("Video inválido: " + "; ".join(problems))
    summary = {"duration": round(dur, 2), "width": v[0]["width"],
               "height": v[0]["height"], "fps": v[0]["r_frame_rate"], "audio": True}
    log.info("Validación OK: %s", summary)
    return summary
