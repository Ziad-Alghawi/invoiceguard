"""Login, logout, sessions, lockout and the per-IP limit (ADR-011), and that every invoice endpoint
needs a login."""

import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx2
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select, update
from sqlalchemy.orm import Session

from conftest import REVIEWER_EMAIL, REVIEWER_PASSWORD, serving
from invoiceguard_api import seed_user
from invoiceguard_api.auth import IP_LIMITED, SESSION_COOKIE, token_hash
from invoiceguard_api.main import create_app
from invoiceguard_api.models import (
    AuditEvent,
    LoginFailure,
    SecurityEvent,
    User,
    UserRole,
    UserSession,
)
from invoiceguard_api.security import LOGIN_RATE_LIMITED
from invoiceguard_api.settings import Settings, get_settings

SOME_ID = uuid.uuid4()
PROTECTED = [
    ("GET", "/invoices"),
    ("POST", "/invoices"),
    ("GET", f"/invoices/{SOME_ID}"),
    ("GET", f"/invoices/{SOME_ID}/file"),
    ("GET", f"/invoices/{SOME_ID}/audit"),
    ("POST", f"/invoices/{SOME_ID}/approve"),
    ("POST", f"/invoices/{SOME_ID}/reject"),
    ("POST", f"/invoices/{SOME_ID}/override"),
    ("POST", f"/invoices/{SOME_ID}/override/confirm"),
    ("POST", f"/invoices/{SOME_ID}/override/decline"),
    ("GET", "/auth/me"),
]
MAX_FAILURES = 5


def login(client: TestClient, email: str, password: str) -> httpx2.Response:
    return client.post("/auth/login", json={"email": email, "password": password})


def events(db_session: Session, action: str) -> list[AuditEvent]:
    db_session.expire_all()
    return list(
        db_session.scalars(
            select(AuditEvent).where(AuditEvent.action == action).order_by(AuditEvent.id)
        )
    )


def reload(db_session: Session, user: User) -> User:
    db_session.expire_all()
    loaded = db_session.get(User, user.id)
    assert loaded is not None
    return loaded


@pytest.mark.parametrize(("method", "path"), PROTECTED)
def test_without_login_every_invoice_endpoint_is_401(
    anon_client: TestClient, method: str, path: str
) -> None:
    response = anon_client.request(method, path)

    assert response.status_code == 401
    assert response.json() == {"detail": "Not logged in."}


def test_invalid_session_token_is_401(anon_client: TestClient, reviewer: User) -> None:
    anon_client.cookies.set(SESSION_COOKIE, "not-a-real-token")

    assert anon_client.get("/invoices").status_code == 401


def test_health_needs_no_login(anon_client: TestClient) -> None:
    assert anon_client.get("/health").status_code == 200


def test_login_sets_an_httponly_session_cookie(
    anon_client: TestClient, reviewer: User, db_session: Session
) -> None:
    response = login(anon_client, REVIEWER_EMAIL, REVIEWER_PASSWORD)

    assert response.status_code == 200
    assert response.json() == {
        "id": str(reviewer.id),
        "email": REVIEWER_EMAIL,
        "display_name": "Anna Becker",
        "role": "reviewer",
    }
    cookie = response.headers["set-cookie"]
    assert cookie.startswith(f"{SESSION_COOKIE}=")
    assert "HttpOnly" in cookie
    assert "SameSite=lax" in cookie
    assert "Path=/" in cookie
    # Plain http in tests and dev; prod adds Secure (next test).
    assert "Secure" not in cookie
    # Only the hash of the token is stored.
    token = anon_client.cookies[SESSION_COOKIE]
    stored = db_session.scalars(select(UserSession)).one()
    assert stored.token_hash == token_hash(token) != token

    assert anon_client.get("/auth/me").json()["email"] == REVIEWER_EMAIL
    assert anon_client.get("/invoices").status_code == 200
    [event] = events(db_session, "auth.login")
    assert (event.actor, event.user_id) == (REVIEWER_EMAIL, reviewer.id)
    assert (event.entity_type, event.entity_id) == ("user", str(reviewer.id))


