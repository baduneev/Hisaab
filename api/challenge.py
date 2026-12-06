"""Hisaab's own invisible bot check: a signed proof-of-work puzzle. No third-party service.

The browser fetches a challenge, then quietly searches for a nonce so that
SHA-256(challenge + ":" + nonce) starts with ``bits`` zero bits. A person never notices
the half second this takes; a bot sending thousands of guesses pays it on every attempt.
Challenges are HMAC-signed (they can't be forged), expire after five minutes, and are
recorded once spent (they can't be replayed). Difficulty rises for an address after
failures, so brute force gets slower the longer it runs.
"""
import hashlib
import hmac
import secrets
import time

from sqlalchemy.exc import IntegrityError

TTL = 300
BASE_BITS = 16
HARD_BITS = 20


def _sign(secret: str, body: str) -> str:
    return hmac.new(secret.encode(), body.encode(), hashlib.sha256).hexdigest()[:32]


def issue(secret: str, bits: int, clock=time.time) -> dict:
    body = f"{int(clock())}.{bits}.{secrets.token_hex(12)}"
    return {"challenge": f"{body}.{_sign(secret, body)}", "bits": bits, "expires_in": TTL}


def leading_zero_bits(digest: bytes) -> int:
    bits = 0
    for byte in digest:
        if byte == 0:
            bits += 8
            continue
        return bits + 8 - byte.bit_length()
    return bits


def verify(secret: str, proof: str, min_bits: int, factory, clock=time.time) -> bool:
    """``proof`` is ``<challenge>:<nonce>``. Returns True once per valid, unexpired, solved challenge."""
    from . import models as m
    try:
        challenge, nonce = proof.rsplit(":", 1)
        issued, bits, _rand, signature = challenge.split(".")
        issued, bits = int(issued), int(bits)
    except (ValueError, AttributeError):
        return False
    if len(nonce) > 24 or not hmac.compare_digest(signature, _sign(secret, challenge.rsplit(".", 1)[0])):
        return False
    if bits < min_bits or not 0 <= clock() - issued <= TTL:
        return False
    if leading_zero_bits(hashlib.sha256(f"{challenge}:{nonce}".encode()).digest()) < bits:
        return False
    # Spend it: the primary key makes a second use fail, even across instances.
    with factory() as db:
        db.add(m.AuthThrottle(key="pow:" + signature, bucket=issued // 900, count=1))
        try:
            db.commit()
        except IntegrityError:
            return False
    return True
