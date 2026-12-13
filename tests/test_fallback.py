"""
Prueba que, si Gemini falla, el sistema pasa solo a Groq.

No necesita claves ni internet: simula las respuestas.
Correr con:  python -m tests.test_fallback
"""
import json
from types import SimpleNamespace

from google.genai import errors

from src import script_gen
from src.llm import GeminiProvider, ProviderError
from src.news import NewsItem
from src.utils import setup_logging

ITEMS = [
    NewsItem("1", "Boca se consagró campeón del Clausura femenino ante Talleres",
             "El equipo empató en el final y se quedó con el título.", "https://x/1",
             "ESPN", "2026-12-12T03:00:00+00:00"),
    NewsItem("2", "Se habla de una posible salida de un delantero de Boca en 2027",
             "", "https://x/2", "Olé", "2026-12-12T02:00:00+00:00"),
]

GOOD_SCRIPT = (
    "¿Te enteraste de lo que pasó anoche? Las chicas de Boca volvieron a dar la vuelta. "
    "El equipo femenino rescató un empate agónico contra Talleres y con ese resultado se "
    "quedó con el Clausura, otro título para las vitrinas del club. Un festejo enorme para "
    "un plantel que viene peleando arriba hace rato y que demostró carácter hasta el último "
    "minuto. Y ojo con el mercado, porque hay movimientos que pueden cambiar el ataque. "
    "Según versiones que circulan, un delantero xeneize podría irse del club el año que viene. "
    "Por ahora es solo un rumor y no hay nada confirmado, así que habrá que esperar a ver qué "
    "decide la dirigencia y qué dice el propio jugador cuando termine el año. Mientras tanto, "
    "a disfrutar de esta copa que tanto se merecían. Suscribite al canal para no perderte "
    "ninguna novedad de Boca."
)
GOOD_JSON = json.dumps({"title": "Las chicas de Boca campeonas y un rumor de salida",
                        "description": "Resumen de las noticias de Boca.",
                        "tags": ["Boca", "fútbol femenino"], "script": GOOD_SCRIPT,
                        "sources": [1, 2],
                        "scenes": [
                            {"start_words": "¿Te enteraste de lo",
                             "image_prompt": "Female football players celebrating a title under confetti at night"},
                            {"start_words": "Un festejo enorme para",
                             "image_prompt": "Golden trophy on a podium with stadium lights behind"},
                            {"start_words": "Y ojo con el",
                             "image_prompt": "A contract and a football on an office desk, moody light"},
                            {"start_words": "Mientras tanto, a disfrutar",
                             "image_prompt": "Crowded stands at night with blue and gold flares"}]})


class FakeGroq:
    name = "groq"
    calls = 0

    def complete_json(self, system, user):
        if system == script_gen.VERIFY_PROMPT:
            return '{"problems": []}'
        FakeGroq.calls += 1
        return GOOD_JSON


def _gemini_that_raises(exc):
    """GeminiProvider REAL, pero con un cliente falso que lanza `exc`."""
    g = GeminiProvider.__new__(GeminiProvider)
    g.model = "gemini-test"

    def boom(**kwargs):
        raise exc
    g.client = SimpleNamespace(models=SimpleNamespace(generate_content=boom))
    return g


class GeminiBadJSON:
    name = "gemini"
    calls = 0

    def complete_json(self, system, user):
        GeminiBadJSON.calls += 1
        return "esto no es JSON {"


def test_429_falls_back_to_groq(monkeypatch=None):
    script_gen.time.sleep = lambda s: None  # no esperar en la prueba
    FakeGroq.calls = 0
    err = errors.ClientError(429, {"error": {"code": 429, "message": "Resource exhausted",
                                             "status": "RESOURCE_EXHAUSTED"}})
    result = script_gen.generate_script(ITEMS, [_gemini_that_raises(err), FakeGroq()])
    assert result["provider"] == "groq", result
    assert FakeGroq.calls == 1
    print("OK: 429 de Gemini -> 3 reintentos -> Groq")


def test_invalid_json_falls_back_to_groq():
    script_gen.time.sleep = lambda s: None
    GeminiBadJSON.calls = 0
    result = script_gen.generate_script(ITEMS, [GeminiBadJSON(), FakeGroq()])
    assert result["provider"] == "groq"
    assert GeminiBadJSON.calls == script_gen.ATTEMPTS_PER_PROVIDER
    print("OK: JSON inválido de Gemini -> reintentos -> Groq")