def test_login_cookie_is_secure_in_prod(settings: Settings, engine: Engine, reviewer: User) -> None:
    prod = settings.model_copy(update={"env": "prod"})

    with serving(create_app(prod)) as client:
        response = login(client, REVIEWER_EMAIL, REVIEWER_PASSWORD)

    assert response.status_code == 200
    assert "Secure" in response.headers["set-cookie"]


def test_login_ignores_email_case_and_spaces(anon_client: TestClient, reviewer: User) -> None:
    response = login(anon_client, "  Anna.Becker@Example.COM ", REVIEWER_PASSWORD)

    assert response.status_code == 200


def test_wrong_password_is_401_and_audited(
    anon_client: TestClient, reviewer: User, db_session: Session
) -> None:
    response = login(anon_client, REVIEWER_EMAIL, "wrong-password")

    assert response.status_code == 401
    assert response.json() == {"detail": "Wrong email or password."}
    assert SESSION_COOKIE not in anon_client.cookies
    assert reload(db_session, reviewer).failed_logins == 1
    [event] = events(db_session, "auth.login_failed")
    # Not authenticated, so not attributed to the user; the password is never stored.
    assert (event.actor, event.user_id) == ("anonymous", None)
    assert (event.entity_id, event.reason) == (str(reviewer.id), "wrong_password")
    assert "wrong-password" not in str(event.details)


def test_unknown_email_gets_the_same_reply(
    anon_client: TestClient, reviewer: User, db_session: Session
) -> None:
    response = login(anon_client, "nobody@example.com", REVIEWER_PASSWORD)

    assert response.status_code == 401
    assert response.json() == {"detail": "Wrong email or password."}
    [event] = events(db_session, "auth.login_failed")
    assert (event.entity_id, event.reason) == ("unknown", "unknown_email")
    assert event.details == {"email": "nobody@example.com"}


def test_empty_credentials_are_422(anon_client: TestClient) -> None:
    assert login(anon_client, "", "").status_code == 422


def test_repeated_failures_lock_the_account(
    anon_client: TestClient, reviewer: User, db_session: Session
) -> None:
    for _ in range(MAX_FAILURES):
        assert login(anon_client, REVIEWER_EMAIL, "wrong-password").status_code == 401

    # Locked: even the right password is refused, and it is not checked.
    response = login(anon_client, REVIEWER_EMAIL, REVIEWER_PASSWORD)

    assert response.status_code == 429
    assert 0 < int(response.headers["retry-after"]) <= 15 * 60
    assert SESSION_COOKIE not in anon_client.cookies
    user = reload(db_session, reviewer)
    assert user.locked_until is not None
    assert user.locked_until > datetime.now(UTC)
    [locked] = events(db_session, "auth.locked")
    assert (locked.actor, locked.reason) == ("system", "5 failed logins in a row")
    reasons = [event.reason for event in events(db_session, "auth.login_failed")]
    assert reasons == ["wrong_password"] * MAX_FAILURES + ["locked"]


def test_login_works_again_after_the_lockout(
    anon_client: TestClient, reviewer: User, db_session: Session
) -> None:
    for _ in range(MAX_FAILURES):
        login(anon_client, REVIEWER_EMAIL, "wrong-password")
    db_session.execute(update(User).values(locked_until=datetime.now(UTC) - timedelta(seconds=1)))
    db_session.commit()

    response = login(anon_client, REVIEWER_EMAIL, REVIEWER_PASSWORD)

    assert response.status_code == 200
    user = reload(db_session, reviewer)
    assert (user.failed_logins, user.locked_until) == (0, None)


@pytest.fixture
def demo_settings(settings: Settings, approver: User) -> Settings:
    """Demo mode with the approver as a seeded demo account; the reviewer is a normal one."""
    return settings.model_copy(
        update={"demo_mode": True, "seed_approver_email": f" {approver.email.upper()} "}
    )


def test_demo_mode_does_not_lock_a_demo_account(
    demo_settings: Settings, approver: User, db_session: Session
) -> None:
    failures = MAX_FAILURES + 1
    with TestClient(create_app(demo_settings)) as client:
        for _ in range(failures):
            assert login(client, approver.email, "wrong-password").status_code == 401
        assert login(client, approver.email, REVIEWER_PASSWORD).status_code == 200

    reasons = [event.reason for event in events(db_session, "auth.login_failed")]
    assert reasons == ["wrong_password"] * failures
    assert events(db_session, "auth.locked") == []


