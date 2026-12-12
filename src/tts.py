"""
Paso 3: VOZ.

Convierte el guion en un MP3 y devuelve el momento exacto de cada palabra
(para sincronizar los subtítulos). Hoy usa edge-tts (gratis); para cambiar
de proveedor, creá otra clase con el mismo método `synthesize`.
"""
import asyncio
import subprocess
from dataclasses import dataclass
from pathlib import Path

from . import config
from .utils import PipelineError, log, retry


@dataclass
class WordTiming:
    word: str
    start: float  # segundos
    end: float


class TTSProvider:
    def synthesize(self, text: str, out_mp3: Path, rate: str) -> list[WordTiming]:
        raise NotImplementedError  # pragma: no cover


class EdgeTTSProvider(TTSProvider):
    def __init__(self, voice: str):
        self.voice = voice

    async def _run(self, text: str, out_mp3: Path, rate: str) -> list[WordTiming]:
        import edge_tts
        com = edge_tts.Communicate(text, self.voice, rate=rate, boundary="WordBoundary")
        words: list[WordTiming] = []
        with open(out_mp3, "wb") as f:
            async for chunk in com.stream():
                if chunk["type"] == "audio":
                    f.write(chunk["data"])
                elif chunk["type"] == "WordBoundary":
                    # offset y duration vienen en unidades de 100 nanosegundos
                    start = chunk["offset"] / 1e7
                    words.append(WordTiming(chunk["text"], start,
                                            start + chunk["duration"] / 1e7))
        return words

    def synthesize(self, text: str, out_mp3: Path, rate: str) -> list[WordTiming]:
        return asyncio.run(self._run(text, out_mp3, rate))


def audio_duration(path: Path) -> float:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=nw=1:nk=1", str(path)],
        capture_output=True, text=True, check=True)
    return float(out.stdout.strip())


def _faster(rate: str, extra: int) -> str:
    """'+8%' + 6 -> '+14%'"""
    return f"{int(rate.strip('%')) + extra:+d}%"


def make_voiceover(text: str, out_mp3: Path,
                   provider: TTSProvider | None = None) -> tuple[list[WordTiming], float]:
    """
    Genera la locución. Si dura demasiado para un Short, la vuelve a generar
    un poco más rápida (hasta 3 veces). Devuelve (palabras, duración).
    """
    provider = provider or EdgeTTSProvider(config.TTS_VOICE)
    rate = config.TTS_RATE
    max_audio = config.MAX_DURATION_S - 1.0  # dejamos 1 s de cola al final
    for step in range(4):
        words = retry(lambda: provider.synthesize(text, out_mp3, rate),
                      what="Texto a voz", attempts=4)
        if not words:
            raise PipelineError("El TTS no devolvió tiempos por palabra")
        dur = audio_duration(out_mp3)
        log.info("Locución: %.1f s, %d palabras, velocidad %s", dur, len(words), rate)
        if dur <= max_audio:
            return words, dur
        rate = _faster(rate, 6)
        log.warning("La locución es muy larga; pruebo más rápido (%s)", rate)
    raise PipelineError(f"La locución dura {dur:.1f} s y no entra en un Short")
