"""What only opens with a password. Anyone can lock something, and only the password opens it: so a copy can be renewed without asking for it.

The password makes a key (scrypt) that locks a private key. Its public half stands beside it, and locks text and pictures: each with a new key, agreed on
with X25519 and used with AES-GCM, which also notices any change. The browser opens it, see `web/src/unseal.ts`, so the password never comes here.
What comes in its place is a proof, made from the password together with the key. It shows that someone knows the password, and opens nothing."""

from __future__ import annotations

import base64
import hashlib
import os
from typing import Any

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

LEAST = 8  # Letters of the password. Whoever has the database can try passwords as fast as their computer goes.
VERSION = 2  # The first one was opened on the server.
COST = 2**16  # Of scrypt: 64 MB and about a fifth of a second for each try.


class Closed(Exception):
    """It does not open with this."""


def _out(data: bytes) -> str:
    return base64.b64encode(data).decode()


def _from_password(password: str, salt: bytes, cost: int) -> tuple[AESGCM, str]:
    made = hashlib.scrypt(password.encode(), salt=salt, n=cost, r=8, p=1, maxmem=256 * cost * 8, dklen=64)
    return AESGCM(made[:32]), _out(made[32:])


def _agreed(shared: bytes, once: bytes, public: bytes) -> AESGCM:
    return AESGCM(
        HKDF(algorithm=hashes.SHA256(), length=32, salt=None, info=b"calharness link" + once + public).derive(shared)
    )


def make(password: str) -> tuple[dict[str, Any], str]:
    """The lock, all of which can be kept beside what it locks, and the proof, of which only a hash is kept."""
    private, salt, nonce = X25519PrivateKey.generate(), os.urandom(16), os.urandom(12)
    key, proof = _from_password(password, salt, COST)
    return {
        "v": VERSION,
        "salt": _out(salt),
        "cost": COST,
        "public": _out(private.public_key().public_bytes_raw()),
        "private": _out(nonce + key.encrypt(nonce, private.private_bytes_raw(), None)),
    }, proof


def key(lock: dict[str, Any], password: str) -> bytes:
    """This and `open` are what the browser does. Here only the tests use them."""
    box = base64.b64decode(lock["private"])
    try:
        return _from_password(password, base64.b64decode(lock["salt"]), lock["cost"])[0].decrypt(
            box[:12], box[12:], None
        )
    except InvalidTag:
        raise Closed from None


def close(lock: dict[str, Any], data: bytes) -> bytes:
    once, public, nonce = X25519PrivateKey.generate(), base64.b64decode(lock["public"]), os.urandom(12)
    mine = once.public_key().public_bytes_raw()
    return (
        mine
        + nonce
        + _agreed(once.exchange(X25519PublicKey.from_public_bytes(public)), mine, public).encrypt(nonce, data, None)
    )


def open(key: bytes, raw: bytes) -> bytes:
    private = X25519PrivateKey.from_private_bytes(key)
    once, nonce = raw[:32], raw[32:44]
    try:
        return _agreed(
            private.exchange(X25519PublicKey.from_public_bytes(once)), once, private.public_key().public_bytes_raw()
        ).decrypt(nonce, raw[44:], None)
    except InvalidTag:
        raise Closed from None
