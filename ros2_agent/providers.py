"""HTTP adapters; no model launching, retry, or ROS command execution."""
from dataclasses import dataclass, asdict
import json
import math
import os
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener


@dataclass(frozen=True)
class ModelConfig:
    provider: str = "vllm"
    endpoint: str = "http://127.0.0.1:8001/v1"
    model: str = "nvidia/Qwen3.8-Flash-Next-FP4-Local"
    timeout: float = 60.0
    max_tokens: int = 2048
    temperature: float = 0.0

    def __post_init__(self):
        url = urlparse(self.endpoint)
        if url.scheme not in ("http", "https") or not url.hostname or url.username or url.password or url.query or url.fragment:
            raise ValueError("Endpoint must be an HTTP(S) URL without credentials, query, or fragment")
        if self.provider not in ("vllm", "openai", "ollama"):
            raise ValueError("Unknown provider")
        if (not self.model.strip() or not math.isfinite(self.timeout) or self.timeout <= 0
                or self.max_tokens <= 0 or not math.isfinite(self.temperature)):
            raise ValueError("Model, positive timeout, and positive max_tokens required")

    def public(self):
        return {**asdict(self), "response_mode": "json" if self.provider == "ollama" else "json_object"}


class ProviderError(Exception):
    pass


class ProviderTimeout(ProviderError):
    pass


class _NoRedirect(HTTPRedirectHandler):
    # PRV-1: never follow redirects; 3xx surfaces as HTTPError instead.
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


# PRV-1: one dedicated opener. ProxyHandler({}) ignores http_proxy/https_proxy
# environment variables so requests (and the Authorization header) go only to
# the configured endpoint.
_OPENER = build_opener(ProxyHandler({}), _NoRedirect())


def _open(request, timeout):
    return _OPENER.open(request, timeout=timeout)


class HTTPProvider:
    def __init__(self, config):
        self.config = config

    def request(self, path, payload=None):
        headers = {"Content-Type": "application/json"}
        key = os.environ.get("ROS2_AGENT_API_KEY")
        if key:
            headers["Authorization"] = "Bearer " + key
        request = Request(self.config.endpoint.rstrip("/") + path,
                          data=None if payload is None else json.dumps(payload).encode(), headers=headers)
        try:
            with _open(request, self.config.timeout) as response:
                raw = response.read(2_000_001)
                if len(raw) > 2_000_000:
                    raise ProviderError("Response exceeds 2 MB limit")
                return json.loads(raw)
        except HTTPError as exc:
            # Never persist headers, service error bodies, credentials, or exception URLs.
            exc.close()
            if 300 <= exc.code < 400:
                raise ProviderError(f"Model service redirect refused (HTTP {exc.code})") from None
            raise ProviderError(f"Model service HTTP {exc.code}") from None
        except TimeoutError:
            raise ProviderTimeout("Model request timed out") from None
        except URLError as exc:
            if isinstance(exc.reason, TimeoutError):
                raise ProviderTimeout("Model request timed out") from None
            raise ProviderError("Model connection failed") from None
        except OSError:
            raise ProviderError("Model connection failed") from None
        except (ValueError, UnicodeError):
            raise ProviderError("Model service returned invalid JSON") from None

    def propose(self, messages, schema):
        cfg = self.config
        if cfg.provider == "ollama":
            # Ollama inference can implicitly load a model. Require metadata and
            # an already resident model rather than initiating an unchecked load.
            metadata = self.doctor()
            if not any(cfg.model in (m.get("name"), m.get("model")) for m in metadata["loaded_models"]):
                raise ProviderError("Ollama model is not already loaded; inspect metadata, available memory, and other services before loading it externally")
            payload = {"model": cfg.model, "messages": messages, "stream": False, "format": "json",
                       "options": {"temperature": cfg.temperature, "num_predict": cfg.max_tokens}}
            data = self.request("/api/chat", payload)
            try:
                content = data["message"]["content"]
                finish = data.get("done_reason", "unknown")
                usage = {key: data[key] for key in ("prompt_eval_count", "eval_count") if key in data} or "unknown"
            except (KeyError, TypeError):
                raise ProviderError("Invalid Ollama response envelope") from None
        else:
            payload = {"model": cfg.model, "messages": messages, "temperature": cfg.temperature,
                       "max_tokens": cfg.max_tokens, "stream": False, "response_format": {"type": "json_object"}}
            data = self.request("/chat/completions", payload)
            try:
                choice = data["choices"][0]
                content = choice["message"]["content"]
                finish = choice.get("finish_reason", "unknown")
                supplied = data.get("usage") or {}
                usage = {key: supplied[key] for key in ("prompt_tokens", "completion_tokens", "total_tokens") if key in supplied} or "unknown"
            except (KeyError, IndexError, TypeError):
                raise ProviderError("Invalid chat completion response envelope") from None
        if not isinstance(content, str):
            raise ProviderError("Model response has no visible text content")
        # Deliberately exclude reasoning_content, thinking, and all hidden fields.
        return {"content": content, "finish_reason": finish, "usage": usage}

    def doctor(self):
        if self.config.provider == "ollama":
            tags = self.request("/api/tags")
            running = self.request("/api/ps")
            def visible_models(data):
                return [{k: model[k] for k in ("name", "model", "size", "size_vram", "details") if k in model}
                        for model in data.get("models", [])]
            return {"available_models": visible_models(tags), "loaded_models": visible_models(running)}
        data = self.request("/models")
        return {"available_models": [{k: model[k] for k in ("id", "object", "owned_by", "max_model_len") if k in model}
                                     for model in data.get("data", [])]}