def test_bad_key_skips_retries():
    script_gen.time.sleep = lambda s: None
    err = errors.ClientError(400, {"error": {"code": 400, "message": "API key not valid",
                                             "status": "INVALID_ARGUMENT"}})
    result = script_gen.generate_script(ITEMS, [_gemini_that_raises(err), FakeGroq()])
    assert result["provider"] == "groq"
    print("OK: clave inválida de Gemini -> directo a Groq sin reintentar")


def test_all_fail_raises():
    script_gen.time.sleep = lambda s: None
    try:
        script_gen.generate_script(ITEMS, [GeminiBadJSON()])
    except script_gen.PipelineError:
        print("OK: si fallan todos, el pipeline corta con error claro")
    else:
        raise AssertionError("debería haber fallado")


def test_validation_rejects_copy():
    data = json.loads(GOOD_JSON)
    data["script"] = GOOD_SCRIPT.replace(
        "El equipo femenino rescató un empate agónico contra Talleres",
        "Boca se consagró campeón del Clausura femenino ante Talleres. El equipo empató en el final")
    try:
        script_gen.validate(data, ITEMS)
    except script_gen.InvalidScript as e:
        assert "copia" in str(e), e
        print(f"OK: detecta copia textual ({e})")
    else:
        raise AssertionError("debería detectar la copia")


def test_validation_rejects_names_in_image():
    data = json.loads(GOOD_JSON)
    data["scenes"][0]["image_prompt"] = "Boca Juniors players celebrating at La Bombonera"
    try:
        script_gen.validate(data, ITEMS)
    except script_gen.InvalidScript as e:
        print(f"OK: rechaza nombres reales en las imágenes ({e})")
    else:
        raise AssertionError("debería detectar la copia")


class StrictChecker:
    """Escribe un guion; el verificador lo rechaza la primera vez y lo aprueba después."""
    name = "gemini"

    def __init__(self):
        self.writes = 0
        self.checks = 0
        self.prompts = []

    def complete_json(self, system, user):
        if system == script_gen.VERIFY_PROMPT:
            self.checks += 1
            if self.checks == 1:
                return json.dumps({"problems": [{"frase": "podría irse",
                                                 "problema": "ejemplo de error"}]})
            return '{"problems": []}'
        self.writes += 1
        self.prompts.append(user)
        return GOOD_JSON


def test_fact_check_forces_rewrite():
    script_gen.time.sleep = lambda s: None
    p = StrictChecker()
    result = script_gen.generate_script(ITEMS, [p])
    assert result["provider"] == "gemini"
    assert p.writes == 2 and p.checks == 2, (p.writes, p.checks)
    assert "ejemplo de error" in p.prompts[1]
    print("OK: si la verificación encuentra un error, el guion se rehace con esa corrección")


class BrokenChecker(StrictChecker):
    def complete_json(self, system, user):
        if system == script_gen.VERIFY_PROMPT:
            raise ProviderError("429 en la verificación", retryable=True)
        return GOOD_JSON


def test_fact_check_failure_does_not_block():
    result = script_gen.generate_script(ITEMS, [BrokenChecker()])
    assert result["provider"] == "gemini"
    print("OK: si la verificación no responde, el guion se acepta igual (con aviso)")


HISTORY = [{"ts": "2026-12-12T08:00:00+00:00", "title": "Boca campeón en el femenino",
            "script": "Las chicas de Boca empataron con Talleres y se quedaron con el Clausura.",
            "topics": ["Boca se consagró campeón del Clausura femenino ante Talleres"]}]


class Recorder:
    """Guarda lo que recibe y responde siempre lo mismo."""
    name = "gemini"

    def __init__(self, answer):
        self.answer = answer
        self.prompts = []
        self.verify_prompts = []

    def complete_json(self, system, user):
        if system == script_gen.VERIFY_PROMPT:
            self.verify_prompts.append(user)
            return '{"problems": []}'
        self.prompts.append(user)
        return self.answer


def test_history_reaches_writer_and_checker():
    p = Recorder(GOOD_JSON)
    script_gen.generate_script(ITEMS, [p], history=HISTORY)
    assert "LO QUE YA CONTAMOS" in p.prompts[0] and "se quedaron con el Clausura" in p.prompts[0]
    assert "VIDEOS ANTERIORES" in p.verify_prompts[0]
    print("OK: la IA y el verificador reciben lo que ya contamos en los últimos videos")


def test_skip_when_nothing_new():
    p = Recorder(json.dumps({"skip": True, "reason": "todo repetido"}))
    try:
        script_gen.generate_script(ITEMS, [p], history=HISTORY)
    except script_gen.NothingNew as e:
        print(f"OK: si todo es repetido y sin novedades, no se hace video ({e})")
    else:
        raise AssertionError("debería lanzar NothingNew")


