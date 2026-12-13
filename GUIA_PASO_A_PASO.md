# Guía paso a paso: dejar Boca Shorts funcionando solo

Tiempo total aproximado: **45 a 60 minutos** (más la espera de la auditoría de YouTube).
Andá tildando cada casilla a medida que avanzás.

> **Ya está hecho en tu PC** ✅
> - Python, ffmpeg y las librerías están instalados (carpeta `.venv`).
> - Las claves de Gemini y Groq están cargadas en `.env` y probadas.
> - El dry-run funciona y genera el video en `output/`.
>
> ✅ También: partes 1 a 4 (Google Cloud, credenciales y refresh token de prueba).
>
> Te falta: **Cloudflare** (parte 0, para las imágenes), la **auditoría** (parte 5) y **GitHub** (partes 6 a 8).

**Cómo abrir una terminal en la carpeta del proyecto:** abrí el Explorador de archivos,
entrá a `Descargas\boca-shorts`, hacé clic en la barra de direcciones (arriba), escribí
`powershell` y apretá Enter. Todos los comandos de esta guía se escriben ahí.

**Cómo editar el archivo `.env`:** en esa terminal escribí `notepad .env` y Enter.
Cambiás lo que haga falta, guardás con Ctrl+S y cerrás.

---

## Parte 0 — Cuenta gratis de Cloudflare para las imágenes IA (5 min)

Las imágenes de cada escena se generan con Cloudflare Workers AI (plan gratuito diario,
sin tarjeta). Si te salteás esta parte, el bot funciona igual pero con el fondo animado.

- [ ] 1. Entrá a https://dash.cloudflare.com/sign-up y creá la cuenta con tu mail
      (confirmá el mail que te mandan). Si te ofrece agregar un dominio o elegir un plan
      pago, salteá: no hace falta nada de eso.
- [ ] 2. **Account ID:** en el panel, menú izquierdo → **Compute** / **Workers & Pages**
      (o **AI** → **Workers AI**). Del lado derecho aparece **Account ID** con un botón para
      copiar. Otra forma: está en la dirección del navegador, es el código largo de letras y
      números justo después de `dash.cloudflare.com/`.
- [ ] 3. **API token:** arriba a la derecha, el ícono de tu perfil → **Profile** →
      **API Tokens** → **Create Token**.
- [ ] 4. Buscá la plantilla **Workers AI** → **Use template** → bajá y tocá
      **Continue to summary** → **Create Token**. (Tiene que tener permisos
      *Workers AI: Read* y *Workers AI: Edit*.)
- [ ] 5. Copiá el token (Cloudflare lo muestra **una sola vez**).
- [ ] 6. Pegá los dos datos en `api.txt` (y avisame) o directo en `.env`:
      ```
      CF_ACCOUNT_ID=el-account-id
      CF_API_TOKEN=el-token
      ```

## Parte 1 — Crear el proyecto en Google Cloud (5 min)

Usá **la misma cuenta de Google que es dueña del canal de YouTube** donde se van a subir
los Shorts. Si todavía no tenés canal, crealo antes en https://www.youtube.com
(foto de perfil → *Crear un canal*).