def test_demo_mode_ignores_an_earlier_lock_of_a_demo_account(
    demo_settings: Settings, approver: User, db_session: Session
) -> None:
    db_session.execute(update(User).values(locked_until=datetime.now(UTC) + timedelta(minutes=5)))
    db_session.commit()

    with TestClient(create_app(demo_settings)) as client:
        assert login(client, approver.email, REVIEWER_PASSWORD).status_code == 200

    assert reload(db_session, approver).locked_until is None


def test_demo_mode_still_locks_a_normal_account(
    demo_settings: Settings, reviewer: User, db_session: Session
) -> None:
    with TestClient(create_app(demo_settings)) as client:
        for _ in range(MAX_FAILURES):
            login(client, REVIEWER_EMAIL, "wrong-password")
        assert login(client, REVIEWER_EMAIL, REVIEWER_PASSWORD).status_code == 429

    assert reload(db_session, reviewer).locked_until is not None


def test_outside_demo_mode_a_demo_account_is_locked(
    demo_settings: Settings, approver: User, db_session: Session
) -> None:
    settings = demo_settings.model_copy(update={"demo_mode": False})
    with TestClient(create_app(settings)) as client:
        for _ in range(MAX_FAILURES):
            login(client, approver.email, "wrong-password")
        assert login(client, approver.email, REVIEWER_PASSWORD).status_code == 429

    assert reload(db_session, approver).locked_until is not None


def test_successful_login_resets_the_failure_count(
    anon_client: TestClient, reviewer: User, db_session: Session
) -> None:
    for _ in range(MAX_FAILURES - 1):
        login(anon_client, REVIEWER_EMAIL, "wrong-password")
    assert login(anon_client, REVIEWER_EMAIL, REVIEWER_PASSWORD).status_code == 200

    # A new run of failures starts at zero, so one more is not a lockout.
    assert login(anon_client, REVIEWER_EMAIL, "wrong-password").status_code == 401
    assert reload(db_session, reviewer).locked_until is None


def test_logout_ends_the_session_on_the_server(
    client: TestClient, reviewer: User, session_token: str, db_session: Session
) -> None:
    response = client.post("/auth/logout")

    assert response.status_code == 204
    assert f'{SESSION_COOKIE}=""' in response.headers["set-cookie"]
    assert db_session.scalars(select(UserSession)).all() == []
    [event] = events(db_session, "auth.logout")
    assert (event.actor, event.user_id) == (REVIEWER_EMAIL, reviewer.id)
    # A copy of the old cookie is useless now.
    client.cookies.set(SESSION_COOKIE, session_token)
    assert client.get("/auth/me").status_code == 401


def test_logout_without_session_does_nothing(anon_client: TestClient, db_session: Session) -> None:
    assert anon_client.post("/auth/logout").status_code == 204
    assert events(db_session, "auth.logout") == []


def test_expired_session_is_401(client: TestClient, db_session: Session) -> None:
    db_session.execute(
        update(UserSession).values(expires_at=datetime.now(UTC) - timedelta(seconds=1))
    )
    db_session.commit()

    assert client.get("/invoices").status_code == 401


def test_login_removes_expired_sessions(
    anon_client: TestClient, session_token: str, db_session: Session
) -> None:
    db_session.execute(
        update(UserSession).values(expires_at=datetime.now(UTC) - timedelta(seconds=1))
    )
    db_session.commit()

    login(anon_client, REVIEWER_EMAIL, REVIEWER_PASSWORD)

    db_session.expire_all()
    stored = db_session.scalars(select(UserSession.token_hash)).all()
    assert token_hash(session_token) not in stored
    assert len(stored) == 1


# --- Seeding users from the environment -------------------------------------------------------


