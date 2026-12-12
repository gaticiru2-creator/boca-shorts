"""
Script de UNA SOLA VEZ para obtener el refresh token de YouTube.

1. Poné YT_CLIENT_ID y YT_CLIENT_SECRET en tu archivo .env
   (o dejá el archivo client_secret.json descargado de Google Cloud
   en esta misma carpeta).
2. Corré:  python auth_youtube.py
3. Se abre el navegador: elegí la cuenta/canal donde se van a subir los Shorts
   y aceptá los permisos.
4. Copiá el refresh token que se imprime y pegalo en el Secret YT_REFRESH_TOKEN.
"""
import os
from pathlib import Path

from dotenv import load_dotenv
from google_auth_oauthlib.flow import InstalledAppFlow

SCOPES = ["https://www.googleapis.com/auth/youtube.upload"]
HERE = Path(__file__).resolve().parent


def main() -> None:
    load_dotenv(HERE / ".env")
    client_id = os.getenv("YT_CLIENT_ID", "").strip()
    client_secret = os.getenv("YT_CLIENT_SECRET", "").strip()
    secret_file = HERE / "client_secret.json"

    if client_id and client_secret:
        flow = InstalledAppFlow.from_client_config({"installed": {
            "client_id": client_id,
            "client_secret": client_secret,
            "auth_uri": "https://accounts.google.com/o/oauth2/auth",
            "token_uri": "https://oauth2.googleapis.com/token",
            "redirect_uris": ["http://localhost"],
        }}, SCOPES)
    elif secret_file.exists():
        flow = InstalledAppFlow.from_client_secrets_file(str(secret_file), SCOPES)
    else:
        raise SystemExit("Falta YT_CLIENT_ID/YT_CLIENT_SECRET en .env "
                         "o el archivo client_secret.json")

    # access_type=offline + prompt=consent garantizan que Google entregue refresh token.
    creds = flow.run_local_server(port=0, access_type="offline", prompt="consent",
                                  open_browser=True)
    if not creds.refresh_token:
        raise SystemExit("Google no devolvió refresh token. Volvé a intentar.")
    print("\n" + "=" * 70)
    print("Tu YT_REFRESH_TOKEN es (copialo entero, sin espacios):\n")
    print(creds.refresh_token)
    print("=" * 70)
    print("Pegalo en GitHub > Settings > Secrets and variables > Actions > "
          "New repository secret, con el nombre YT_REFRESH_TOKEN.")
    print("Y también en tu .env si querés probar la subida desde tu PC.")


if __name__ == "__main__":
    main()