class SkipThenWrite(Recorder):
    def complete_json(self, system, user):
        if system == script_gen.VERIFY_PROMPT:
            return '{"problems": []}'
        self.prompts.append(user)
        return json.dumps({"skip": True}) if len(self.prompts) == 1 else GOOD_JSON


def test_skip_not_allowed_without_history():
    script_gen.time.sleep = lambda s: None
    p = SkipThenWrite(None)
    result = script_gen.generate_script(ITEMS, [p], history=[])
    assert result["provider"] == "gemini" and len(p.prompts) == 2
    print("OK: sin videos anteriores no puede saltear: se le pide el guion de nuevo")


def test_recent_history_from_old_state():
    from datetime import datetime, timedelta, timezone
    from src import news
    now = datetime.now(timezone.utc)
    state = {"used": [
        {"id": "a", "title": "Nota A", "ts": (now - timedelta(hours=5)).isoformat(), "video": "v1"},
        {"id": "b", "title": "Nota B", "ts": (now - timedelta(hours=5)).isoformat(), "video": "v1"},
        {"id": "c", "title": "Vista sin video", "ts": now.isoformat(), "video": None},
        {"id": "d", "title": "Muy vieja", "ts": (now - timedelta(days=5)).isoformat(), "video": "v0"}],
        "recent_videos": [{"ts": (now - timedelta(hours=1)).isoformat(), "video": "v2",
                           "title": "T", "script": "Guion v2", "topics": ["Nota C"]}]}
    h = news.recent_history(state)
    assert [v["video"] for v in h] == ["v1", "v2"], h
    assert h[0]["topics"] == ["Nota A", "Nota B"] and h[1]["script"] == "Guion v2"
    print("OK: la memoria toma los videos de las últimas 72 h (también los de antes del cambio)")


def test_image_quota_stops_early():
    from pathlib import Path
    from src import images

    class NoQuota(images.ImageProvider):
        calls = 0

        def generate(self, prompt, out_path):
            NoQuota.calls += 1
            raise images.QuotaExceeded("cuota agotada (prueba)")

    scenes = [{"image_prompt": f"scene {n}"} for n in range(5)]
    paths = images.generate_scene_images(scenes, Path("."), "x", provider=NoQuota())
    assert paths == [None] * 5 and NoQuota.calls == 1, (paths, NoQuota.calls)
    print("OK: con la cuota de imágenes agotada deja de pedir y no reintenta")


class OwnScriptAI:
    """Simula la IA cuando el guion lo escribiste vos: devuelve título y escenas."""
    name = "gemini"
    seen = []

    def complete_json(self, system, user):
        OwnScriptAI.seen.append((system, user))
        return json.dumps({"title": "Mi guion sobre Boca", "description": "Un resumen.",
                           "tags": ["Boca"], "scenes": json.loads(GOOD_JSON)["scenes"]})


def test_own_script_kept_as_is():
    mine = "  Hola   hinchas.\n" + " ".join(["Boca"] * 40) + " suscribite."
    r = script_gen.complete_own_script(mine, providers=[OwnScriptAI()])
    assert r["script"] == " ".join(mine.split()), r["script"]
    assert r["used_items"] == [] and r["title"] == "Mi guion sobre Boca"
    assert OwnScriptAI.seen[-1][0] == script_gen.OWN_SCRIPT_PROMPT
    from src import youtube
    meta = youtube.build_metadata(r)
    assert "Fuentes" not in meta["description"], meta["description"]
    print("OK: el guion propio se usa tal cual y la descripción no inventa fuentes")


def test_own_script_length_limits():
    from src.utils import PipelineError
    for text in ("muy corto", " ".join(["palabra"] * 200), " ".join(["x"] * 40) + " https://a.b"):
        try:
            script_gen.complete_own_script(text, providers=[OwnScriptAI()])
        except PipelineError:
            continue
        raise AssertionError(f"debía rechazar: {text[:30]}")
    print("OK: rechaza guiones propios muy cortos, muy largos o con links")


class NoTopicAI:
    name = "gemini"
    prompts = []

    def complete_json(self, system, user):
        NoTopicAI.prompts.append(user)
        return '{"no_topic": true}'


def test_topic_without_matching_news():
    try:
        script_gen.generate_script(ITEMS, providers=[NoTopicAI()], topic="el estadio nuevo")
    except script_gen.NoTopicNews:
        assert "TEMA PEDIDO" in NoTopicAI.prompts[-1] and "el estadio nuevo" in NoTopicAI.prompts[-1]
        print("OK: si ninguna nota trata el tema pedido, no inventa y avisa")
        return
    raise AssertionError("debía lanzar NoTopicNews")


