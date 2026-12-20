"""Signed human approvals (slice 4b).

Slice 1 made J3 refuse ``decide_engagement`` unless the call carried a human
approval record in ``_meta``. Anyone could write such a record. Slice 4b
signs it:

* At run start the host (the operator console) generates an Ed25519 key
  pair in memory. J3 receives only the PUBLIC key (in its environment).
* When a person decides, the host signs the record: approver, decision,
  decided_at, nomination_id and ``evidence_sha256``, a hash of the evidence
  the person was shown.
* J3 verifies the signature with the public key, checks every field against
  the call's arguments, and recomputes the evidence hash from the
  nomination it holds. Any difference is a refusal.

So a model, a compromised peer or a careless script cannot approve an
engagement, change a rejection into an approval, move an approval to
another nomination, or reuse one after the evidence changed.

Ed25519 comes from the ``cryptography`` package, which the MCP SDK already
installs; no new dependency. The private key never leaves the host's memory
and is never written to disk, a trace or a summary.

Teaching control in a synthetic exercise, not accredited security: one key
stands for "the operator console", not for a named person (that needs a
smart card or similar), and the key is only as safe as the host process.
"""

from __future__ import annotations

import base64
import hashlib
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from workbench.trace.chain import canonical_json

#: Environment variable that carries the host's public key to J3 (base64, 32 bytes).
ENV_APPROVAL_PUBLIC_KEY = "WORKBENCH_APPROVAL_PUBLIC_KEY"

ALGORITHM = "Ed25519"

#: The fields the signature covers, in the record.
SIGNED_FIELDS = ("approver", "decision", "decided_at", "nomination_id", "evidence_sha256")


def evidence_hash(evidence: Any) -> str:
    """SHA-256 (hex) of the evidence a person was shown, in canonical JSON."""
    return hashlib.sha256(canonical_json(evidence)).hexdigest()


def fingerprint(public_raw: bytes) -> str:
    """A short, readable name for a public key, e.g. ``ed25519:3f9a1c0b7d2e4f61``."""
    return "ed25519:" + hashlib.sha256(public_raw).hexdigest()[:16]


def _signed_bytes(record: dict[str, Any]) -> bytes:
    return canonical_json({k: record.get(k) for k in SIGNED_FIELDS})


@dataclass(frozen=True)
class ApprovalKey:
    """The host's signing key. In memory only; ``repr`` never shows it."""

    private: Ed25519PrivateKey = field(repr=False)

    @classmethod
    def generate(cls) -> ApprovalKey:
        return cls(Ed25519PrivateKey.generate())

    @property
    def public_raw(self) -> bytes:
        return self.private.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)

    @property
    def public_b64(self) -> str:
        """What J3 is given (safe to share: it can verify, not sign)."""
        return base64.b64encode(self.public_raw).decode("ascii")

    @property
    def fingerprint(self) -> str:
        return fingerprint(self.public_raw)

    def sign(self, *, nomination_id: str, decision: str, approver: str, evidence: Any,
             decided_at: str | None = None) -> dict[str, Any]:
        """Build and sign the humanApproval record for one decision."""
        record: dict[str, Any] = {
            "approver": approver,
            "decision": decision,
            "decided_at": decided_at or datetime.now(UTC).isoformat(timespec="seconds"),
            "nomination_id": nomination_id,
            "evidence_sha256": evidence_hash(evidence),
        }
        signature = self.private.sign(_signed_bytes(record))
        return {**record, "algorithm": ALGORITHM, "key_fingerprint": self.fingerprint,
                "signature": base64.b64encode(signature).decode("ascii")}


def load_public_key(public_b64: str) -> Ed25519PublicKey:
    """Parse the base64 public key J3 was given."""
    return Ed25519PublicKey.from_public_bytes(base64.b64decode(public_b64, validate=True))


def verify_approval(public_b64: str | None, record: Any, *, nomination_id: str, decision: str,
                    approver: str, evidence: Any) -> str | None:
    """Check a humanApproval record. Returns ``None`` if valid, else the reason.

    Run by J3 inside ``decide_engagement``: ``nomination_id``, ``decision`` and
    ``approver`` are the call's arguments; ``evidence`` is the evidence J3
    attached to that nomination when it was made.
    """
    if not public_b64:
        return "J3 has no approval verification key, so no approval can be accepted"
    if not isinstance(record, dict):
        return "no human approval record in _meta"
    if not record.get("signature"):
        return "the approval record is unsigned"
    public_raw = base64.b64decode(public_b64)
    if record.get("key_fingerprint") != fingerprint(public_raw):
        return f"the approval names key {record.get('key_fingerprint')!r}, not the operator console's key"
    try:
        signature = base64.b64decode(str(record["signature"]), validate=True)
        load_public_key(public_b64).verify(signature, _signed_bytes(record))
    except (InvalidSignature, ValueError):
        return "the signature does not verify: the record was altered or signed by another key"
    for name, actual in (("nomination_id", nomination_id), ("decision", decision), ("approver", approver)):
        if record.get(name) != actual:
            return f"the signed approval says {name}={record.get(name)!r} but the call says {actual!r}"
    if record.get("evidence_sha256") != evidence_hash(evidence):
        return f"the approver saw different evidence from what J3 holds for {nomination_id}"
    return None