def test_upsert_user_creates_then_resets_a_user(db_session: Session, engine: Engine) -> None:
    created = seed_user.upsert_user(db_session, "Bob@Example.com", "Bob", "first-password-1")
    db_session.commit()
    created.failed_logins = 3
    created.locked_until = datetime.now(UTC) + timedelta(minutes=5)
    db_session.commit()

    updated = seed_user.upsert_user(db_session, "bob@example.com", "Bob B.", "second-password")
    db_session.commit()

    assert updated.id == created.id
    assert (updated.email, updated.display_name) == ("bob@example.com", "Bob B.")
    assert (updated.failed_logins, updated.locked_until) == (0, None)
    assert updated.password_hash.startswith("$argon2id$")
    actions = [event.action for event in db_session.scalars(select(AuditEvent))]
    assert actions == ["user.created", "user.updated"]


# Made up for the tests only.
SEED_PASSWORD = "a-long-demo-password"  # pragma: allowlist secret
APPROVER_PASSWORD = "another-long-password"  # pragma: allowlist secret


@pytest.fixture(autouse=True)
def no_seed_env_from_the_shell(monkeypatch: pytest.MonkeyPatch) -> None:
    """`make test` exports the developer's seed variables; these tests set their own."""
    for name in ("ROLE", "NAME"):
        monkeypatch.delenv(f"INVOICEGUARD_SEED_USER_{name}", raising=False)
    for name in ("EMAIL", "PASSWORD", "NAME"):
        monkeypatch.delenv(f"INVOICEGUARD_SEED_APPROVER_{name}", raising=False)


def run_seed_user(monkeypatch: pytest.MonkeyPatch, database_url: str, **env: str) -> None:
    monkeypatch.setenv("INVOICEGUARD_DATABASE_URL", database_url)
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    get_settings.cache_clear()
    try:
        seed_user.main()
    finally:
        get_settings.cache_clear()


def test_seed_user_sets_the_role(engine: Engine, db_session: Session) -> None:
    user = seed_user.upsert_user(
        db_session, "erik@example.com", "Erik", SEED_PASSWORD, UserRole.APPROVER
    )
    db_session.commit()

    assert user.role is UserRole.APPROVER
    event = db_session.scalars(select(AuditEvent)).one()
    assert event.details == {"email": "erik@example.com", "role": "approver"}

    again = seed_user.upsert_user(db_session, "erik@example.com", "Erik", SEED_PASSWORD)
    assert again.role is UserRole.REVIEWER


def test_seed_user_seeds_a_reviewer_and_an_approver(
    anon_client: TestClient, monkeypatch: pytest.MonkeyPatch, database_url: str
) -> None:
    run_seed_user(
        monkeypatch,
        database_url,
        INVOICEGUARD_SEED_USER_EMAIL="rita@example.com",
        INVOICEGUARD_SEED_USER_PASSWORD=SEED_PASSWORD,
        INVOICEGUARD_SEED_APPROVER_EMAIL="paul@example.com",
        INVOICEGUARD_SEED_APPROVER_PASSWORD=APPROVER_PASSWORD,
    )

    reviewer = login(anon_client, "rita@example.com", SEED_PASSWORD).json()
    approver = login(anon_client, "paul@example.com", APPROVER_PASSWORD).json()
    assert (reviewer["role"], reviewer["display_name"]) == ("reviewer", "Demo Reviewer")
    assert (approver["role"], approver["display_name"]) == ("approver", "Demo Approver")


def test_seed_user_role_comes_from_the_environment(
    anon_client: TestClient, monkeypatch: pytest.MonkeyPatch, database_url: str
) -> None:
    run_seed_user(
        monkeypatch,
        database_url,
        INVOICEGUARD_SEED_USER_EMAIL="sven@example.com",
        INVOICEGUARD_SEED_USER_PASSWORD=SEED_PASSWORD,
        INVOICEGUARD_SEED_USER_ROLE="approver",
    )

    response = login(anon_client, "sven@example.com", SEED_PASSWORD)
    assert response.json()["role"] == "approver"


