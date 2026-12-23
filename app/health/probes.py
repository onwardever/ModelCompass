import io
import ipaddress
import json
import math
import re
import socket
import ssl
import struct
import time
import wave
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

import httpx

from app.models.entities import ModelProfileRecord
from app.schemas.health_common import HealthStatus, ProbeMode

FORBIDDEN_OVERRIDE_KEYS = {
    "model",
    "messages",
    "input",
    "query",
    "documents",
    "file",
    "stream",
}


@dataclass(frozen=True)
class ProbeProfile:
    id: str
    model: str
    protocol: str
    endpoint: str
    provider: str
    base_url: str
    api_key: str
    auth_type: str
    headers: dict[str, str]
    default_params: dict[str, Any]
    revision: int

    @classmethod
    def from_record(cls, record: ModelProfileRecord) -> "ProbeProfile":
        return cls(
            id=record.id,
            model=record.model,
            protocol=record.protocol,
            endpoint=record.endpoint,
            provider=record.provider,
            base_url=record.base_url,
            api_key=record.api_key,
            auth_type=record.auth_type,
            headers=dict(record.headers),
            default_params=dict(record.default_params),
            revision=record.revision,
        )


@dataclass(frozen=True)
class ProbeOutcome:
    status: HealthStatus
    latency_ms: int
    http_status: int | None
    error_code: str | None
    message: str
    severity: str


def _error(message: str) -> str:
    redacted = re.sub(r"sk-[A-Za-z0-9_-]+", "sk-***", message)
    return redacted[:480]


def _failure(
    code: str, message: str, latency_ms: int, severity: str = "soft", http_status: int | None = None
) -> ProbeOutcome:
    status = HealthStatus.DEGRADED if severity == "transient" else HealthStatus.UNHEALTHY
    return ProbeOutcome(status, latency_ms, http_status, code, _error(message), severity)


def _success(http_status: int, latency_ms: int, message: str) -> ProbeOutcome:
    return ProbeOutcome(HealthStatus.HEALTHY, latency_ms, http_status, None, message, "success")


SECRET_OVERRIDE_KEYS = {"api_key", "api-key", "apikey", "authorization", "access_token", "token"}


def is_forbidden_override_key(key: str) -> bool:
    return key in FORBIDDEN_OVERRIDE_KEYS or key.lower() in SECRET_OVERRIDE_KEYS


def _clean_override(values: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in values.items() if not is_forbidden_override_key(key)}


def _headers(profile: ProbeProfile, json_request: bool = True) -> dict[str, str]:
    headers = {str(k): str(v) for k, v in profile.headers.items()}
    if json_request:
        headers.setdefault("Content-Type", "application/json")
    if (
        profile.auth_type == "bearer"
        and profile.api_key
        and not any(key.lower() == "authorization" for key in headers)
    ):
        headers["Authorization"] = f"Bearer {profile.api_key}"
    return headers


def _read_response(response: httpx.Response, limit: int) -> bytes:
    content = bytearray()
    for chunk in response.iter_bytes():
        content.extend(chunk)
        if len(content) > limit:
            raise ValueError("Response exceeded health check size limit")
    return bytes(content)


def _make_wav() -> bytes:
    sample_rate = 16000
    duration_seconds = 1
    samples = bytearray()
    for index in range(sample_rate * duration_seconds):
        value = int(4000 * math.sin(2 * math.pi * 440 * index / sample_rate))
        samples.extend(struct.pack("<h", value))
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(sample_rate)
        wav.writeframes(bytes(samples))
    return buffer.getvalue()


def _status_failure(http_status: int, latency_ms: int) -> ProbeOutcome:
    if http_status in (401, 403):
        return _failure(
            "AUTH_FAILED",
            "Authentication or permission was rejected",
            latency_ms,
            "hard",
            http_status,
        )
    if http_status == 404:
        return _failure(
            "MODEL_NOT_FOUND",
            "Upstream endpoint or model was not found",
            latency_ms,
            "hard",
            http_status,
        )
    if http_status in (408, 429):
        return _failure(
            "RATE_LIMITED",
            "Upstream is rate limited or temporarily busy",
            latency_ms,
            "transient",
            http_status,
        )
    if http_status in (400, 422):
        return _failure(
            "INVALID_REQUEST",
            "Probe request was rejected as invalid",
            latency_ms,
            "hard",
            http_status,
        )
    if http_status >= 500:
        return _failure(
            "UPSTREAM_ERROR",
            f"Upstream returned HTTP {http_status}",
            latency_ms,
            "soft",
            http_status,
        )
    return _failure(
        "HTTP_ERROR", f"Upstream returned HTTP {http_status}", latency_ms, "soft", http_status
    )


def _target_error(base_url: str) -> str | None:
    try:
        host = urlsplit(base_url).hostname or ""
        addresses = socket.getaddrinfo(host, None)
    except OSError:
        return None
    for entry in addresses:
        ip = ipaddress.ip_address(entry[4][0])
        if ip.is_link_local or ip.is_multicast or ip.is_unspecified:
            return f"Target address {ip} is not allowed"
    return None


