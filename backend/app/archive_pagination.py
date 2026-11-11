import base64
import hashlib
import json
import os
import time
from dataclasses import dataclass
from typing import Callable

from cryptography.hazmat.primitives.ciphers.aead import AESGCM


class CursorError(ValueError):
    pass


def normalize_query(query: str) -> str:
    return " ".join(query.casefold().split())


def query_digest(query: str) -> str:
    return hashlib.sha256(normalize_query(query).encode()).hexdigest()


def cache_hints(ttl_ms: int = 0, scope: str = "private", contains_user_data: bool = True) -> dict:
    if isinstance(ttl_ms, bool) or not isinstance(ttl_ms, int) or ttl_ms < 0:
        raise ValueError("ttlMs must be a non-negative integer")
    if scope not in {"public", "private"}:
        raise ValueError("cacheScope must be public or private")
    if scope == "public" and contains_user_data:
        raise ValueError("user- or workspace-specific results cannot use public cache scope")
    return {"ttlMs": ttl_ms, "cacheScope": scope}


@dataclass(frozen=True)
class CursorPosition:
    after_id: str
    expires_at: int


class CursorCodec:
    """Signed opaque keyset cursor bound to one principal, workspace and query."""

    def __init__(self, secret: str | bytes, ttl_seconds: int = 900,
                 clock: Callable[[], float] = time.time, max_length: int = 512):
        raw_secret = secret.encode() if isinstance(secret, str) else secret
        if len(raw_secret) < 32:
            raise ValueError("cursor signing secret must contain at least 32 bytes")
        self.cipher = AESGCM(hashlib.sha256(raw_secret).digest())
        self.ttl_seconds = ttl_seconds
        self.clock = clock
        self.max_length = max_length

    def encode(self, after_id: str, actor: str, workspace: str, query: str) -> str:
        if not after_id or len(after_id) > 80:
            raise CursorError("cursor continuation key is invalid")
        payload = {
            "v": 1,
            "after": after_id,
            "actor": actor,
            "workspace": workspace,
            "query": query_digest(query),
            "exp": int(self.clock()) + self.ttl_seconds,
        }
        nonce = os.urandom(12)
        plaintext = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
        ciphertext = self.cipher.encrypt(nonce, plaintext, b"archive-cursor-v1")
        token = base64.urlsafe_b64encode(nonce + ciphertext).rstrip(b"=").decode()
        if len(token) > self.max_length:
            raise CursorError("cursor exceeds the configured size limit")
        return token

    def decode(self, token: str, actor: str, workspace: str, query: str) -> CursorPosition:
        if not isinstance(token, str) or not token or len(token) > self.max_length:
            raise CursorError("cursor is malformed or too large")
        try:
            token_bytes = base64.urlsafe_b64decode(token + "=" * (-len(token) % 4))
            if len(token_bytes) < 29:
                raise CursorError("cursor is malformed")
            plaintext = self.cipher.decrypt(token_bytes[:12], token_bytes[12:], b"archive-cursor-v1")
            payload = json.loads(plaintext)
        except CursorError:
            raise
        except Exception as error:
            raise CursorError("cursor is malformed") from error
        if not isinstance(payload, dict) or payload.get("v") != 1:
            raise CursorError("cursor version is unsupported")
        if payload.get("actor") != actor or payload.get("workspace") != workspace:
            raise CursorError("cursor belongs to a different authorization context")
        if payload.get("query") != query_digest(query):
            raise CursorError("cursor does not match the current query")
        if not isinstance(payload.get("exp"), int) or payload["exp"] <= int(self.clock()):
            raise CursorError("cursor has expired")
        after_id = payload.get("after")
        if not isinstance(after_id, str) or not after_id or len(after_id) > 80:
            raise CursorError("cursor continuation key is invalid")
        return CursorPosition(after_id=after_id, expires_at=payload["exp"])


def catalogue_page(records: list[dict], query: str, actor: str, workspace: str,
                   limit: int, cursor: str | None, codec: CursorCodec) -> dict:
    if isinstance(limit, bool) or not 1 <= limit <= 20:
        raise ValueError("page limit must be between 1 and 20")
    needle = normalize_query(query)
    matching = [record for record in records
                if record["workspace_id"] == workspace
                and (not needle or needle in normalize_query(" ".join(
                    [record["record_id"], record["title"], record["creator"], record["collection"]])))]
    matching.sort(key=lambda record: record["record_id"])
    after_id = None
    if cursor:
        after_id = codec.decode(cursor, actor, workspace, query).after_id
    if after_id:
        matching = [record for record in matching if record["record_id"] > after_id]
    page = matching[:limit]
    has_more = len(matching) > limit
    next_cursor = codec.encode(page[-1]["record_id"], actor, workspace, query) if has_more and page else None
    return {"records": page, "nextCursor": next_cursor, "hasMore": has_more,
            "pageSize": limit, **cache_hints(ttl_ms=0, scope="private", contains_user_data=True)}
