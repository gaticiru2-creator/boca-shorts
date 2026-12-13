"""
Paso 2: GUION.

`generate_script(news_items)` le pide a la IA un guion en JSON, lo valida y,
si algo sale mal, reintenta con backoff y pasa al proveedor de respaldo.
"""
import json
import re
import time
import random

from .llm import LLMProvider, ProviderError, get_providers
from . import styles
from .news import NewsItem, _normalize
from .utils import PipelineError, log

MAX_CANDIDATES = 15     # cuántas notas le mostramos a la IA para que elija
ATTEMPTS_PER_PROVIDER = 4
MIN_WORDS, MAX_WORDS = 100, 150  # pedimos 110-140; damos un margen al validar

SYSTEM_PROMPT = """\
Sos el guionista de un canal de YouTube Shorts de noticias de Boca Juniors.
Escribís en español rioplatense (voseo), con tono de hincha informado: \
cercano y con energía, pero serio con los datos.

REGLAS ESTRICTAS (no negociables):
1. Usá SOLO hechos que aparezcan en los titulares y resúmenes que te paso. \
No agregues resultados, fechas, cifras, nombres, lesiones ni contexto que no estén ahí.
2. No inventes citas ni pongas frases entre comillas atribuidas a nadie.
3. RUMORES: si el título o el resumen usan condicional o lenguaje de posibilidad \
("manejaría", "podría", "estaría", "sería", "interesa", "suena", "evalúa", "en carpeta"), \
es un rumor y así lo tenés que contar ("según versiones", "se habla de", "todavía no hay \
nada confirmado"). Nunca lo conviertas en un hecho ni le agregues certeza ("concreto", \
"confirmado", "ya está"). Si una nota dice que algo "sigue" o "no hay novedades", contalo \
igual, sin exagerar.
3b. No cambies el papel de nadie: quién quiere a quién, quién negocia, quién es el \
refuerzo y quién la alternativa, quién dijo qué. Si un título es ambiguo, quedate con lo \
que dice literalmente o no lo uses.
4. No copies frases textuales de las notas: contalo con tus palabras.
5. Nunca uses más de 3 noticias; cuántas y en qué orden lo dice el FORMATO que te indico \
al final del pedido. Elegí las más relevantes para el hincha. Si hay notas repetidas \
sobre el mismo tema, tomalas como una sola.
6. El guion se lee en voz alta: entre 110 y 140 palabras, sin emojis, sin hashtags, \
sin listas ni viñetas, sin acotaciones entre paréntesis.
7. La PRIMERA frase es un gancho corto, del TIPO que te indico al final del pedido.
8. La ÚLTIMA frase invita a suscribirse al canal (con la palabra "suscribite" o \
"suscribirte"), con una frase distinta cada vez.
9. Cada video tiene que sonar distinto a los anteriores: variá la estructura, las \
transiciones y las palabras, sin muletillas fijas.
10. TEMAS YA CONTADOS: si te paso "LO QUE YA CONTAMOS EN LOS ÚLTIMOS VIDEOS", no repitas \
esa información. Para cada nota fijate si su tema ya salió en esos videos:
   - Si no trae nada nuevo respecto de lo que ya contamos, NO la uses.
   - Si trae un dato nuevo, usala como ACTUALIZACIÓN: una o dos frases que lo presenten \
como novedad de algo que ya contamos ("hay novedades sobre...", "actualización de lo de...") \
y cuenten SOLO lo nuevo, sin repetir lo anterior. Va después de las noticias nuevas: no \
puede ser el gancho ni la noticia principal.
   - Excepción: si la novedad es CRUCIAL (se confirma o se cae un refuerzo o una salida, \
cambio de técnico, lesión grave, un resultado o un título, un fallecimiento, una sanción \
importante), puede ser la noticia principal, igual presentada como novedad de un tema ya \
conocido.
   - Priorizá siempre los temas que todavía no contamos.
   - Si TODAS las notas son temas ya contados sin ningún dato nuevo, no escribas guion: \
respondé solo {"skip": true, "reason": "explicación corta"}.
11. NOTICIAS CERRADAS, CON DATOS CONCRETOS: cada noticia que cuentes tiene que quedar \
completa. Decí QUIÉN (nombre y apellido), QUÉ pasó y CUÁL (qué torneo, qué club, qué \
partido, qué cifra, qué fecha) cuando la nota lo dice. Nunca dejes una intriga abierta: \
nada de "un refuerzo de jerarquía", "dos figuras de la Reserva", "un torneo de 2028", "un \
arquero juvenil" o "la condición que pone el club" sin decir cuál o quién. Muchos títulos \
son ganchos ("Quién es...", "Las dos figuras que...", "La condición para...", "Lo que \
dijo..."): si el título y el texto de la nota NO traen la respuesta, NO uses esa noticia. \
Es mejor contar menos noticias, bien contadas y completas, que muchas a medias.

IMÁGENES: dividí el guion en 4 a 7 escenas, una por cada frase o idea (cada escena dura 
unos 5 a 8 segundos, o sea entre 15 y 25 palabras del guion; la primera arranca con el gancho). Que las imágenes sean variadas 
entre sí (planos generales, detalles, tribunas, objetos) para que el video tenga ritmo.
Para cada escena escribí, EN INGLÉS, la descripción de una imagen que se va a generar con IA:
- Una escena genérica y evocadora del tema (por ejemplo: un arquero volando hacia la pelota \
en un estadio de noche; jugadoras festejando un título bajo papelitos; una oficina con un \
contrato y una pelota sobre el escritorio; tribunas repletas con bengalas).
- NUNCA nombres personas reales, clubes, marcas ni estadios por su nombre. Nada de caras \
reconocibles, escudos, logos, camisetas con sponsors ni texto.
- Para temas tristes (un fallecimiento), algo sobrio: unos guantes de arquero sobre el \
césped, un estadio vacío al atardecer.
- FOTO REAL: si una escena habla de UNA persona puntual del fútbol que aparece en las notas \
(un jugador, un técnico, un dirigente), poné su nombre y apellido completos en "person"; \
se va a buscar una foto real con licencia libre y, si no hay, se usa la imagen IA. Como \
mucho 2 escenas con "person"; en las demás poné null. Igual escribí el image_prompt \
genérico, sin nombres, por si no aparece la foto.

Respondé SOLO con un objeto JSON válido, sin texto antes ni después, con esta forma:
{
  "title": "título atractivo de menos de 70 caracteres, sin hashtags",
  "description": "2 o 3 oraciones que resuman el video",
  "tags": ["entre 5 y 12 etiquetas cortas"],
  "script": "el texto completo que va a leer el locutor",
  "sources": [números de las notas que usaste, por ejemplo 1, 4],
  "scenes": [
    {"start_words": "las primeras 4 palabras exactas del guion donde empieza la escena",
     "image_prompt": "English description of the image",
     "person": "Nombre Apellido o null"}
  ]
}
La primera escena empieza con las primeras palabras del guion."""