def test_manual_videos_do_not_move_schedule():
    import importlib.util
    from datetime import datetime, timedelta, timezone
    spec = importlib.util.spec_from_file_location("toca", "scripts/toca_video.py")
    toca = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(toca)
    now = datetime.now(timezone.utc)
    old, recent = (now - timedelta(hours=9)).isoformat(), (now - timedelta(hours=1)).isoformat()
    state = {"used": [{"id": "a", "title": "t", "ts": old, "video": "AUTO"},
                      {"id": "b", "title": "t", "ts": recent, "video": "MAN", "manual": True}],
             "recent_styles": [{"ts": recent, "manual": True}],
             "recent_videos": [{"ts": recent, "video": "MAN", "manual": True}]}
    assert toca.ultima_subida(state).isoformat() == old
    print("OK: los videos pedidos a mano no corren el horario del automático")


def test_second_image_account_after_quota():
    from pathlib import Path
    from src import images

    class Acc(images.ImageProvider):
        def __init__(self, name, quota):
            self.name, self.quota, self.calls = name, quota, 0

        def generate(self, prompt, out_path):
            self.calls += 1
            if self.calls > self.quota:
                raise images.QuotaExceeded("sin cuota (prueba)")
            return out_path

    a, b = Acc("cuenta 1", 2), Acc("cuenta 2", 2)
    scenes = [{"image_prompt": f"scene {n}"} for n in range(6)]
    paths = images.generate_scene_images(scenes, Path("."), "x",
                                         provider=images.QuotaFallbackProvider([a, b]))
    assert [p is not None for p in paths] == [True, True, True, True, False, False], paths
    assert a.calls == 3 and b.calls == 3, (a.calls, b.calls)
    print("OK: al quedarse sin cuota la cuenta 1, sigue con la cuenta 2")


def test_photos_rules():
    from pathlib import Path
    from src import photos, youtube
    assert photos.is_free_license("CC BY-SA 4.0") and photos.is_free_license("CC0")
    assert photos.is_free_license("Public domain")
    assert not photos.is_free_license("CC BY-NC-SA 2.0") and not photos.is_free_license("Fair use")
    # la IA marca la persona; "null" o vacío no cuentan
    sc = script_gen._validate_scenes([
        {"start_words": "a", "image_prompt": "A football midfielder on the pitch", "person": "Leandro Paredes"},
        {"start_words": "b", "image_prompt": "Crowded stands at night with flares", "person": "null"},
        {"start_words": "c", "image_prompt": "Empty stadium at dusk, golden light", "person": None}], "a b c")
    assert [x["person"] for x in sc] == ["Leandro Paredes", None, None], sc
    # como mucho 2 escenas con foto, y la misma persona se busca una sola vez
    calls = []
    real = photos.find_photo
    photos.find_photo = lambda person, out: calls.append(person) or photos.Photo(
        out, person, "Autor", "CC BY 4.0", f"https://commons/{person}")
    try:
        found = photos.fetch_scene_photos([{"person": "A B"}, {"person": "A B"}, {"person": None},
                                           {"person": "C D"}], Path("."), "x")
    finally:
        photos.find_photo = real
    assert sorted(found) == [0, 1] and calls == ["A B"], (found, calls)
    meta = youtube.build_metadata({"title": "t", "description": "d", "tags": [],
                                   "used_items": [], "photos": [found[0]]})
    assert "foto de Autor, CC BY 4.0" in meta["description"], meta["description"]
    print("OK: fotos solo con licencia libre, máximo 2 por video y con créditos en la descripción")


if __name__ == "__main__":
    setup_logging()
    assert isinstance(ProviderError("x"), Exception)
    test_429_falls_back_to_groq()
    test_invalid_json_falls_back_to_groq()
    test_bad_key_skips_retries()
    test_all_fail_raises()
    test_validation_rejects_copy()
    test_validation_rejects_names_in_image()
    test_fact_check_forces_rewrite()
    test_fact_check_failure_does_not_block()
    test_history_reaches_writer_and_checker()
    test_skip_when_nothing_new()
    test_skip_not_allowed_without_history()
    test_recent_history_from_old_state()
    test_image_quota_stops_early()
    test_own_script_kept_as_is()
    test_own_script_length_limits()
    test_topic_without_matching_news()
    test_manual_videos_do_not_move_schedule()
    test_second_image_account_after_quota()
    test_photos_rules()
    print("\nTodas las pruebas de respaldo pasaron.")
