"""Model providers for Cruxie, using only the standard library.

Every provider is one function `stream(cfg, system, messages)` that yields text pieces as they arrive. To add a
provider, write that function and add it to PROVIDERS. Nothing else in Crux knows which provider is in use.

`cfg` is the saved Cruxie setup: {"provider", "model", "api_key", "base_url"}.
"""

import json
import urllib.error
import urllib.request

TIMEOUT = 90
MAX_TOKENS = 1024


class LlmError(Exception):
    """A problem with the model or the connection, with a message written for the learner.

    `kind` says what went wrong, for the Settings check: key, access, model, quota, unreachable, timeout or other.
    """

    def __init__(self, message, kind="other"):
        super().__init__(message)
        self.kind = kind


def scrub(text, secret):
    """Remove a secret from text that may be shown or stored."""
    return text.replace(secret, "[key]") if secret else text


def _open(url, headers, payload, timeout=TIMEOUT):
    if not url.lower().startswith(("http://", "https://")):
        raise LlmError("The base URL must start with http:// or https://.")
    req = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"), method="POST",
                                 headers={"Content-Type": "application/json", "User-Agent": "crux-cruxie", **headers})
    try:
        return urllib.request.urlopen(req, timeout=timeout)
    except urllib.error.HTTPError as error:
        detail = ""
        try:
            body = json.loads(error.read().decode("utf-8", "replace"))
            err = body.get("error", body) if isinstance(body, dict) else body
            detail = err.get("message", "") if isinstance(err, dict) else str(err)
        except Exception:
            pass
        if error.code == 401:
            raise LlmError("The provider rejected the API key. Check it in Settings.", "key") from None
        if error.code == 403:
            raise LlmError("The provider refused this request (403). The key may not have access to this model.", "access") from None
        if error.code == 404:
            raise LlmError(f"The provider does not know that model or address (404). {detail}".strip(), "model") from None
        if error.code == 429:
            raise LlmError("The provider says you are over your rate or spending limit (429). " + detail, "quota") from None
        raise LlmError(f"The provider answered with code {error.code}. {detail}".strip()) from None
    except urllib.error.URLError as error:
        if isinstance(error.reason, TimeoutError):
            raise LlmError("The provider took too long to answer.", "timeout") from None
        raise LlmError(f"Could not reach the provider: {error.reason}.", "unreachable") from None
    except TimeoutError:
        raise LlmError("The provider took too long to answer.", "timeout") from None


def _sse(response):
    """Yield the decoded JSON of each `data:` line of a server-sent event stream."""
    with response:
        for raw in response:
            line = raw.decode("utf-8", "replace").strip()
            if not line.startswith("data:"):
                continue
            data = line[5:].strip()
            if data == "[DONE]":
                return
            try:
                yield json.loads(data)
            except ValueError:
                continue


def _need(cfg, what):
    if not cfg.get(what):
        raise LlmError(f"Cruxie is not set up: {what.replace('_', ' ')} is missing. Open Settings.")
    return cfg[what]


def openai_stream(cfg, system, messages):
    """OpenAI, and anything that speaks its chat API: Ollama, LM Studio, vLLM, OpenRouter and more."""
    base = (cfg.get("base_url") or "https://api.openai.com/v1").rstrip("/")
    headers = {"Authorization": "Bearer " + cfg["api_key"]} if cfg.get("api_key") else {}
    payload = {"model": _need(cfg, "model"), "stream": True, "max_tokens": cfg.get("max_tokens", MAX_TOKENS),
               "messages": [{"role": "system", "content": system}, *messages]}
    for event in _sse(_open(base + "/chat/completions", headers, payload, timeout=cfg.get("timeout", TIMEOUT))):
        if "error" in event:
            raise LlmError(str(event["error"].get("message", "The provider reported an error.")))
        for choice in event.get("choices", []):
            text = (choice.get("delta") or {}).get("content")
            if text:
                yield text


def anthropic_stream(cfg, system, messages):
    base = (cfg.get("base_url") or "https://api.anthropic.com").rstrip("/")
    headers = {"x-api-key": _need(cfg, "api_key"), "anthropic-version": "2023-06-01"}
    payload = {"model": _need(cfg, "model"), "max_tokens": cfg.get("max_tokens", MAX_TOKENS), "stream": True, "system": system, "messages": messages}
    for event in _sse(_open(base + "/v1/messages", headers, payload, timeout=cfg.get("timeout", TIMEOUT))):
        if event.get("type") == "error":
            raise LlmError(str((event.get("error") or {}).get("message", "The provider reported an error.")))
        if event.get("type") == "content_block_delta":
            text = (event.get("delta") or {}).get("text")
            if text:
                yield text


def gemini_stream(cfg, system, messages):
    base = (cfg.get("base_url") or "https://generativelanguage.googleapis.com").rstrip("/")
    model = _need(cfg, "model")
    headers = {"x-goog-api-key": _need(cfg, "api_key")}
    payload = {"systemInstruction": {"parts": [{"text": system}]},
               "contents": [{"role": "model" if m["role"] == "assistant" else "user", "parts": [{"text": m["content"]}]} for m in messages],
               "generationConfig": {"maxOutputTokens": cfg.get("max_tokens", MAX_TOKENS)}}
    for event in _sse(_open(f"{base}/v1beta/models/{model}:streamGenerateContent?alt=sse", headers, payload, timeout=cfg.get("timeout", TIMEOUT))):
        if "error" in event:
            raise LlmError(str(event["error"].get("message", "The provider reported an error.")))
        for cand in event.get("candidates", []):
            for part in (cand.get("content") or {}).get("parts", []):
                if part.get("text"):
                    yield part["text"]


# name -> (label, stream function, needs a key, needs a base URL, example model)
PROVIDERS = {
    "gemini": ("Google Gemini (free tier)", gemini_stream, True, False, "gemini-3.8-flash"),
    "anthropic": ("Anthropic (Claude)", anthropic_stream, True, False, "claude-sonnet-5-6"),
    "openai": ("OpenAI", openai_stream, True, False, ""),
    "compatible": ("OpenAI-compatible (Ollama, LM Studio, …)", openai_stream, False, True, ""),
}


def stream(cfg, system, messages):
    entry = PROVIDERS.get(cfg.get("provider"))
    if not entry:
        raise LlmError("Cruxie is not set up: choose a provider in Settings.")
    if entry[2] and not cfg.get("api_key"):
        raise LlmError("Cruxie is not set up: the API key is missing. Open Settings.", "key")
    if entry[3] and not cfg.get("base_url"):
        raise LlmError("Cruxie is not set up: the base URL is missing. Open Settings.")
    yield from entry[1](cfg, system, messages)