VERIFY_PROMPT = """\
Sos un verificador de datos de un canal de noticias. Te paso unas notas (títulos y \
resúmenes) y un guion escrito a partir de ellas. Tu trabajo es encontrar ERRORES DE \
CONTENIDO en el guion. Marcá solo estos problemas:
- un hecho, nombre, cifra, fecha o resultado que no está en ninguna nota;
- un rumor o posibilidad (condicional, "interesa", "en carpeta", "suena") contado como \
hecho seguro, o con más certeza de la que dice la nota;
- un papel cambiado (quién es el refuerzo y quién la alternativa, quién negocia, quién \
dijo qué, a quién se refiere cada dato);
- una cita entre comillas inventada;
- si te paso VIDEOS ANTERIORES: información que ya se contó ahí repetida como si fuera \
nueva, sin ningún dato nuevo que la justifique;
- una noticia contada a medias: el guion menciona a alguien o algo sin decir quién o cuál \
("un refuerzo de jerarquía", "dos juveniles", "un torneo", "la condición del club") y deja \
la intriga sin resolver. Marcalo siempre: si la nota trae el dato, decí cuál es; si no lo \
trae, decí que esa noticia hay que sacarla.
NO marques: el estilo, el gancho, preguntas al público, la invitación a suscribirse, \
frases de color genéricas ("la dirigencia se mueve", "un festejo enorme") ni \
reformulaciones que respetan el sentido.
Respondé SOLO con JSON: {"problems": [{"frase": "fragmento del guion", \
"problema": "qué está mal y qué dice realmente la nota"}]}. \
Si no hay errores, respondé {"problems": []}."""

