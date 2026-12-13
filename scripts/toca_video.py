"""Decide si ya toca generar un video nuevo (lo usa el workflow de GitHub).

Lee state.json, busca la fecha de la última subida y escribe en la salida
"correr=true" si pasaron al menos --horas horas, o "correr=false" si no.
Usa solo la librería estándar, así corre sin instalar nada.

Ejemplo:  python scripts/toca_video.py --horas 8
"""
import argparse
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

# Margen de 45 minutos: la revisión corre una vez por hora (minuto 23) y el
# pipeline tarda unos minutos, así la subida siguiente no se atrasa una hora
# entera por haber llegado unos minutos antes de cumplirse las 8 horas.
MARGEN = timedelta(minutes=45)


def ultima_subida(state):
    """Fecha de la última subida registrada en state.json (o None)."""
    fechas = []
    for clave in ("used", "recent_styles", "recent_videos"):
        for item in state.get(clave) or []:
            if not isinstance(item, dict):
                continue
            # Notas marcadas como vistas sin video (temas repetidos) no cuentan.
            if clave == "used" and not item.get("video"):
                continue
            # Los videos pedidos a mano (con tema o guion propio) no corren
            # el horario del automático.
            if item.get("manual"):
                continue
            ts = item.get("ts")
            if not ts:
                continue
            try:
                fecha = datetime.fromisoformat(ts)
            except ValueError:
                continue
            if fecha.tzinfo is None:
                fecha = fecha.replace(tzinfo=timezone.utc)
            fechas.append(fecha)
    return max(fechas) if fechas else None


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--horas", type=float, default=8)
    parser.add_argument("--state", default="state.json")
    args = parser.parse_args()

    try:
        state = json.loads(Path(args.state).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        state = {}

    ahora = datetime.now(timezone.utc)
    ultima = ultima_subida(state)
    if ultima is None:
        print("Sin subidas registradas: toca video.", file=sys.stderr)
        print("correr=true")
        return

    pasaron = ahora - ultima
    falta = timedelta(hours=args.horas) - MARGEN - pasaron
    if falta <= timedelta(0):
        print(f"Última subida hace {pasaron}: toca video.", file=sys.stderr)
        print("correr=true")
    else:
        print(f"Última subida hace {pasaron}: faltan {falta}. No toca todavía.", file=sys.stderr)
        print("correr=false")


if __name__ == "__main__":
    main()