@pytest.mark.parametrize(
    ("env", "expected"),
    [
        ({"INVOICEGUARD_SEED_USER_ROLE": "admin"}, "INVOICEGUARD_SEED_USER_ROLE"),
        ({"INVOICEGUARD_SEED_APPROVER_EMAIL": "paul@example.com"}, "APPROVER_PASSWORD"),
        (
            {
                "INVOICEGUARD_SEED_APPROVER_EMAIL": "Rita@Example.com",
                "INVOICEGUARD_SEED_APPROVER_PASSWORD": APPROVER_PASSWORD,
            },
            "must differ",
        ),
    ],
)
def test_seed_user_refuses_a_bad_role_or_approver(
    monkeypatch: pytest.MonkeyPatch,
    database_url: str,
    tmp_path: Path,
    env: dict[str, str],
    expected: str,
) -> None:
    monkeypatch.chdir(tmp_path)
    with pytest.raises(SystemExit) as exit_info:
        run_seed_user(
            monkeypatch,
            database_url,
            INVOICEGUARD_SEED_USER_EMAIL="rita@example.com",
            INVOICEGUARD_SEED_USER_PASSWORD=SEED_PASSWORD,
            **env,
        )

    assert expected in str(exit_info.value)
    assert APPROVER_PASSWORD not in str(exit_info.value)


def test_seeded_user_can_log_in(
    anon_client: TestClient, db_session: Session, monkeypatch: pytest.MonkeyPatch, database_url: str
) -> None:
    monkeypatch.setenv("INVOICEGUARD_DATABASE_URL", database_url)
    monkeypatch.setenv("INVOICEGUARD_SEED_USER_EMAIL", "carla@example.com")
    monkeypatch.setenv("INVOICEGUARD_SEED_USER_PASSWORD", "a-long-demo-password")
    monkeypatch.setenv("INVOICEGUARD_SEED_USER_NAME", "Carla")
    get_settings.cache_clear()
    try:
        seed_user.main()
    finally:
        get_settings.cache_clear()

    response = login(anon_client, "carla@example.com", "a-long-demo-password")
    assert response.status_code == 200
    assert response.json()["display_name"] == "Carla"