# Pedido para cuando el guion lo escribiste vos (--guion): la IA no lo toca,
# solo arma título, descripción, tags y escenas.
OWN_SCRIPT_PROMPT = """\
Sos el editor de un canal de YouTube Shorts de noticias de Boca Juniors. Te paso un \
guion YA ESCRITO por el dueño del canal. NO lo cambies, no lo corrijas ni lo resumas: \
solo armá lo que falta para publicarlo, en español rioplatense.

IMÁGENES: dividí el guion en 3 a 7 escenas, una por cada frase o idea (cada escena dura \
unos 5 a 8 segundos; la primera arranca con las primeras palabras del guion). Para cada \
escena escribí, EN INGLÉS, la descripción de una imagen que se va a generar con IA: una \
escena genérica y evocadora del tema. NUNCA nombres personas reales, clubes, marcas ni \
estadios por su nombre. Nada de caras reconocibles, escudos, logos, camisetas con \
sponsors ni texto. Si una escena habla de UNA persona puntual del fútbol nombrada en el \
guion, poné su nombre y apellido completos en "person" (como mucho 2 escenas; si no, null): \
se va a buscar una foto real con licencia libre.

Respondé SOLO con un objeto JSON válido, sin texto antes ni después, con esta forma:
{
  "title": "título atractivo de menos de 70 caracteres, sin hashtags, fiel al guion",
  "description": "2 o 3 oraciones que resuman el video, sin agregar datos que no estén en el guion",
  "tags": ["entre 5 y 12 etiquetas cortas"],
  "scenes": [
    {"start_words": "las primeras 4 palabras exactas del guion donde empieza la escena",
     "image_prompt": "English description of the image",
     "person": "Nombre Apellido o null"}
  ]
}"""
OWN_MIN_WORDS = 30  # unos 12 segundos

# Palabras que no pueden aparecer en la descripción de una imagen.
# (Que diga "no logos" o "no text" está bien: el estilo fijo ya lo pide igual.)
BANNED_IN_IMAGE = ("boca", "juniors", "bombonera", "xeneize", "riquelme", "maradona")


def _history_text(history: list[dict] | None) -> str:
    """Lo que ya contamos en los últimos videos, para el prompt (o "" si no hay)."""
    if not history:
        return ""
    lines = ["LO QUE YA CONTAMOS EN LOS ÚLTIMOS VIDEOS (no lo repitas; ver regla 10):"]
    for v in history:
        when = v.get("ts", "")[:16].replace("T", " ")
        head = f"- Video del {when} UTC"
        if v.get("title"):
            head += f': "{v['title']}"'
        lines.append(head)
        if v.get("script"):
            lines.append(f"  Guion: {v['script']}")
        elif v.get("topics"):
            lines.append("  Notas que usó: " + " | ".join(v["topics"]))
    return "\n".join(lines)


def _build_user_prompt(items: list[NewsItem], style: dict | None = None,
                       history: list[dict] | None = None, topic: str | None = None) -> str:
    lines = ["Estas son las notas disponibles (más recientes primero):\n"]
    for n, it in enumerate(items, start=1):
        lines.append(f"[{n}] ({it.source}) {it.title}")
        if it.summary:
            lines.append(f"    Resumen: {it.summary}")
    if history:
        lines.append("\n" + _history_text(history))
    if style:
        lines.append("\n" + styles.style_prompt(style))
    if topic:
        lines.append(
            f"\nTEMA PEDIDO: este video es SOLO sobre «{topic}». Usá únicamente las notas "
            "que tratan ese tema (las demás ignoralas) y seguí respetando todas las reglas, "
            "en especial la de no inventar. Si ninguna nota trata ese tema, no escribas "
            'guion: respondé solo {"no_topic": true}.')
    lines.append("\nEscribí el guion siguiendo todas las reglas.")
    return "\n".join(lines)


# ----------------------------------------------------------------------------
# Validación
# ----------------------------------------------------------------------------
class InvalidScript(Exception):
    pass


