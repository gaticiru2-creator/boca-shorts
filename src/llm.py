"""
Proveedores de IA para generar texto.

Cada proveedor es una clase con un método `complete_json(system, user)` que
devuelve el texto (se espera JSON) que respondió el modelo. Para agregar otro
proveedor en el futuro (OpenRouter, Mistral, etc.) alcanza con crear otra
clase igual y sumarla en `get_providers()`.
"""
from . import config
from .utils import log


class ProviderError(Exception):
    """El proveedor falló. `retryable` indica si vale la pena reintentar."""

    def __init__(self, msg: str, retryable: bool = True):
        super().__init__(msg)
        self.retryable = retryable


class LLMProvider:
    name = "base"

    def complete_json(self, system: str, user: str) -> str:  # pragma: no cover
        raise NotImplementedError


# ----------------------------------------------------------------------------
# Google Gemini (principal)
# ----------------------------------------------------------------------------
class GeminiProvider(LLMProvider):
    name = "gemini"

    def __init__(self, api_key: str, model: str):
        from google import genai  # import acá para no exigirlo si no se usa
        self.client = genai.Client(api_key=api_key)
        self.model = model

    def complete_json(self, system: str, user: str) -> str:
        from google.genai import errors, types
        try:
            resp = self.client.models.generate_content(
                model=self.model,
                contents=user,
                config=types.GenerateContentConfig(
                    system_instruction=system,
                    response_mime_type="application/json",
                    temperature=0.8,
                ),
            )
        except errors.APIError as e:
            # 429 = límite gratuito alcanzado; 5xx = problema del servidor.
            # 400/403/404 (clave o modelo inválido) no se arreglan reintentando.
            code = getattr(e, "code", 0) or 0
            raise ProviderError(f"Gemini {code}: {e}",
                                retryable=code == 429 or code >= 500) from e
        except Exception as e:  # noqa: BLE001  (red caída, timeout, etc.)
            raise ProviderError(f"Gemini: {e}") from e
        if not resp.text:
            raise ProviderError("Gemini devolvió una respuesta vacía")
        return resp.text


# ----------------------------------------------------------------------------
# Groq (respaldo) - usa la API compatible con OpenAI
# ----------------------------------------------------------------------------
class GroqProvider(LLMProvider):
    name = "groq"

    def __init__(self, api_key: str, model: str):
        from openai import OpenAI
        self.client = OpenAI(api_key=api_key,
                             base_url="https://api.groq.com/openai/v1",
                             timeout=60, max_retries=0)
        self.model = model

    def complete_json(self, system: str, user: str) -> str:
        import openai
        try:
            resp = self.client.chat.completions.create(
                model=self.model,
                messages=[{"role": "system", "content": system},
                          {"role": "user", "content": user}],
                response_format={"type": "json_object"},
                temperature=0.8,
                max_completion_tokens=4000,
            )
        except openai.APIStatusError as e:
            raise ProviderError(f"Groq {e.status_code}: {e.message}",
                                retryable=e.status_code == 429 or e.status_code >= 500) from e
        except Exception as e:  # noqa: BLE001
            raise ProviderError(f"Groq: {e}") from e
        text = resp.choices[0].message.content
        if not text:
            raise ProviderError("Groq devolvió una respuesta vacía")
        return text


def get_providers() -> list[LLMProvider]:
    """Lista de proveedores en orden de preferencia (solo los que tienen clave)."""
    providers: list[LLMProvider] = []
    if config.GEMINI_API_KEY:
        providers.append(GeminiProvider(config.GEMINI_API_KEY, config.GEMINI_MODEL))
    else:
        log.warning("Falta GEMINI_API_KEY: no se usará Gemini")
    if config.GROQ_API_KEY:
        providers.append(GroqProvider(config.GROQ_API_KEY, config.GROQ_MODEL))
    else:
        log.warning("Falta GROQ_API_KEY: no habrá respaldo con Groq")
    return providers