def _connectivity(profile: ProbeProfile, timeout: float) -> ProbeOutcome:
    started = time.perf_counter()
    parsed = urlsplit(profile.base_url)
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    try:
        with socket.create_connection((parsed.hostname or "", port), timeout=timeout) as connection:
            connection.settimeout(timeout)
            if parsed.scheme == "https":
                context = ssl.create_default_context()
                with context.wrap_socket(connection, server_hostname=parsed.hostname):
                    pass
        elapsed = int((time.perf_counter() - started) * 1000)
        return _success(200, elapsed, "Network connection succeeded")
    except (OSError, TimeoutError, ssl.SSLError) as exc:
        elapsed = int((time.perf_counter() - started) * 1000)
        return _failure("CONNECTIVITY_FAILED", f"Connection failed: {type(exc).__name__}", elapsed)


def run_probe(
    profile: ProbeProfile,
    mode: ProbeMode,
    params_override: dict[str, Any] | None = None,
    timeout_seconds: int = 10,
) -> ProbeOutcome:
    target_error = _target_error(profile.base_url)
    if target_error:
        return _failure("UNSAFE_TARGET", target_error, 0, "hard")
    if mode == ProbeMode.CONNECTIVITY:
        return _connectivity(profile, float(timeout_seconds))

    started = time.perf_counter()
    url = profile.base_url.rstrip("/") + profile.endpoint
    override = _clean_override(params_override or {})
    method = "POST"
    request_kwargs: dict[str, Any] = {}
    if profile.protocol == "openai.chat_completions":
        body = {
            "model": profile.model,
            "messages": [{"role": "user", "content": "ping"}],
            "max_tokens": 16,
            "stream": False,
        }
        body.update(override)
        request_kwargs = {"json": body, "headers": _headers(profile)}
    elif profile.protocol == "openai.responses":
        body = {"model": profile.model, "input": "ping", "max_output_tokens": 32, "stream": False}
        body.update(override)
        request_kwargs = {"json": body, "headers": _headers(profile)}
    elif profile.protocol == "openai.embeddings":
        body = {"model": profile.model, "input": "ping"}
        body.update(override)
        request_kwargs = {"json": body, "headers": _headers(profile)}
    elif profile.protocol == "jina.rerank":
        body = {
            "model": profile.model,
            "query": "health",
            "documents": ["alpha", "beta"],
            "top_n": 1,
        }
        body.update(override)
        request_kwargs = {"json": body, "headers": _headers(profile)}
    elif profile.protocol == "openai.audio_transcriptions":
        data = {
            key: str(value)
            for key, value in override.items()
            if isinstance(value, (str, int, float, bool))
        }
        data["model"] = profile.model
        request_kwargs = {
            "data": data,
            "files": {"file": ("health-check.wav", _make_wav(), "audio/wav")},
            "headers": _headers(profile, json_request=False),
        }
    elif profile.protocol == "openai.audio_speech":
        voice = override.get("voice") or profile.default_params.get("voice") or "alloy"
        body = {"model": profile.model, "input": "ping", "voice": voice}
        body.update(override)
        request_kwargs = {"json": body, "headers": _headers(profile)}
    else:
        return _failure(
            "UNSUPPORTED_PROTOCOL", "Health probe does not support this protocol", 0, "hard"
        )

    try:
        with httpx.Client(timeout=float(timeout_seconds), follow_redirects=False) as client:
            request = client.build_request(method, url, **request_kwargs)
            response = client.send(request, stream=True)
            try:
                http_status = response.status_code
                content_type = response.headers.get("content-type", "").lower()
                limit = 1_000_000 if profile.protocol == "openai.audio_speech" else 65_536
                raw = _read_response(response, limit)
            finally:
                response.close()
        elapsed = int((time.perf_counter() - started) * 1000)
        if not 200 <= http_status < 300:
            return _status_failure(http_status, elapsed)
        if profile.protocol == "openai.audio_speech":
            if not raw or not (
                content_type.startswith("audio/") or content_type == "application/octet-stream"
            ):
                return _failure(
                    "INVALID_RESPONSE",
                    "TTS response is not audio content",
                    elapsed,
                    "hard",
                    http_status,
                )
            return _success(http_status, elapsed, "Model probe succeeded")
        payload = json.loads(raw)
        if not isinstance(payload, dict):
            raise ValueError("Response is not a JSON object")
        if profile.protocol in ("openai.chat_completions", "openai.responses"):
            valid = isinstance(payload.get("choices"), list) or (
                "output" in payload or "output_text" in payload
            )
        elif profile.protocol == "openai.embeddings":
            embedding_data = payload.get("data")
            valid = isinstance(embedding_data, list) and bool(embedding_data)
        elif profile.protocol == "jina.rerank":
            valid = isinstance(payload.get("results"), list)
        else:
            valid = "text" in payload
        if not valid:
            return _failure(
                "INVALID_RESPONSE",
                "Response did not match expected structure",
                elapsed,
                "hard",
                http_status,
            )
        return _success(http_status, elapsed, "Model probe succeeded")
    except (httpx.TimeoutException, TimeoutError) as exc:
        elapsed = int((time.perf_counter() - started) * 1000)
        return _failure("UPSTREAM_TIMEOUT", f"Probe timed out: {type(exc).__name__}", elapsed)
    except httpx.RequestError as exc:
        elapsed = int((time.perf_counter() - started) * 1000)
        return _failure("CONNECTION_FAILED", f"Request failed: {type(exc).__name__}", elapsed)
    except (ValueError, json.JSONDecodeError) as exc:
        elapsed = int((time.perf_counter() - started) * 1000)
        return _failure("INVALID_RESPONSE", str(exc), elapsed, "hard")
    except Exception as exc:
        elapsed = int((time.perf_counter() - started) * 1000)
        return _failure("PROBE_ERROR", f"Probe failed: {type(exc).__name__}", elapsed)