class NothingNew(Exception):
    """La IA dijo que todas las notas son temas ya contados, sin novedades."""


class NoTopicNews(Exception):
    """Se pidió un tema y la IA dijo que ninguna nota trata ese tema."""


def _extract_json(text: str) -> dict:
    """Parsea el JSON; tolera que el modelo lo envuelva en ```json ... ```."""
    text = text.strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text)
    try:
        data = json.loads(text)
    except json.JSONDecodeError as e:
        raise InvalidScript(f"no es JSON válido ({e})") from e
    if not isinstance(data, dict):
        raise InvalidScript("el JSON no es un objeto")
    return data


def _copied_fragment(script: str, items: list[NewsItem], n: int = 10) -> str | None:
    """Busca si el guion copió 10+ palabras seguidas de alguna nota."""
    words = _normalize(script).split()
    script_ngrams = {" ".join(words[i:i + n]) for i in range(len(words) - n + 1)}
    for it in items:
        src = _normalize(f"{it.title} {it.summary}").split()
        for i in range(len(src) - n + 1):
            frag = " ".join(src[i:i + n])
            if frag in script_ngrams:
                return frag
    return None


def validate(data: dict, items: list[NewsItem]) -> dict:
    """Controla el esquema y las reglas. Devuelve el dict limpio o lanza InvalidScript."""
    for key, typ in (("title", str), ("description", str), ("tags", list),
                     ("script", str), ("sources", list)):
        if not isinstance(data.get(key), typ):
            raise InvalidScript(f"falta '{key}' o no es {typ.__name__}")

    title = data["title"].replace("#", "").strip()
    if not 5 <= len(title) < 70:
        raise InvalidScript(f"el título tiene {len(title)} caracteres (debe ser < 70)")

    script = re.sub(r"\s+", " ", data["script"]).strip()
    n_words = len(script.split())
    if not MIN_WORDS <= n_words <= MAX_WORDS:
        raise InvalidScript(f"el guion tiene {n_words} palabras (deben ser 110-140)")
    if "suscrib" not in script[-250:].lower():
        raise InvalidScript("el guion no cierra invitando a suscribirse")
    if re.search(r"[#*\[\]]|https?://", script):
        raise InvalidScript("el guion tiene hashtags, links o formato markdown")

    frag = _copied_fragment(script, items)
    if frag:
        raise InvalidScript(f"el guion copia texto literal de una nota: '{frag}'")

    try:
        sources = sorted({int(s) for s in data["sources"]})
    except (TypeError, ValueError) as e:
        raise InvalidScript("'sources' debe ser una lista de números") from e
    if not sources or not all(1 <= s <= len(items) for s in sources):
        raise InvalidScript("'sources' tiene números de notas que no existen")
    if len(sources) > 6:
        raise InvalidScript("'sources' tiene demasiadas notas")

    tags = [str(t).replace("#", "").strip() for t in data["tags"] if str(t).strip()]
    return {
        "title": title,
        "description": data["description"].strip(),
        "tags": tags[:15],
        "script": script,
        "sources": sources,
        "scenes": _validate_scenes(data.get("scenes"), script),
    }


def _validate_scenes(scenes, script: str, min_scenes: int = 3) -> list[dict]:
    """Controla las escenas de imagen: entre 3 (o min_scenes) y 8, con prompts limpios."""
    if not isinstance(scenes, list) or not min_scenes <= len(scenes) <= 8:
        raise InvalidScript(f"'scenes' debe ser una lista de {max(min_scenes, 3)} a 7 escenas")
    clean = []
    for s in scenes:
        if not isinstance(s, dict):
            raise InvalidScript("cada escena debe ser un objeto")
        prompt = str(s.get("image_prompt", "")).strip()
        start = str(s.get("start_words", "")).strip()
        if len(prompt) < 15:
            raise InvalidScript("una escena no tiene 'image_prompt'")
        bad = [w for w in BANNED_IN_IMAGE if re.search(rf"\b{w}\b", prompt.lower())]
        if bad:
            raise InvalidScript(f"un image_prompt menciona {bad}: describí una escena "
                                "genérica, sin nombres, logos ni texto")
        person = s.get("person")
        person = person.strip() if isinstance(person, str) else ""
        if person.lower() in ("null", "none", "") or not 4 <= len(person) <= 60:
            person = ""
        clean.append({"start_words": start, "image_prompt": prompt, "person": person or None})
    return clean


