from fastapi.testclient import TestClient

from api.ratelimit import FailureLimiter

OWNER = {"email": "owner@test.np", "password": "Test-password-2026!"}


class Clock:
    def __init__(self):
        self.now = 1_000_000.0

    def __call__(self):
        return self.now


def browser(client, address="203.0.113.7"):
    """A separate cookie jar whose requests come from the given client address."""
    return TestClient(client.app, client=(address, 50000))


def sign_in(c, email, password):
    return c.post("/api/v1/auth/login", json={"email": email, "password": password}).status_code


def test_limiter_counts_failures_per_window_and_clears():
    clock = Clock()
    limiter = FailureLimiter(3, window=900, clock=clock)
    for _ in range(3):
        assert not limiter.blocked("a")
        limiter.fail("a")
    assert limiter.blocked("a") and not limiter.blocked("b")
    assert 0 < limiter.retry_after() <= 901
    clock.now += 900
    assert not limiter.blocked("a")  # a new window starts fresh
    limiter.fail("a")
    limiter.clear("a")
    assert not limiter.blocked("a")


def test_limiter_memory_stays_bounded():
    clock = Clock()
    limiter = FailureLimiter(3, clock=clock, max_keys=100)
    for i in range(100):
        limiter.fail(f"old-{i}")
    clock.now += 900
    limiter.fail("new")
    assert len(limiter.counts) == 1


def test_successful_sign_ins_never_count(client):
    office = browser(client)
    for _ in range(40):
        assert sign_in(office, **OWNER) == 200


def test_one_account_locks_after_ten_failures_from_anywhere(client):
    for i in range(10):
        assert sign_in(browser(client, f"198.51.100.{i}"), OWNER["email"], "wrong-password-1") == 401
    assert sign_in(browser(client, "198.51.100.200"), **OWNER) == 429
    client.post("/api/v1/users", json={"name": "Desk Staff", "email": "desk@test.np", "password": "Desk-password-2026!", "role": "Sales"})
    assert sign_in(browser(client, "198.51.100.0"), "desk@test.np", "Desk-password-2026!") == 200


def test_success_clears_the_account_count(client):
    c = browser(client)
    for _ in range(2):
        for _ in range(9):
            assert sign_in(c, OWNER["email"], "wrong-password-1") == 401
        assert sign_in(c, **OWNER) == 200


def test_one_address_locks_after_thirty_failures(client):
    guesser, neighbour = browser(client, "192.0.2.10"), browser(client, "192.0.2.11")
    for i in range(30):
        assert sign_in(guesser, f"guess{i}@test.np", "wrong-password-1") == 401
    r = guesser.post("/api/v1/auth/login", json=OWNER)
    assert r.status_code == 429 and int(r.headers["Retry-After"]) > 0
    assert sign_in(neighbour, **OWNER) == 200


def test_wrong_current_password_is_limited_per_user(client):
    for _ in range(10):
        assert client.post("/api/v1/me/password", json={"current_password": "wrong-password-1", "new_password": "Brand-new-pass-2026!"}).status_code == 400
    assert client.post("/api/v1/me/password", json={"current_password": OWNER["password"], "new_password": "Brand-new-pass-2026!"}).status_code == 429


def test_https_origin_is_accepted_when_the_request_is_https(client):
    # Behind the proxy, uvicorn turns X-Forwarded-Proto into the request scheme.
    secure = TestClient(client.app, base_url="https://accounting.example.com")
    assert secure.post("/api/v1/auth/login", json=OWNER, headers={"Origin": "https://accounting.example.com"}).status_code == 200
    plain = TestClient(client.app, base_url="http://accounting.example.com")
    assert plain.post("/api/v1/auth/login", json=OWNER, headers={"Origin": "https://accounting.example.com"}).status_code == 403
