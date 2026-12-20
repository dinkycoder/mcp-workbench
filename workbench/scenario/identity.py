"""Slice 4a: an identity for every participant, proved on every HTTP request.

Until slice 4a any process that could reach an agent's port could call any of
its tools, and the ``callerAgent`` value in ``_meta`` was only a claim. Now:

* At the start of a run the host generates one random secret key per
  participant (HOST, J2-J6) and one for the gateway. Keys live in memory; each
  agent process receives only its own key (and the gateway's verification
  key) through its environment. Keys are never written to disk, logs, traces
  or summaries.
* Every outgoing MCP request is signed. The signature is an HMAC-SHA256 over
  the caller's name, a timestamp, the HTTP method and path, the ``Mcp-Method``
  and ``Mcp-Name`` headers and a SHA-256 of the body. Changing any of them
  (another tool, another target, other arguments) breaks the signature.
* The gateway (``gateway.py``) checks the signature before anything else, and
  agents accept requests only when the gateway has countersigned them.

Why HMAC and not certificates? Everything here runs on one machine, so a
shared secret per participant is the smallest thing that teaches the idea
(identity proved per request) with only the standard library. Slice 4b uses
public-key signatures (Ed25519) for human approvals, where the verifier must
not be able to sign.

Limits, on purpose: there is no replay cache (a captured request can be
replayed for up to ``MAX_SKEW_SECONDS``), and anyone who can read a process's
environment can read its key. Both are fine for a local teaching exercise and
both are what a real deployment would replace (mutual TLS, a key service).
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import time
from collections.abc import Mapping
from dataclasses import dataclass

import httpx2

AGENT_HEADER = "X-Workbench-Agent"
TIMESTAMP_HEADER = "X-Workbench-Timestamp"
SIGNATURE_HEADER = "X-Workbench-Signature"
GATEWAY_SIGNATURE_HEADER = "X-Workbench-Gateway-Signature"
SECRET_HEADERS = {SIGNATURE_HEADER.lower(), GATEWAY_SIGNATURE_HEADER.lower()}

MAX_SKEW_SECONDS = 60
GATEWAY = "GATEWAY"

# Environment variables used to hand keys to child processes (hex encoded).
ENV_AGENT_KEY = "WORKBENCH_AGENT_KEY"        # an agent's own key
ENV_GATEWAY_KEY = "WORKBENCH_GATEWAY_KEY"    # the gateway's key (agents verify with it)
ENV_ALL_KEYS = "WORKBENCH_PARTICIPANT_KEYS"  # JSON {role: hex}; the gateway only


def generate_keys(roles: list[str]) -> dict[str, bytes]:
    """One fresh 256-bit key per participant, plus the gateway's."""
    return {role: secrets.token_bytes(32) for role in [*roles, GATEWAY]}


def keys_to_env(keys: Mapping[str, bytes]) -> str:
    return json.dumps({role: key.hex() for role, key in keys.items()})


def keys_from_env(text: str) -> dict[str, bytes]:
    return {role: bytes.fromhex(h) for role, h in json.loads(text).items()}


def key_from_env(name: str) -> bytes | None:
    value = os.environ.get(name)
    return bytes.fromhex(value) if value else None


def _canonical(agent: str, ts: str, method: str, path: str, mcp_method: str, mcp_name: str, body: bytes) -> bytes:
    """The exact bytes that are signed. One field per line, body as a digest."""
    digest = hashlib.sha256(body).hexdigest()
    return "\n".join([agent, ts, method.upper(), path, mcp_method, mcp_name, digest]).encode()


def sign(key: bytes, agent: str, ts: str, method: str, path: str, mcp_method: str, mcp_name: str, body: bytes) -> str:
    return hmac.new(key, _canonical(agent, ts, method, path, mcp_method, mcp_name, body), hashlib.sha256).hexdigest()