def check_facts(provider: LLMProvider, result: dict, items: list[NewsItem],
                history: list[dict] | None = None) -> None:
    """
    Segunda pasada: la IA compara el guion con las notas. Si encuentra errores
    lanza InvalidScript (y el guion se rehace). Si la verificación misma falla
    (límite de la API, respuesta rara), se avisa en el log y se sigue.
    """
    notes = "\n".join(f"[{n}] ({it.source}) {it.title}\n    Resumen: {it.summary or '-'}"
                      for n, it in enumerate(items, start=1))
    prompt = f"NOTAS:\n{notes}\n\nGUION:\n{result['script']}"
    if history:
        prompt = f"{prompt}\n\nVIDEOS ANTERIORES:\n{_history_text(history)}"
    try:
        data = _extract_json(provider.complete_json(VERIFY_PROMPT, prompt))
        problems = data["problems"]
        if not isinstance(problems, list):
            raise TypeError("'problems' no es una lista")
    except (ProviderError, InvalidScript, KeyError, TypeError) as e:
        log.warning("No se pudo verificar el guion con %s (%s); sigo sin verificar",
                    provider.name, e)
        return
    if problems:
        detail = "; ".join(f"\"{p.get('frase', '')}\": {p.get('problema', '')}"
                           if isinstance(p, dict) else str(p) for p in problems[:4])
        raise InvalidScript(f"la verificación encontró errores de contenido: {detail}")
    log.info("Verificación de datos OK (%s)", provider.name)


# ----------------------------------------------------------------------------
# Función principal
# ----------------------------------------------------------------------------
def generate_script(news_items: list[NewsItem],
                    providers: list[LLMProvider] | None = None,
                    style: dict | None = None,
                    history: list[dict] | None = None,
                    topic: str | None = None) -> dict:
    """
    Genera el guion a partir de las noticias.

    `style` (de styles.pick_style) indica formato y tipo de gancho; si no se pasa,
    se usa el pedido base sin indicaciones de formato.
    `history` (de news.recent_history) es lo que ya contamos en los últimos
    videos: la IA no lo repite y trata las novedades como actualización.
    Si todas las notas son temas ya contados sin nada nuevo, lanza NothingNew.
    `topic` (opcional): el video es solo sobre ese tema; si ninguna nota lo
    trata, lanza NoTopicNews.

    Devuelve: {title, description, tags, script, sources, provider, used_items}
    donde used_items son las NewsItem que la IA dijo haber usado.
    """
    items = news_items[:MAX_CANDIDATES]
    providers = get_providers() if providers is None else providers
    if not providers:
        raise PipelineError("No hay ningún proveedor de IA configurado "
                            "(cargá GEMINI_API_KEY y/o GROQ_API_KEY).")

    base_prompt = _build_user_prompt(items, style, history, topic)
    for provider in providers:
        prompt = base_prompt
        for attempt in range(1, ATTEMPTS_PER_PROVIDER + 1):
            log.info("Pidiendo guion a %s (intento %d/%d)",
                     provider.name, attempt, ATTEMPTS_PER_PROVIDER)
            try:
                raw = provider.complete_json(SYSTEM_PROMPT, prompt)
                data = _extract_json(raw)
                if topic and data.get("no_topic") is True:
                    raise NoTopicNews(topic)
                if data.get("skip") is True:
                    if not history:
                        raise InvalidScript("no hay videos anteriores, así que las notas "
                                            "son todas nuevas: escribí el guion")
                    raise NothingNew(str(data.get("reason") or "sin novedades"))
                result = validate(data, items)
                check_facts(provider, result, items, history)
            except ProviderError as e:
                log.warning("%s falló: %s", provider.name, e)
                if not e.retryable:
                    break  # clave/modelo inválido: no tiene sentido insistir
            except InvalidScript as e:
                log.warning("Respuesta de %s inválida: %s", provider.name, e)
                # Le contamos al modelo qué hizo mal para que lo corrija.
                prompt = (f"{base_prompt}\n\nATENCIÓN: tu respuesta anterior se rechazó "
                          f"porque {e}. Corregilo y respetá todas las reglas.")
            else:
                result["provider"] = provider.name
                result["used_items"] = [items[s - 1] for s in result["sources"]]
                log.info("Guion OK con %s: \"%s\" (%d palabras)", provider.name,
                         result["title"], len(result["script"].split()))
                return result
            if attempt < ATTEMPTS_PER_PROVIDER:
                wait = 3 * 2 ** (attempt - 1) + random.uniform(0, 1)
                log.info("Espero %.1f s antes de reintentar", wait)
                time.sleep(wait)
        log.warning("Paso al siguiente proveedor de IA")

    raise PipelineError("Ningún proveedor de IA pudo generar un guion válido. "
                        "Revisá las claves y los límites del plan gratuito.")


