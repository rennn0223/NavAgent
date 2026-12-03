"""HTTP adapters; no model launching, retry, or ROS command execution."""
from dataclasses import dataclass, asdict
from http.client import HTTPException
import json
import math
import os
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener


FLOAT_SAMPLING = ("temperature", "top_p", "min_p", "presence_penalty", "repetition_penalty")
INT_SAMPLING = ("top_k", "seed")
SAMPLING = ("temperature", "top_p", "top_k", "min_p", "presence_penalty", "repetition_penalty", "seed")
# PRV-3, D4: a formal evaluation must state every one of these explicitly (seed is optional).
REQUIRED_FOR_EVALUATION = ("temperature", "top_p", "top_k", "min_p", "presence_penalty", "repetition_penalty")
OLLAMA_OPTION_NAMES = {"repetition_penalty": "repeat_penalty"}


@dataclass(frozen=True)
class ModelConfig:
    provider: str = "vllm"
    endpoint: str = "http://127.0.0.1:8001/v1"
    model: str = "nvidia/Qwen3.8-Flash-Next-FP4-Local"
    timeout: float = 60.0
    max_tokens: int = 2048
    # None means "not set": the field is not sent and the service default applies (recorded as such).
    temperature: float | None = None
    top_p: float | None = None
    top_k: int | None = None
    min_p: float | None = None
    presence_penalty: float | None = None
    repetition_penalty: float | None = None
    seed: int | None = None
    think: bool = False  # D5: Baseline sends thinking off explicitly

    def __post_init__(self):
        url = urlparse(self.endpoint)
        if url.scheme not in ("http", "https") or not url.hostname or url.username or url.password or url.query or url.fragment:
            raise ValueError("Endpoint must be an HTTP(S) URL without credentials, query, or fragment")
        if self.provider not in ("vllm", "openai", "ollama"):
            raise ValueError("Unknown provider")
        if not self.model.strip() or not math.isfinite(self.timeout) or self.timeout <= 0 or self.max_tokens <= 0:
            raise ValueError("Model, positive timeout, and positive max_tokens required")
        for name in FLOAT_SAMPLING:
            value = getattr(self, name)
            if value is not None and (isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value)):
                raise ValueError("Sampling parameters must be finite numbers")
        for name in INT_SAMPLING:
            value = getattr(self, name)
            if value is not None and (isinstance(value, bool) or not isinstance(value, int)):
                raise ValueError("top_k and seed must be integers")
        if not isinstance(self.think, bool):
            raise ValueError("think must be a boolean")

    def sampling(self):
        return {name: getattr(self, name) for name in SAMPLING if getattr(self, name) is not None}

    def missing_for_evaluation(self):
        return [name for name in REQUIRED_FOR_EVALUATION if getattr(self, name) is None]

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
        except HTTPException:
            # N1: BadStatusLine, LineTooLong, IncompleteRead are not OSError; they are service faults,
            # not harness bugs. (RemoteDisconnected is also an OSError and is caught above.)
            raise ProviderError("Model service returned an invalid HTTP response") from None
        except (ValueError, UnicodeError):
            raise ProviderError("Model service returned invalid JSON") from None

    def payload(self, messages):
        """The exact generation request body (PRV-3, PRV-4). Pure: no I/O. Never contains credentials."""
        cfg = self.config
        sampling = cfg.sampling()
        if cfg.provider == "ollama":
            options = {"num_predict": cfg.max_tokens}
            options.update({OLLAMA_OPTION_NAMES.get(name, name): value for name, value in sampling.items()})
            return {"model": cfg.model, "messages": messages, "stream": False, "format": "json",
                    "think": cfg.think, "options": options}
        return {"model": cfg.model, "messages": messages, "max_tokens": cfg.max_tokens, "stream": False,
                "response_format": {"type": "json_object"}, **sampling,
                "chat_template_kwargs": {"enable_thinking": cfg.think}}

    def preflight(self):
        """Ollama inference can implicitly load a model. Require metadata and an already resident model
        rather than initiating an unchecked load (TB-7, PRV-8). Runs outside the model-latency timer."""
        cfg = self.config
        if cfg.provider != "ollama":
            return
        metadata = self.doctor()
        if not any(cfg.model in (m.get("name"), m.get("model")) for m in metadata["loaded_models"]):
            raise ProviderError("Ollama model is not already loaded; inspect metadata, available memory, and other services before loading it externally")

    def propose(self, messages, schema):
        cfg = self.config
        timings = "unknown"
        if cfg.provider == "ollama":
            data = self.request("/api/chat", self.payload(messages))
            try:
                content = data["message"]["content"]
                finish = data.get("done_reason", "unknown")
                usage = {key: data[key] for key in ("prompt_eval_count", "eval_count") if key in data} or "unknown"
                # PRV-5, PRV-8: keep server timings (load_duration shows whether this request loaded the model).
                timings = {key: value for key, value in data.items()
                           if key.endswith(("_count", "_duration")) and _is_number(value)} or "unknown"
            except (KeyError, TypeError, AttributeError):
                raise ProviderError("Invalid Ollama response envelope") from None
        else:
            data = self.request("/chat/completions", self.payload(messages))
            try:
                choice = data["choices"][0]
                content = choice["message"]["content"]
                finish = choice.get("finish_reason", "unknown")
                supplied = data.get("usage") or {}
                usage = {key: value for key, value in supplied.items() if _is_number(value)}
                details = supplied.get("prompt_tokens_details")
                if isinstance(details, dict):
                    details = {key: value for key, value in details.items() if _is_number(value)}
                    if details:
                        usage["prompt_tokens_details"] = details
                usage = usage or "unknown"
            except (KeyError, IndexError, TypeError, AttributeError):
                raise ProviderError("Invalid chat completion response envelope") from None
        if not isinstance(content, str):
            raise ProviderError("Model response has no visible text content")
        response_model = data.get("model") if isinstance(data.get("model"), str) else "unknown"
        # Deliberately exclude reasoning_content, thinking, and all hidden fields.
        return {"content": content, "finish_reason": finish, "usage": usage, "timings": timings, "response_model": response_model}

    def doctor(self):
        if self.config.provider == "ollama":
            tags = self.request("/api/tags")
            running = self.request("/api/ps")
            def visible_models(data):
                return [{k: model[k] for k in ("name", "model", "digest", "size", "size_vram", "details") if k in model}
                        for model in data.get("models", [])]
            return {"available_models": visible_models(tags), "loaded_models": visible_models(running)}
        data = self.request("/models")
        return {"available_models": [{k: model[k] for k in ("id", "root", "object", "owned_by", "max_model_len") if k in model}
                                     for model in data.get("data", [])]}


def _is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)