def fresh(ts: str, now: float | None = None) -> bool:
    try:
        return abs((now or time.time()) - float(ts)) <= MAX_SKEW_SECONDS
    except ValueError:
        return False


@dataclass(frozen=True)
class Signer:
    """Signs outgoing requests as ``agent``. Used as an httpx2 request hook."""

    agent: str
    key: bytes

    async def __call__(self, request: httpx2.Request) -> None:
        ts = f"{time.time():.3f}"
        request.headers[AGENT_HEADER] = self.agent
        request.headers[TIMESTAMP_HEADER] = ts
        request.headers[SIGNATURE_HEADER] = sign(
            self.key, self.agent, ts, request.method, request.url.path,
            request.headers.get("mcp-method", ""), request.headers.get("mcp-name", ""), request.content or b"")


def verify_caller(keys: Mapping[str, bytes], headers: Mapping[str, str], method: str, path: str,
                  body: bytes) -> tuple[str | None, str | None]:
    """Check a caller's signature. Returns (agent, None) or (None, reason)."""
    agent = headers.get(AGENT_HEADER.lower())
    ts = headers.get(TIMESTAMP_HEADER.lower(), "")
    signature = headers.get(SIGNATURE_HEADER.lower(), "")
    if not agent or not signature:
        return None, "unsigned request: no agent identity"
    key = keys.get(agent)
    if key is None or agent == GATEWAY:
        return None, f"unknown agent {agent!r}"
    if not fresh(ts):
        return None, "timestamp missing or outside the allowed window"
    expected = sign(key, agent, ts, method, path, headers.get("mcp-method", ""), headers.get("mcp-name", ""), body)
    if not hmac.compare_digest(expected, signature):
        return None, f"bad signature for {agent}"
    return agent, None


def gateway_sign(key: bytes, agent: str, ts: str, method: str, path: str, body: bytes) -> str:
    """The gateway's countersignature on a request it forwards to an agent."""
    return sign(key, GATEWAY, ts, method, path, agent, "", body)


def verify_gateway(key: bytes, headers: Mapping[str, str], method: str, path: str, body: bytes) -> str | None:
    """An agent's check that the gateway forwarded this request. Returns a reason, or None if valid."""
    ts = headers.get(TIMESTAMP_HEADER.lower(), "")
    agent = headers.get(AGENT_HEADER.lower(), "")
    signature = headers.get(GATEWAY_SIGNATURE_HEADER.lower(), "")
    if not signature:
        return "not forwarded by the gateway"
    if not fresh(ts):
        return "timestamp missing or outside the allowed window"
    if not hmac.compare_digest(gateway_sign(key, agent, ts, method, path, body), signature):
        return "bad gateway signature"
    return None


class RequireGateway:
    """ASGI middleware for an agent: refuse any request the gateway did not forward.

    It reads the request body (to check the countersignature covers it), then
    replays the same body to the MCP app, which never knows it was checked.
    """

    def __init__(self, app, key: bytes) -> None:  # noqa: ANN001 - any ASGI app
        self.app = app
        self.key = key

    async def __call__(self, scope, receive, send) -> None:  # noqa: ANN001 - ASGI signature
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        chunks = []
        while True:
            message = await receive()
            chunks.append(message.get("body", b""))
            if not message.get("more_body"):
                break
        body = b"".join(chunks)
        headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope["headers"]}
        reason = verify_gateway(self.key, headers, scope["method"], scope["path"], body)
        if reason:
            payload = json.dumps({"error": reason, "refused_by": "agent"}).encode()
            await send({"type": "http.response.start", "status": 403,
                        "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(payload)).encode())]})
            await send({"type": "http.response.body", "body": payload})
            return
        replayed = False

        async def replay():  # noqa: ANN202
            nonlocal replayed
            if not replayed:
                replayed = True
                return {"type": "http.request", "body": body, "more_body": False}
            return await receive()

        await self.app(scope, replay, send)