def test_seed_user_refuses_a_short_password_without_printing_it(
    monkeypatch: pytest.MonkeyPatch, database_url: str, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("INVOICEGUARD_DATABASE_URL", database_url)
    monkeypatch.setenv("INVOICEGUARD_SEED_USER_EMAIL", "dora@example.com")
    monkeypatch.setenv("INVOICEGUARD_SEED_USER_PASSWORD", "short-pw")
    get_settings.cache_clear()
    try:
        with pytest.raises(SystemExit) as exit_info:
            seed_user.main()
    finally:
        get_settings.cache_clear()

    message = str(exit_info.value)
    assert "INVOICEGUARD_SEED_USER_PASSWORD" in message
    assert "short-pw" not in message


def test_seed_user_needs_email_and_password(
    monkeypatch: pytest.MonkeyPatch, database_url: str, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("INVOICEGUARD_DATABASE_URL", database_url)
    monkeypatch.delenv("INVOICEGUARD_SEED_USER_EMAIL", raising=False)
    monkeypatch.delenv("INVOICEGUARD_SEED_USER_PASSWORD", raising=False)
    get_settings.cache_clear()
    try:
        with pytest.raises(SystemExit) as exit_info:
            seed_user.main()
    finally:
        get_settings.cache_clear()

    assert "INVOICEGUARD_SEED_USER_EMAIL, INVOICEGUARD_SEED_USER_PASSWORD" in str(exit_info.value)


# --- Per-IP login limit (R4-2) -----------------------------------------------------------------

IP_LIMIT = 3
CLIENT = "203.0.113.5"
OTHER_CLIENT = "198.51.100.7"


def limited_client(settings: Settings, *, behind_proxy: bool = True) -> TestClient:
    """An app with a small per-IP limit. TestClient connects from the host "testclient";
    behind_proxy trusts it as the proxy, so X-Forwarded-For names the client."""
    update: dict[str, object] = {"login_ip_max_failures": IP_LIMIT}
    if behind_proxy:
        update["trusted_proxies"] = ["testclient"]
    return TestClient(create_app(settings.model_copy(update=update)))


def login_from(
    client: TestClient, forwarded_for: str, email: str, password: str
) -> httpx2.Response:
    return client.post(
        "/auth/login",
        json={"email": email, "password": password},
        headers={"X-Forwarded-For": forwarded_for},
    )


def stored_failures(db_session: Session) -> list[str]:
    db_session.expire_all()
    return list(db_session.scalars(select(LoginFailure.client_ip).order_by(LoginFailure.id)))


def test_one_address_gets_429_while_others_still_log_in(
    settings: Settings, engine: Engine, reviewer: User, db_session: Session
) -> None:
    with limited_client(settings) as client:
        # Different accounts, one address: the per-account lockout never triggers.
        for attempt in range(IP_LIMIT):
            response = login_from(client, CLIENT, f"guess{attempt}@example.com", "x")
            assert response.status_code == 401

        refused = login_from(client, CLIENT, REVIEWER_EMAIL, REVIEWER_PASSWORD)
        other = login_from(client, OTHER_CLIENT, REVIEWER_EMAIL, REVIEWER_PASSWORD)

    assert refused.status_code == 429
    assert refused.json() == {"detail": IP_LIMITED}
    assert 1 <= int(refused.headers["Retry-After"]) <= 15 * 60
    # Refused before the account: no session, no counted failure, the account untouched.
    assert other.status_code == 200
    assert stored_failures(db_session) == [CLIENT] * IP_LIMIT
    assert reload(db_session, reviewer).failed_logins == 0
    db_session.expire_all()
    [event] = db_session.scalars(
        select(SecurityEvent).where(SecurityEvent.type == LOGIN_RATE_LIMITED)
    ).all()
    assert event.details == {"email": REVIEWER_EMAIL}
    assert CLIENT not in str(event.details)


def test_a_spoofed_forwarded_for_from_an_untrusted_peer_is_ignored(
    settings: Settings, engine: Engine, reviewer: User, db_session: Session
) -> None:
    """Without trusted proxies the header is ignored: a new fake address per attempt does not
    escape the limit."""
    with limited_client(settings, behind_proxy=False) as client:
        for attempt in range(IP_LIMIT):
            login_from(client, f"192.0.2.{attempt}", REVIEWER_EMAIL, "wrong-password")
        refused = login_from(client, "192.0.2.99", REVIEWER_EMAIL, REVIEWER_PASSWORD)

    assert refused.status_code == 429
    assert stored_failures(db_session) == ["testclient"] * IP_LIMIT


def test_behind_a_proxy_a_spoofed_left_part_of_the_header_is_ignored(
    settings: Settings, engine: Engine, db_session: Session
) -> None:
    """The proxy appends the address it saw; whatever the client put before it does not count."""
    with limited_client(settings) as client:
        for attempt in range(IP_LIMIT):
            login_from(client, f"192.0.2.{attempt}, {CLIENT}", "nobody@example.com", "x")
        refused = login_from(client, f"192.0.2.99, {CLIENT}", "nobody@example.com", "x")

    assert refused.status_code == 429
    assert stored_failures(db_session) == [CLIENT] * IP_LIMIT


def add_failures(engine: Engine, client_ip: str, *ages: timedelta) -> None:
    now = datetime.now(UTC)
    with Session(engine) as session:
        session.add_all(LoginFailure(client_ip=client_ip, at=now - age) for age in ages)
        session.commit()


def test_retry_after_is_when_the_address_drops_below_the_limit(
    settings: Settings, engine: Engine, db_session: Session
) -> None:
    minutes = [timedelta(minutes=m) for m in (14, 5, 1)]
    add_failures(engine, CLIENT, *minutes)
    # Outside the 15-minute window: ignored, and deleted by the next login.
    add_failures(engine, OTHER_CLIENT, timedelta(minutes=20))

    with limited_client(settings) as client:
        refused = login_from(client, CLIENT, "nobody@example.com", "x")

    assert refused.status_code == 429
    # The 14-minute-old failure leaves the window in about a minute.
    assert 50 <= int(refused.headers["Retry-After"]) <= 61
    assert stored_failures(db_session) == [CLIENT] * IP_LIMIT


def test_without_a_limit_no_address_is_refused(
    settings: Settings, engine: Engine, db_session: Session
) -> None:
    add_failures(engine, "testclient", *[timedelta(minutes=1)] * 50)
    unlimited = settings.model_copy(update={"login_ip_max_failures": None})

    with serving(create_app(unlimited)) as client:
        assert login(client, "nobody@example.com", "x").status_code == 401