- [ ] 1. Entrá a https://console.cloud.google.com
- [ ] 2. Si es la primera vez, te pide aceptar las condiciones: elegí tu país, tildá la
      aceptación y tocá **Aceptar y continuar**. (No pide tarjeta: no actives la "prueba
      gratuita" si te la ofrece, no hace falta).
- [ ] 3. Arriba a la izquierda, al lado del logo de Google Cloud, hay un selector de
      proyectos (puede decir *"Selecciona un proyecto"*). Hacé clic.
- [ ] 4. En la ventana que se abre, tocá **Proyecto nuevo** (arriba a la derecha).
- [ ] 5. Nombre del proyecto: `boca-shorts`. Organización/Ubicación: dejalo como está.
      Tocá **Crear**.
- [ ] 6. Esperá unos segundos y volvé a abrir el selector de proyectos: elegí `boca-shorts`.
      Verificá que arriba diga **boca-shorts** antes de seguir.
- [ ] 7. Anotá el **número de proyecto** (lo vas a necesitar para la auditoría): en la página
      principal (*Panel* / *Dashboard*) aparece en la tarjeta *Información del proyecto*
      como "Número del proyecto".

## Parte 2 — Habilitar la YouTube Data API v3 (2 min)

- [ ] 1. Menú ☰ (arriba a la izquierda) → **APIs y servicios** → **Biblioteca**.
- [ ] 2. En el buscador escribí `YouTube Data API v3` y hacé clic en el resultado.
- [ ] 3. Tocá **Habilitar**. Te lleva a una página de la API: listo.

## Parte 3 — Pantalla de consentimiento OAuth y credenciales (10 min)

Esto le dice a Google "esta app va a pedir permiso para subir videos a mi canal".
Google renombró esta sección como **Google Auth Platform**; si ves nombres un poco
distintos, buscá los equivalentes.

### 3a. Configurar la app

- [ ] 1. Menú ☰ → **APIs y servicios** → **Pantalla de consentimiento de OAuth**
      (o **Google Auth Platform**).
- [ ] 2. Tocá **Comenzar** (*Get started*).
- [ ] 3. **Información de la app:**
      - Nombre de la app: `Boca Shorts`
      - Correo de asistencia del usuario: elegí tu mail.
      - **Siguiente**.
- [ ] 4. **Público** (*Audience*): elegí **Externo** (*External*) → **Siguiente**.
- [ ] 5. **Información de contacto:** poné tu mail → **Siguiente**.
- [ ] 6. Tildá que aceptás la política de datos de usuario → **Continuar** → **Crear**.

### 3b. Agregarte como usuario de prueba

- [ ] 7. En el menú de la izquierda de esa sección, entrá a **Público** (*Audience*).
- [ ] 8. Bajá hasta **Usuarios de prueba** → **Add users** → escribí tu mail (el del canal)
      → **Guardar**.

### 3c. Crear el "cliente" (las credenciales)

- [ ] 9. Menú de la izquierda → **Clientes** (*Clients*) → **Crear cliente**
      (*Create client*). (En la versión vieja: *Credenciales* → *Crear credenciales* →
      *ID de cliente de OAuth*).
- [ ] 10. Tipo de aplicación: **App de escritorio** (*Desktop app*).
      Nombre: `boca-shorts-pc`. Tocá **Crear**.
- [ ] 11. Aparece una ventana con el **ID de cliente** y el **Secreto del cliente**.
      Si el secreto no se ve, entrá al cliente recién creado y buscalo ahí
      (Google a veces lo muestra **una sola vez**: copialo ya).
- [ ] 12. Abrí `.env` (`notepad .env`) y pegá:
      ```
      YT_CLIENT_ID=lo-que-copiaste.apps.googleusercontent.com
      YT_CLIENT_SECRET=el-secreto
      ```
      Guardá y cerrá. Dejá `YT_PRIVACY=private` como está.

### 3d. Publicar la app: todavía NO

Para publicar la app (pasarla a *En producción*), Google exige una **página de inicio** y una
**política de privacidad** en internet. Ya están hechas (carpeta `docs/` del proyecto), pero
se publican con GitHub, así que este paso se hace en la **Parte 7b**. Mientras tanto la app
queda en modo *Prueba*, que alcanza para probar todo (el permiso dura 7 días).

## Parte 4 — Obtener el refresh token (3 min)

- [ ] 1. En la terminal del proyecto escribí:
      ```powershell
      .venv\Scripts\python auth_youtube.py
      ```
- [ ] 2. Se abre el navegador. Elegí **la cuenta dueña del canal**.
      Si tenés varios canales, te pregunta cuál: elegí el de los Shorts.
- [ ] 3. Vas a ver **"Google no verificó esta app"**. Es normal (la app es tuya).
      Tocá **Configuración avanzada** → **Ir a Boca Shorts (no seguro)**.
- [ ] 4. Tocá **Continuar** / **Permitir** para dar el permiso de subir videos.
- [ ] 5. El navegador dice *"The authentication flow has completed"*. Volvé a la terminal:
      aparece una línea larga entre dos filas de `=====`. Ese es tu **refresh token**.
- [ ] 6. Copialo (seleccioná el texto y clic derecho, o Ctrl+C) y pegalo en `.env`:
      ```
      YT_REFRESH_TOKEN=1//0g...el-token-completo
      ```
      Tratá este token como una contraseña: no lo compartas.

### Prueba de subida real (privada)

- [ ] 7. En la terminal:
      ```powershell
      .venv\Scripts\python -m src.main --hours 24 --ignore-state
      ```
      Tarda unos 3 minutos. Al final dice `Subido: https://youtube.com/shorts/...`.
- [ ] 8. Entrá a https://studio.youtube.com → **Contenido**: tiene que estar el Short,
      en **Privado**. Miralo. Podés borrarlo o publicarlo a mano.

> Si aparece `invalid_grant`: repetí esta parte 4. Si aparece `access_denied`: revisá que
> te hayas agregado como usuario de prueba (3b).
>
> Este token es "de prueba" y vence en 7 días. En la Parte 7b, después de publicar la app,
> repetís esta Parte 4 para sacar el definitivo.

## Parte 5 — Pedir la auditoría de YouTube (10 min + semanas de espera)

Mientras Google no audite tu proyecto, **todo lo que suba el bot queda privado**, aunque
pidas "public". El bot funciona igual; solo que vas a tener que publicar a mano.

- [ ] 1. Entrá a https://support.google.com/youtube/contact/yt_api_form
- [ ] 2. Elegí la opción de **auditoría** (*audit*) de un cliente de la API para quitar la
      restricción de videos privados.
- [ ] 3. Datos que te van a pedir, más o menos:
      - Tu nombre, mail y el **número de proyecto** de Google Cloud (Parte 1, paso 7).
      - El canal donde se suben los videos (link de tu canal).
      - Descripción del uso. Podés usar esto:
        > *Herramienta personal que sube automáticamente a mi propio canal hasta 3 YouTube
        > Shorts por día con resúmenes de noticias de Boca Juniors. Cada video cita las
        > fuentes originales en la descripción y declara que la voz es sintética
        > (containsSyntheticMedia). Solo usa el scope youtube.upload, únicamente sobre mi
        > canal; no tiene otros usuarios ni guarda datos de terceros.*
- [ ] 4. Enviá el formulario. La respuesta llega por mail; puede tardar varias semanas y a
      veces piden más información o un video mostrando el uso.

Políticas que revisan: https://developers.google.com/youtube/terms/developer-policies

## Parte 6 — Subir el proyecto a GitHub (10 min)

- [ ] 1. Si no tenés cuenta, creala gratis en https://github.com/signup
- [ ] 2. Entrá a https://github.com/new
      - Repository name: `boca-shorts`
      - Elegí **Public**. Es necesario para publicar gratis las páginas que pide Google
        (GitHub Pages), y además los minutos de Actions son ilimitados.
        **Tus claves no quedan expuestas:** `.env` y `api.txt` no se suben, y los Secrets
        no los puede ver nadie. Lo único visible es el código y la lista de noticias usadas.
      - **No** tildes "Add a README" ni nada más.
      - Tocá **Create repository**.
- [ ] 3. GitHub te muestra una dirección como `https://github.com/TU_USUARIO/boca-shorts.git`.
      Copiala.
- [ ] 4. En la terminal del proyecto, escribí estos comandos **uno por uno**
      (reemplazá la dirección por la tuya en el último `remote add`):
      ```powershell
      git init
      ```
      ```powershell
      git add .
      ```
      ```powershell
      git status
      ```
      **Revisá la lista que muestra `git status`:** NO tienen que aparecer `.env` ni
      `api.txt` (están excluidos a propósito). Si aparecen, pará y avisame.
      ```powershell
      git commit -m "Boca Shorts"
      ```
      ```powershell
      git branch -M main
      ```
      ```powershell
      git remote add origin https://github.com/TU_USUARIO/boca-shorts.git
      ```
      ```powershell
      git push -u origin main
      ```
      La primera vez se abre una ventana para iniciar sesión en GitHub: aceptá
      (**Sign in with your browser**).
      Si `git commit` se queja de que no sabe quién sos, corré antes:
      `git config --global user.name "Tu Nombre"` y
      `git config --global user.email "tu-mail"`.
- [ ] 5. Recargá la página del repo en GitHub: tienen que verse las carpetas `src`,
      `.github`, etc.

## Parte 7 — Cargar los Secrets y la configuración en GitHub (5 min)

Los Secrets son las claves, guardadas de forma segura (nadie las puede leer, ni vos
después de cargarlas).

- [ ] 1. En tu repo: **Settings** (pestaña de arriba, con el engranaje) →
      en el menú izquierdo **Secrets and variables** → **Actions**.
- [ ] 2. En la pestaña **Secrets**, tocá **New repository secret** y creá estos 7,
      uno por vez. El *Name* tiene que ser exactamente así; el *Secret* es el valor que
      está en tu `.env` (sin el nombre y sin el `=`):

      | Name | Valor |
      |---|---|
      | `GEMINI_API_KEY` | la de Gemini |
      | `GROQ_API_KEY` | la de Groq |
      | `YT_CLIENT_ID` | el ID de cliente |
      | `YT_CLIENT_SECRET` | el secreto del cliente |
      | `YT_REFRESH_TOKEN` | el refresh token |
      | `CF_ACCOUNT_ID` | el Account ID de Cloudflare |
      | `CF_API_TOKEN` | el token de Cloudflare |
      | `CF_ACCOUNT_ID_2` | (opcional) el Account ID de tu segunda cuenta de Cloudflare |
      | `CF_API_TOKEN_2` | (opcional) el token de esa segunda cuenta |

      Cuidado con espacios o saltos de línea al pegar.
- [ ] 3. Pasá a la pestaña **Variables** → **New repository variable**:
      - Name: `YT_PRIVACY` — Value: `private`
      (Cuando te aprueben la auditoría, la cambiás a `public`.)
- [ ] 4. Menú izquierdo → **Actions** → **General** → bajá hasta **Workflow permissions** →
      elegí **Read and write permissions** → **Save**.
      (Sin esto el bot no puede guardar qué noticias ya usó y repetiría videos.)

## Parte 7b — Publicar las páginas y pasar la app a producción (10 min)

Así el permiso de YouTube deja de vencer a los 7 días.

### Publicar la página de inicio y la política de privacidad

- [ ] 1. En tu repo de GitHub: **Settings** → menú izquierdo **Pages**.
- [ ] 2. En *Build and deployment* → *Source*: **Deploy from a branch**.
      *Branch*: elegí **main** y, al lado, la carpeta **/docs** → **Save**.
- [ ] 3. Esperá 1 o 2 minutos y recargá esa página: arriba aparece
      *"Your site is live at https://TU_USUARIO.github.io/boca-shorts/"*.
      Abrí ese link: tiene que verse la página azul de Boca Shorts.
      Tus dos direcciones son:
      - Página de inicio: `https://TU_USUARIO.github.io/boca-shorts/`
      - Política de privacidad: `https://TU_USUARIO.github.io/boca-shorts/privacy.html`

### Cargarlas en Google y publicar la app

- [ ] 4. En https://console.cloud.google.com (proyecto `boca-shorts`) → Menú ☰ →
      **APIs y servicios** → **Pantalla de consentimiento de OAuth** →
      menú izquierdo **Desarrollo de la marca** (*Branding*).
- [ ] 5. Completá:
      - *Página principal de la aplicación*: tu página de inicio.
      - *Vínculo a la Política de Privacidad*: tu política de privacidad.
      - *Dominios autorizados* → **Agregar dominio** → `TU_USUARIO.github.io`
        (solo eso, sin `https://` ni `/boca-shorts`).
      - **No subas un logo:** con logo, Google exige una verificación que tarda semanas.
      - Tocá **Guardar**.
- [ ] 6. Menú izquierdo **Público** (*Audience*) → **Publicar app** → **Confirmar**.
      Tiene que quedar **En producción**.

### Sacar el token definitivo

- [ ] 7. Repetí la **Parte 4, pasos 1 a 6** (`.venv\Scripts\python auth_youtube.py`) y
      pegá el token nuevo en `.env`.
- [ ] 8. En GitHub: **Settings → Secrets and variables → Actions** → en el secret
      `YT_REFRESH_TOKEN` tocá el lápiz (✏️ *Update*) y pegá el token nuevo → **Update secret**.

## Parte 8 — Probar en GitHub y dejarlo andando (10 min)

- [ ] 1. Pestaña **Actions** del repo. Si dice que los workflows están deshabilitados,
      tocá **I understand my workflows, go ahead and enable them**.
- [ ] 2. A la izquierda elegí **Boca Shorts** → a la derecha **Run workflow** →
      dejá tildado **Dry-run** → botón verde **Run workflow**.
- [ ] 3. Recargá: aparece una ejecución con un círculo amarillo. Tarda ~5 minutos.
      Tiene que terminar con ✅ verde.
      - Si sale ❌ rojo: entrá, abrí el paso que falló y leé las últimas líneas
        (el error está explicado en castellano). Si no lo entendés, copiámelo.
- [ ] 4. Entrá a la ejecución → abajo, en **Artifacts**, descargá `short-1` (un .zip).
      Adentro está el MP4 y el JSON con el guion. Miralo.
- [ ] 5. Ahora una prueba real: **Run workflow** otra vez, pero **destildá Dry-run**.
      Cuando termine, verificá en YouTube Studio que apareció el Short (en privado).
- [ ] 6. **Listo.** Desde ahora sube solo un Short cada 8 horas. El bot se fija cada hora
      si ya pasaron 8 horas desde la última subida; si no, termina en segundos (vas a ver
      muchas ejecuciones cortas en Actions, es normal). Si no hay noticias nuevas, no sube
      nada, termina en verde y vuelve a probar a la hora siguiente.

---

## Parte 9 — Disparador de respaldo con cron-job.org (15 min)

GitHub no garantiza su reloj (`schedule`): a veces se atrasa y a veces no dispara nunca.
Por eso un servicio gratuito, **cron-job.org**, le "toca el timbre" al workflow cada hora
a través de la API de GitHub. El bot sigue respetando las 8 horas entre videos: si no
toca, termina en segundos.

### 9.1 Crear un token de GitHub (solo para lanzar este workflow)

- [ ] 1. Entrá a https://github.com/settings/personal-access-tokens/new
      (es Settings → Developer settings → Personal access tokens → **Fine-grained tokens**).
- [ ] 2. **Token name:** `cron-job boca-shorts`.
- [ ] 3. **Expiration:** elegí la más larga que te deje (por ejemplo 1 año) y **anotá la
      fecha**: ese día hay que crear otro y reemplazarlo en cron-job.org.
- [ ] 4. **Repository access:** **Only select repositories** → elegí `boca-shorts`.
- [ ] 5. **Permissions** → **Repository permissions** → **Actions** → **Read and write**.
      No toques ningún otro permiso (Metadata: Read-only aparece solo, está bien).
- [ ] 6. **Generate token** y copialo (empieza con `github_pat_`). GitHub lo muestra una
      sola vez. **No lo pegues en el chat ni en ningún archivo del proyecto.**

### 9.2 Crear el cronjob

- [ ] 1. Creá una cuenta gratis en https://cron-job.org y entrá.
- [ ] 2. **Dashboard** → **Create cronjob**.
- [ ] 3. **Title:** `Boca Shorts`.
- [ ] 4. **URL:**
      ```
      https://api.github.com/repos/gaticiru2-creator/boca-shorts/actions/workflows/shorts.yml/dispatches
      ```
- [ ] 5. **Execution schedule:** cada hora, en el minuto **41** (en "Custom"/"Every hour",
      elegí minuto 41). El minuto no importa mucho; evitá el 0.
- [ ] 6. Pestaña **Advanced**:
      - **Request method:** `POST`
      - **Headers** (agregá estas 4, una por una):

        | Key | Value |
        |---|---|
        | `Authorization` | `Bearer ` + tu token (ej.: `Bearer github_pat_...`) |
        | `Accept` | `application/vnd.github+json` |
        | `X-GitHub-Api-Version` | `2022-11-28` |
        | `Content-Type` | `application/json` |

      - **Request body:**
        ```
        {"ref":"main","inputs":{"dry_run":"false","programado":"true"}}
        ```
- [ ] 7. Si hay una opción para que te avise por mail cuando falla, dejala activada.
- [ ] 8. **Create** (o **Save**).

### 9.3 Probarlo

- [ ] 1. En el cronjob, tocá **Test run** (o **Run now**). La respuesta correcta es
      **204** (sin contenido). Si sale 401 o 403, el token está mal copiado o le falta el
      permiso de Actions; si sale 404, revisá la URL; si sale 422, revisá el body.
- [ ] 2. Entrá a Actions en GitHub: tiene que aparecer una ejecución nueva de
      **Boca Shorts**. Si no pasaron 8 horas desde el último video, termina en segundos
      sin subir nada (es lo esperado).

> **Ojo:** cualquiera que tenga este token puede lanzar el workflow (no puede ver ni
> cambiar tu código ni tus Secrets). Si sospechás que se filtró, borralo en
> https://github.com/settings/personal-access-tokens y creá otro.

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

## Después

- **Cuando aprueben la auditoría:** Settings → Secrets and variables → Actions →
  Variables → editá `YT_PRIVACY` y poné `public`.
- **Pausar el bot:** Actions → Boca Shorts → botón **⋯** → **Disable workflow**
  (y en cron-job.org, desactivá el cronjob para que no dé errores).
- **Música de fondo:** poné MP3 libres de derechos (por ejemplo de la Biblioteca de audio
  de YouTube Studio) en `assets/music`, y subilos con:
  `git add assets/music` → `git commit -m "Música"` → `git push`.
- **Si un modelo de IA deja de existir:** creá una Variable `GEMINI_MODEL` o `GROQ_MODEL`
  con el nombre del modelo nuevo (no hace falta tocar código).
- **Límites gratuitos:** Gemini → https://aistudio.google.com/rate-limit ·
  Groq → https://console.groq.com/settings/limits
- **Borrá `api.txt`**: tus claves ya están en `.env` y en los Secrets.