# ----------------------------------------------------------------------------
# Guion propio (--guion): el texto lo escribiste vos
# ----------------------------------------------------------------------------
def complete_own_script(text: str, providers: list[LLMProvider] | None = None) -> dict:
    """
    Usa tu guion TAL CUAL y le pide a la IA solo título, descripción, tags y
    escenas para las imágenes. No se verifica contra noticias: lo que dice el
    guion queda bajo tu responsabilidad.

    Devuelve el mismo formato que generate_script (sin notas: used_items = []).
    """
    script = re.sub(r"\s+", " ", text or "").strip()
    n_words = len(script.split())
    if n_words < OWN_MIN_WORDS:
        raise PipelineError(f"Tu guion tiene {n_words} palabras: escribí al menos "
                            f"{OWN_MIN_WORDS} (unos 12 segundos).")
    if n_words > MAX_WORDS:
        raise PipelineError(f"Tu guion tiene {n_words} palabras y el máximo es {MAX_WORDS} "
                            "(si no, el Short pasa de 60 segundos). Acortalo un poco.")
    if re.search(r"https?://|www\.", script):
        raise PipelineError("Sacá los links del guion: el locutor los leería letra por letra.")

    providers = get_providers() if providers is None else providers
    if not providers:
        raise PipelineError("No hay ningún proveedor de IA configurado "
                            "(cargá GEMINI_API_KEY y/o GROQ_API_KEY).")
    base_prompt = f"GUION:\n{script}"
    for provider in providers:
        prompt = base_prompt
        for attempt in range(1, ATTEMPTS_PER_PROVIDER + 1):
            log.info("Pidiendo título y escenas a %s (intento %d/%d)",
                     provider.name, attempt, ATTEMPTS_PER_PROVIDER)
            try:
                data = _extract_json(provider.complete_json(OWN_SCRIPT_PROMPT, prompt))
                for key, typ in (("title", str), ("description", str), ("tags", list)):
                    if not isinstance(data.get(key), typ):
                        raise InvalidScript(f"falta '{key}' o no es {typ.__name__}")
                title = data["title"].replace("#", "").strip()
                if not 5 <= len(title) < 70:
                    raise InvalidScript(f"el título tiene {len(title)} caracteres "
                                        "(debe ser < 70)")
                scenes = _validate_scenes(data.get("scenes"), script)
            except ProviderError as e:
                log.warning("%s falló: %s", provider.name, e)
                if not e.retryable:
                    break
            except InvalidScript as e:
                log.warning("Respuesta de %s inválida: %s", provider.name, e)
                prompt = (f"{base_prompt}\n\nATENCIÓN: tu respuesta anterior se rechazó "
                          f"porque {e}. Corregilo.")
            else:
                tags = [str(t).replace("#", "").strip() for t in data["tags"] if str(t).strip()]
                log.info("Guion propio listo con %s: \"%s\" (%d palabras)",
                         provider.name, title, n_words)
                return {"title": title, "description": data["description"].strip(),
                        "tags": tags[:15], "script": script, "sources": [],
                        "scenes": scenes, "provider": provider.name, "used_items": []}
            if attempt < ATTEMPTS_PER_PROVIDER:
                time.sleep(3 * 2 ** (attempt - 1) + random.uniform(0, 1))
        log.warning("Paso al siguiente proveedor de IA")
    raise PipelineError("Ningún proveedor de IA pudo armar el título y las escenas "
                        "de tu guion. Revisá las claves y los límites del plan gratuito.")
