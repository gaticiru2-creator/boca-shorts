# Boca Shorts 🤖⚽

Genera y sube **YouTube Shorts automáticos con las noticias de Boca Juniors**, cada 8 horas,
usando solo servicios **gratuitos** (sin tarjeta de crédito) y GitHub Actions.

```
RSS (Google News, Olé, TyC Sports, ESPN, Planeta Boca Juniors, Bolavip, La Número 12, Infobae)
   → Guion con IA (Gemini; si falla, Groq)
   → Voz (edge-tts, es-AR-TomasNeural) con tiempos por palabra
   → Imágenes IA por escena (Cloudflare Workers AI, opcional)
   → Video 1080x1920 con fondo animado azul y oro + subtítulos sincronizados
   → Validación (duración < 60 s, resolución, audio)
   → Subida a YouTube (#Shorts, fuentes en la descripción, contenido sintético declarado)
```

> 👉 **¿Primera vez?** Seguí la guía detallada con cada clic: [GUIA_PASO_A_PASO.md](GUIA_PASO_A_PASO.md)

## Estructura

| Archivo | Qué hace |
|---|---|
| `src/news.py` | Lee los RSS, filtra las últimas 12 h, saca repetidas y ya usadas (`state.json`) |
| `src/llm.py` | Proveedores de IA (Gemini y Groq). Para sumar otro, se agrega una clase |
| `src/styles.py` | Elige el formato y el tipo de gancho de cada video, sin repetir los recientes |
| `src/script_gen.py` | `generate_script(news_items)`: prompt, validación del JSON, reintentos y respaldo |
| `src/tts.py` | Texto a voz con edge-tts y tiempos por palabra |
| `src/images.py` | Genera una imagen IA por escena (Cloudflare FLUX; si falla, fondo animado) |
| `src/video.py` | Dibuja los cuadros y arma el MP4 con ffmpeg; valida el resultado |
| `src/youtube.py` | Sube el video con la YouTube Data API v3 |
| `src/main.py` | Une todo. `--dry-run` hace todo menos subir |
| `auth_youtube.py` | Se corre **una sola vez** para obtener el refresh token de YouTube |
| `tests/test_fallback.py` | Prueba (sin internet) que si Gemini falla se use Groq |
| `.github/workflows/shorts.yml` | Programa la ejecución (revisa cada hora, sube cada 8 horas) |
| `scripts/toca_video.py` | Decide si ya pasaron 8 horas desde la última subida |
| `assets/music/` | Poné acá MP3 propios o libres de derechos si querés música (opcional) |

---

## Guía paso a paso

### 0. Lo que necesitás instalado en tu PC

- **Python 3.10 o más nuevo**: https://www.python.org/downloads/ (en Windows, tildá *"Add Python to PATH"*).
- **ffmpeg**: en Windows abrí PowerShell y corré `winget install Gyan.FFmpeg`
  (cerrá y volvé a abrir la terminal). Comprobá con `ffmpeg -version`.
- **Git** y una cuenta en **GitHub** (gratis).

