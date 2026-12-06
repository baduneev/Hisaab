import hashlib
import pytest
from fastapi.testclient import TestClient
from api import challenge as pow_check
from api import models as m
from api.main import create_app
from api.ratelimit import SharedFailureLimiter

SECRET = "test-secret"


def solve(challenge: str, bits: int) -> str:
    nonce = 0
    while pow_check.leading_zero_bits(hashlib.sha256(f"{challenge}:{nonce}".encode()).digest()) < bits:
        nonce += 1
    return f"{challenge}:{nonce}"


@pytest.fixture
def factory(tmp_path):
    engine, factory = m.database(f"sqlite:///{tmp_path}/t.db")
    m.Base.metadata.create_all(engine)
    return factory


def test_valid_proof_is_accepted_once(factory):
    c = pow_check.issue(SECRET, 8)
    proof = solve(c["challenge"], 8)
    assert pow_check.verify(SECRET, proof, 8, factory)
    assert not pow_check.verify(SECRET, proof, 8, factory), "replayed proof must fail"


def test_forged_unsolved_expired_and_weak_proofs_fail(factory):
    c = pow_check.issue(SECRET, 8)
    proof = solve(c["challenge"], 8)
    assert not pow_check.verify("other-secret", proof, 8, factory)
    assert not pow_check.verify(SECRET, proof, 12, factory), "difficulty lower than required"
    assert not pow_check.verify(SECRET, proof, 8, factory, clock=lambda: 10**12), "expired"
    assert not pow_check.verify(SECRET, "garbage", 8, factory)
    assert not pow_check.verify(SECRET, "", 8, factory)


def test_shared_limiter_counts_across_instances(factory):
    a = SharedFailureLimiter(factory, "ip", 3)
    b = SharedFailureLimiter(factory, "ip", 3)  # a second serverless instance
    a.fail("1.2.3.4"); b.fail("1.2.3.4")
    assert not a.blocked("1.2.3.4")
    b.fail("1.2.3.4")
    assert a.blocked("1.2.3.4") and b.blocked("1.2.3.4")
    a.clear("1.2.3.4")
    assert not b.blocked("1.2.3.4")
    with factory() as db:
        assert all("1.2.3.4" not in row.key for row in db.query(m.AuthThrottle))


def test_login_requires_proof_when_enabled(tmp_path):
    app = create_app(f"sqlite:///{tmp_path}/a.db", testing=True)
    m.Base.metadata.create_all(app.state.engine)
    app.state.challenge.update(enabled=True, secret=SECRET)
    client = TestClient(app)
    body = {"email": "nobody@example.com", "password": "wrong-password-123"}
    assert client.post("/api/v1/auth/login", json=body).status_code == 428
    c = client.get("/api/v1/auth/challenge").json()
    assert c["bits"] == pow_check.BASE_BITS
    proof = solve(c["challenge"], c["bits"])
    assert client.post("/api/v1/auth/login", json=body, headers={"X-Hisaab-Proof": proof}).status_code == 401
    assert client.post("/api/v1/auth/login", json=body, headers={"X-Hisaab-Proof": proof}).status_code == 428, "proof is single-use"