Abrí una terminal en la carpeta del proyecto y creá el entorno:

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
```

(En Mac/Linux: `source .venv/bin/activate` y `cp .env.example .env`.)

### 1. Clave gratuita de Gemini (IA principal)

1. Entrá a https://aistudio.google.com con tu cuenta de Google.
2. Botón **Get API key** → **Create API key**.
3. Copiala y pegala en `.env` en `GEMINI_API_KEY=`.

El modelo por defecto es `gemini-3.8-flash` (Flash estable con plan gratuito según la
documentación oficial a diciembre de 2026). Si Google lo da de baja, cambialo con la
variable `GEMINI_MODEL`. Lista actual: https://ai.google.dev/gemini-api/docs/models

> ⚠️ En el plan gratuito, Google puede usar lo que le mandás para mejorar sus productos.
> Acá solo se mandan titulares públicos, así que no es un problema.

### 2. Clave gratuita de Groq (IA de respaldo)

1. Entrá a https://console.groq.com y creá una cuenta (no pide tarjeta).
2. Menú **API Keys** → **Create API Key**.
3. Pegala en `.env` en `GROQ_API_KEY=`.

El modelo por defecto es `openai/gpt-oss-120b`. **Nota:** pediste `llama-3.3-70b-versatile`,
pero Groq lo dio de baja para cuentas gratuitas el 16/08/2026 y recomienda
`openai/gpt-oss-120b` como reemplazo. Si querés otro, usá la variable `GROQ_MODEL`.
Modelos vigentes: https://console.groq.com/docs/models

### 3. Límites de los planes gratuitos (¡cambian seguido!)

Los límites (pedidos por minuto / por día) de Gemini y Groq **cambian sin aviso**. Este
proyecto hace como mucho unos pocos pedidos cada 8 horas, muy por debajo de cualquier límite
razonable, pero si ves errores 429 revisá:

- Gemini: https://aistudio.google.com/rate-limit (tus límites reales) y https://ai.google.dev/gemini-api/docs/rate-limits
- Groq: https://console.groq.com/settings/limits y https://console.groq.com/docs/rate-limits

Si Gemini devuelve 429, el programa reintenta y pasa solo a Groq.

### 4. Primera prueba en tu PC (sin YouTube)

```powershell
python -m src.main --dry-run
```

Si no hay noticias nuevas termina sin error. Para forzar una prueba:
`python -m src.main --dry-run --hours 24 --ignore-state`.
El video queda en `output/short_FECHA.mp4` junto a un `.json` con el guion, las fuentes
y los datos que se usarían en YouTube. **Miralo antes de seguir.**

También podés correr la prueba del respaldo de IA (no gasta cuota):

```powershell
python -m tests.test_fallback
```

### 5. Proyecto en Google Cloud + YouTube Data API v3

1. Entrá a https://console.cloud.google.com (con la cuenta dueña del canal) →
   selector de proyectos arriba → **New Project** → nombre `boca-shorts` → **Create**.
2. Menú ☰ → **APIs & Services** → **Library** → buscá **YouTube Data API v3** → **Enable**.
3. **APIs & Services → OAuth consent screen** (o "Google Auth Platform"):
   - Tipo de usuario: **External**. Completá nombre de la app, tu email de soporte y de contacto.
   - En **Audience / Test users** agregá tu propio email.
   - Muy importante: hay que **publicar la app** (pasarla a *In production*). Si queda en
     *Testing*, **el refresh token vence a los 7 días** y el bot deja de subir. Para publicarla,
     Google exige una página de inicio y una política de privacidad: ya están en `docs/` y se
     publican gratis con GitHub Pages (ver [GUIA_PASO_A_PASO.md](GUIA_PASO_A_PASO.md), Parte 7b).
     Después de publicarla hay que repetir el paso 6. No hace falta que Google verifique la app
     para uso personal (no le subas logo): al hacer el login vas a ver "Google no verificó esta
     app" → **Avanzado** → **Ir a Boca Shorts**.
4. **APIs & Services → Credentials → Create credentials → OAuth client ID**:
   - Application type: **Desktop app** → **Create**.
   - Copiá el **Client ID** y el **Client secret** a `.env` (`YT_CLIENT_ID`, `YT_CLIENT_SECRET`).

### 6. Obtener el refresh token (una sola vez)

```powershell
python auth_youtube.py
```

Se abre el navegador: elegí la cuenta **y el canal** donde se van a subir los Shorts y aceptá.
En la terminal aparece el token: pegalo en `.env` como `YT_REFRESH_TOKEN=` y guardalo para el
paso 8. Tratá este token como una contraseña: no lo compartas ni lo subas a GitHub.

Para probar una subida real desde tu PC, dejá `YT_PRIVACY=private` en `.env` y corré
`python -m src.main --hours 24 --ignore-state`.

### 7. ⚠️ Advertencia importante: auditoría de YouTube

Google bloquea como **privados** todos los videos subidos por la API desde proyectos nuevos
**no auditados**, aunque pidas "public". El pipeline funciona igual, pero nadie va a ver los
videos hasta que pases la auditoría.

Cómo pedirla:
1. Formulario oficial: **https://support.google.com/youtube/contact/yt_api_form**
   (YouTube API Services – Audit and Quota Extension Form).
2. Elegí la opción de auditoría para quitar la restricción de videos privados.
3. Datos que te van a pedir: el número/ID del proyecto de Google Cloud, el canal, y una
   explicación de uso. Ejemplo: *"Herramienta personal que sube a mi propio canal 3 Shorts
   diarios con resúmenes de noticias de Boca Juniors, citando las fuentes. Solo usa el scope
   youtube.upload para mi canal."*
4. Puede tardar varias semanas. Revisá las políticas antes:
   https://developers.google.com/youtube/terms/developer-policies

Mientras tanto podés usar `YT_PRIVACY=private` y publicar a mano desde YouTube Studio los
videos que te gusten.

### 8. Subir el proyecto a GitHub y cargar los Secrets

1. En https://github.com/new creá un repositorio **público**: hace falta para publicar gratis
   las páginas de `docs/` con GitHub Pages, y los minutos de Actions son ilimitados.
   Las claves no quedan expuestas (`.env` y `api.txt` no se suben; los Secrets son privados).
2. En la carpeta del proyecto:
   ```powershell
   git init
   git add .
   git commit -m "Boca Shorts"
   git branch -M main
   git remote add origin https://github.com/TU_USUARIO/TU_REPO.git
   git push -u origin main
   ```
   (`.env` y `client_secret*.json` no se suben: están en `.gitignore`.)
3. En GitHub: **Settings → Secrets and variables → Actions → New repository secret**.
   Creá estos 7 secrets, uno por uno, con el mismo valor que tenés en `.env`:
   `GEMINI_API_KEY`, `GROQ_API_KEY`, `YT_CLIENT_ID`, `YT_CLIENT_SECRET`, `YT_REFRESH_TOKEN`,
   `CF_ACCOUNT_ID`, `CF_API_TOKEN` (estos dos últimos son opcionales: ver la Parte 0 de la guía).
   Opcional: `CF_ACCOUNT_ID_2` y `CF_API_TOKEN_2`, de una segunda cuenta de Cloudflare que se usa
   solo cuando la primera se queda sin cuota. Ojo: usar varias cuentas gratis para sumar cuota
   puede ir contra las condiciones de Cloudflare.
   Si con las claves cargadas no sale ninguna imagen (por ejemplo, porque se agotó la cuota
   gratis diaria de Cloudflare, que se renueva a las 00:00 UTC), el bot **no sube** el video:
   la ejecución queda en rojo y se reintenta después. Para subirlo igual, creá la variable
   `REQUIRE_IMAGES` con el valor `false`.
4. (Opcional) En la pestaña **Variables** de esa misma pantalla podés crear `YT_PRIVACY`
   (`private` para probar, `public` cuando tengas la auditoría), `GEMINI_MODEL`,
   `GROQ_MODEL` o `TTS_VOICE`. Si no las creás, se usan los valores por defecto
   (`YT_PRIVACY` por defecto es `public`).
5. **Settings → Actions → General → Workflow permissions**: elegí
   **Read and write permissions** y guardá (hace falta para actualizar `state.json`).

### 9. Probar en GitHub y activar el cron

1. Pestaña **Actions** → si te pide habilitar workflows, aceptá.
2. Elegí **Boca Shorts** → **Run workflow** → dejá tildado *Dry-run* → **Run**.
3. Cuando termine (✅), entrá a la ejecución y bajá el artefacto **short-N**: tiene el MP4
   y el JSON. Revisalo.
4. Hacé otra ejecución manual **destildando** *Dry-run* (con `YT_PRIVACY=private` si querés
   ir a lo seguro) y verificá que aparezca en YouTube Studio.
5. Listo: desde ahí sube solo un Short cada 8 horas. El cron se dispara cada hora (minuto 23)
   y un primer paso rápido (`scripts/toca_video.py`) mira en `state.json` cuándo fue la última
   subida: si no pasaron 8 horas termina en segundos; si pasaron, corre todo. Así, si GitHub
   saltea un disparo (pasa seguido), el de la hora siguiente lo cubre. Las ejecuciones
   programadas siempre suben (no son dry-run).
   Como respaldo, cron-job.org lanza el workflow cada hora por la API de GitHub
   (`programado=true`, pasa por el mismo control): ver la Parte 9 de la guía.
   Para pausarlo: **Actions → Boca Shorts → ⋯ → Disable workflow**.

> GitHub puede demorar los cron unos minutos, y en repos públicos desactiva los workflows
> programados tras 60 días sin actividad (te avisa por mail; se reactiva con un clic).

---

## Videos a pedido: tema o guion propio

Además del automático, podés pedir un video puntual cuando quieras. El automático
sigue igual, y estos videos **no corren su horario**.

**Desde GitHub:** Actions → **Boca Shorts** → **Run workflow**, y completá **uno** de
estos dos campos (no los dos):

- **Tema:** por ejemplo `Merentiel` o `el próximo partido`. El bot busca noticias de
  ese tema de los últimos 3 días y la IA arma el guion **solo con esas notas**, con las
  mismas reglas de siempre: no inventa, cuenta los rumores como rumores y pasa por la
  verificación. Si no encuentra notas sobre el tema, no hace el video y la ejecución
  queda en rojo con el aviso. Conviene escribir pocas palabras clave, como el apellido
  del jugador.
- **Guion:** pegás tu texto y se lee **tal cual**. La IA solo arma el título, la
  descripción, los tags y las escenas para las imágenes. Entre 30 y 150 palabras, sin
  links. Lo que dice el guion queda bajo tu responsabilidad, porque no se verifica
  contra noticias.

Con **Dry-run** tildado lo ves en el artefacto antes de subirlo. Si dejás los dos
campos vacíos, funciona como una ejecución normal.

**Desde tu PC:**

```powershell
.venv\Scripts\python -m src.main --dry-run --tema "Merentiel"
```

```powershell
.venv\Scripts\python -m src.main --dry-run --guion-archivo mi_guion.txt
```

Sacá `--dry-run` para subirlo de verdad.

## Cómo funciona por dentro

**Fotos reales de jugadores (Wikimedia Commons):** cuando una escena habla de un jugador,
técnico o dirigente puntual, el bot busca su foto principal de Wikipedia y la usa solo si
está en Wikimedia Commons con licencia libre (dominio público, CC0, CC BY o CC BY-SA) y con
autor conocido. Como mucho 2 escenas por video. El crédito (autor, licencia y link) va en
la descripción y, chiquito, arriba de la foto. Si no hay foto libre, esa escena usa la
imagen IA de siempre. Nunca se usan fotos de agencias, diarios ni capturas de TV.

- **Noticias**: si un feed falla, se sigue con los demás. TyC Sports no publica RSS propio,
  así que se lee a través de Google News (`site:tycsports.com`). Se descartan notas repetidas
  entre medios (títulos parecidos) y las ya usadas (`state.json`, que se guarda solo
  después de una subida exitosa y recuerda 14 días).
  De las notas con link directo al medio se lee el comienzo del texto, para que el guion
  dé los datos concretos (nombres, torneos, cifras). Las que llegan por Google News solo
  traen el título: si el título es un gancho sin respuesta, la IA no las usa.
- **Guion**: la IA recibe hasta 15 notas y elige 2-3. El prompt le prohíbe inventar datos o
  citas, la obliga a marcar los rumores y a no copiar texto. El programa **valida** el JSON:
  título < 70 caracteres, 100-150 palabras, cierre con invitación a suscribirse, sin links ni
  hashtags, y que **no copie 8 palabras seguidas** de ninguna nota. Si algo falla, le explica
  el error al modelo y reintenta (3 veces con espera creciente); después pasa a Groq.
  Además del esquema pedido (`title`, `description`, `tags`, `script`) se pide `sources`
  (qué notas usó) para poner en la descripción **solo** los links reales de esas notas.
- **Variedad**: para que los Shorts no salgan todos iguales (YouTube penaliza el contenido
  repetitivo), cada video elige al azar un **formato** (resumen, a fondo, 3 cosas que tenés
  que saber, último momento, ¿vos qué opinás?) y un **tipo de gancho** (pregunta, dato fuerte,
  contraste, llamado de atención, número, "si te perdiste"). No repite el formato de los
  últimos 2 videos ni el gancho de los últimos 3, y le pasa a la IA las primeras frases
  recientes para que no las imite. El rótulo, los colores y el tamaño de los subtítulos
  cambian según el formato. Para forzar uno al probar: `SHORT_FORMAT=a_fondo` y
  `SHORT_HOOK=dato` (los ids están en `src/styles.py`).
- **Voz**: edge-tts devuelve el momento de cada palabra. Si la locución dura más de 58 s,
  se regenera un poco más rápida.
- **Imágenes**: la IA del guion divide el texto en 4 a 7 escenas y describe (en inglés) una
  imagen genérica para cada una, sin personas reales, escudos, logos ni texto. Cloudflare
  Workers AI (FLUX.1 schnell, plan gratis) las genera. Cada imagen tiene un movimiento de
  cámara distinto (zoom o paneo), las escenas largas cortan a un plano de detalle y los
  cambios llevan fundido con golpe de zoom. Si no hay clave o falla, esa escena usa el fondo
  animado.
- **Video**: fondo azul con una franja dorada ondulante cuando no hay imagen, todo generado
  por código (sin fotos de agencias ni escudos). Subtítulos de a 2 o 3 palabras (según el formato) con la palabra
  actual resaltada (`WORDS_PER_CAPTION=1` para que sea estrictamente de a una). Barra de progreso abajo.
- **Validación**: antes de subir se comprueba con ffprobe que dure < 60 s, sea 1080x1920 y
  tenga audio. Si algo falla, el job termina en rojo con un mensaje claro y **no sube nada**.
- **YouTube**: título con `#Shorts`, categoría Deportes (17), idioma `es`, no apto para niños,
  y `containsSyntheticMedia=true` porque la voz es sintética. La cuota gratuita de la API
  (10.000 unidades diarias) alcanza de sobra para 3 subidas por día.

## Problemas comunes

| Mensaje | Qué hacer |
|---|---|
| `No hay noticias nuevas` | Normal. Para probar: `--hours 24 --ignore-state` |
| `Gemini 429` | Límite gratuito alcanzado: pasa solo a Groq. Revisá los límites (paso 3) |
| `Gemini 404` / `model not found` | El modelo fue dado de baja: cambiá `GEMINI_MODEL` |
| `invalid_grant` al subir | El refresh token venció o se revocó: repetí el paso 6 (y publicá la app, paso 5.3) |
| `quotaExceeded` | Cuota diaria de YouTube agotada; se resetea a medianoche hora del Pacífico |
| Videos quedan privados | Falta la auditoría (paso 7) |
| `git push` falla en Actions | Activá *Read and write permissions* (paso 8.5) |
