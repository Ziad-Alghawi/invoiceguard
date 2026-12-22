"""Application settings, read from environment variables prefixed with INVOICEGUARD_."""

from decimal import Decimal
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal

from pydantic import AnyHttpUrl, Field, PostgresDsn, SecretStr, UrlConstraints, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from invoiceguard_api.llm import ReasoningEffort
from invoiceguard_api.mailer import SmtpSecurity

Environment = Literal["dev", "test", "prod"]
LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR"]

# Only the psycopg 3 driver is installed, so the URL must name it explicitly.
DatabaseUrl = Annotated[PostgresDsn, UrlConstraints(allowed_schemes=["postgresql+psycopg"])]

MIB = 1024 * 1024


class Settings(BaseSettings):
    # An empty variable counts as unset, so Compose can pass `${VAR:-}` for optional settings.
    model_config = SettingsConfigDict(
        env_prefix="INVOICEGUARD_", extra="ignore", env_ignore_empty=True
    )

    env: Environment = "dev"
    log_level: LogLevel = "INFO"
    database_url: DatabaseUrl
    storage_dir: Path = Path("data/uploads")
    max_upload_bytes: int = Field(default=10 * MIB, gt=0)
    # Uploads per user in the last hour, counted from the audit log; more get 429. Unset: no limit.
    upload_max_per_hour: int | None = Field(default=None, gt=0)
    # KoSIT validator service (ADR-009). Unset: the KoSIT check is skipped, nothing else changes.
    validator_url: AnyHttpUrl | None = None
    validator_timeout_seconds: float = Field(default=20.0, gt=0)
    # EU VIES REST service for the seller's VAT ID (ADR-033), for example
    # https://ec.europa.eu/taxation_customs/vies/rest-api/. Unset: no VIES check at all.
    vies_url: AnyHttpUrl | None = None
    vies_timeout_seconds: float = Field(default=10.0, gt=0)
    # How long a valid or invalid answer is reused before VIES is asked again.
    vies_cache_days: int = Field(default=7, gt=0)
    # KoSIT XRechnung visualization, the validator container's second port (ADR-029). Unset: the
    # readable XRechnung view answers 503, nothing else changes.
    visualization_url: AnyHttpUrl | None = None
    visualization_timeout_seconds: float = Field(default=10.0, gt=0)
    # LLM extraction of plain PDFs (ADR-004, ADR-010). No key: PDFs stay `awaiting_extraction`.
    llm_api_key: SecretStr | None = None
    # A LiteLLM model string; its price must be in LiteLLM's price table (ADR-004).
    extraction_model: str = "gemini/gemini-3.8-flash"
    # Thinking tokens are billed as output; `low` is the lowest level Gemini 3.8 Flash accepts in
    # the pinned LiteLLM version (`minimal` is sent as `low`), see ADR-010.
    extraction_reasoning_effort: ReasoningEffort = "low"
    llm_timeout_seconds: float = Field(default=120.0, gt=0)
    # Fields extracted with a lower confidence get a `low_confidence` check result. 0.9 because the
    # R3-2 eval found most wrong fields at 0.8 to 0.9 (ADR-019).
    extraction_confidence_threshold: Decimal = Field(default=Decimal("0.9"), ge=0, le=1)
    # Spending cap per UTC day in US dollars, summed from `model_calls`. Once reached, PDFs wait in
    # `awaiting_extraction` until a later restart (ADR-014). Unset: no cap.
    llm_daily_budget_usd: Decimal | None = Field(default=None, gt=0)
    # Booking suggestions (ADR-020): a LiteLLM embedding model whose vectors have the size of the
    # `embeddings.vector` column (768). Changing it means running `invoiceguard-index` again.
    embedding_model: str = "gemini/gemini-embedding-001"
    # The rulebook's Markdown files (docs/rulebook), indexed by `invoiceguard-index`; the api
    # image has them at /app/rulebook. Unset: the index leaves the rulebook as it is.
    rulebook_dir: Path | None = None
    # Exception agent (ADR-018): investigates blocked invoices with the read-only MCP servers
    # (ADR-017). It runs only with a model key and the three MCP URLs; otherwise the
    # "Investigate" button shows a recorded run where one exists.
    mcp_erp_url: AnyHttpUrl | None = None
    mcp_registry_url: AnyHttpUrl | None = None
    mcp_history_url: AnyHttpUrl | None = None
    mcp_timeout_seconds: float = Field(default=10.0, gt=0)
    # A LiteLLM model string; unset: the extraction model.
    agent_model: str | None = None
    agent_reasoning_effort: ReasoningEffort = "low"
    # Limits per run; reaching one stops the run cleanly ("stopped" with the reason).
    agent_max_steps: int = Field(default=8, ge=1, le=20)
    agent_max_tool_calls: int = Field(default=12, ge=1, le=50)
    agent_timeout_seconds: float = Field(default=90.0, gt=0)
    # US dollars per invoice, summed over every agent call ever made for it.
    agent_cost_cap_usd: Decimal = Field(default=Decimal("0.05"), gt=0)
    # Investigate every invoice that processing leaves `blocked` (when the agent can run).
    agent_auto_investigate: bool = True
    # How long a decision waits for a run or another decision on the same invoice before it
    # answers 409 (R4-2); an LLM extraction can hold the invoice for minutes.
    decision_lock_timeout_ms: int = Field(default=2000, gt=0)
    # Job queue and worker (ADR-030). A failed attempt waits `job_backoff_seconds`, doubled after
    # each further one, until `job_max_attempts`; then the job is `failed` for approvers to see.
    job_max_attempts: int = Field(default=3, ge=1, le=10)
    job_backoff_seconds: float = Field(default=30.0, ge=0)
    # A running job's lease; longer than the slowest job (an extraction with its retry, 2 x the
    # LLM timeout). A worker stopped mid-job gives its job up after this.
    job_lease_seconds: float = Field(default=600.0, gt=0)
    # How long an idle worker waits before it looks for due jobs again.
    worker_poll_seconds: float = Field(default=1.0, gt=0)
    # The worker's Prometheus metrics (ADR-025) on this port; unset: none.
    worker_metrics_port: int | None = Field(default=None, ge=1, le=65535)
    # Touched after every loop, for the worker's liveness probe.
    worker_heartbeat_path: Path = Path("/tmp/invoiceguard-worker.alive")
    # Mail inbox (ADR-031): the worker polls this IMAP mailbox. Unset host: no inbox.
    imap_host: str | None = None
    imap_port: int = Field(default=993, ge=1, le=65535)
    # "ssl" (IMAPS, port 993) or "starttls"; "none" sends the password in clear text and is
    # refused in prod (only for the local test mail server).
    imap_security: Literal["ssl", "starttls", "none"] = "ssl"
    imap_user: str | None = None
    imap_password: SecretStr | None = None
    imap_folder: str = "INBOX"
    imap_poll_seconds: float = Field(default=60.0, gt=0)
    imap_timeout_seconds: float = Field(default=30.0, gt=0)
    # Mails per poll; the rest wait for the next one.
    imap_batch_size: int = Field(default=50, ge=1, le=500)
    # A larger mail is not downloaded: only its headers are read and stored as `too_large`.
    mail_max_bytes: int = Field(default=25 * MIB, gt=0)
    # Attachments read per mail; the rest are `refused`.
    mail_max_attachments: int = Field(default=20, ge=1, le=100)
    # The receiving mail server's name in its Authentication-Results headers (RFC 8601). Set,
    # only its header counts; unset, the topmost one (servers add theirs on top).
    mail_authserv_id: str | None = None
    # Mail sorting (P2): the one model call for mails the rules cannot place. Unset model: the
    # extraction model.
    mail_sorting_model: str | None = None
    mail_sorting_reasoning_effort: ReasoningEffort = "low"
    # "Send sample mail" (ADR-031): packaged sample mails go through the same inbox code. On
    # the demo, which runs no mail server.
    mail_samples: bool = False
    # Outgoing mail to the app's own users (ADR-038): the daily Skonto reminder. Unset host:
    # nothing is sent. "none" is for the local test mail server and is refused in prod.
    smtp_host: str | None = None
    smtp_port: int = Field(default=587, ge=1, le=65535)
    smtp_security: SmtpSecurity = "starttls"
    smtp_user: str | None = None
    smtp_password: SecretStr | None = None
    smtp_timeout_seconds: float = Field(default=30.0, gt=0)
    mail_from: str | None = None
    # The web app's address, for the link in a reminder; unset: no link.
    web_url: AnyHttpUrl | None = None
    # A discount that ends within this many days is worth a reminder.
    skonto_reminder_days: int = Field(default=3, ge=0, le=60)
    # Login sessions (ADR-011): fixed lifetime, then log in again.
    session_ttl_minutes: int = Field(default=8 * 60, gt=0)
    # This many failed logins in a row lock the account for `login_lockout_minutes`.
    login_max_failures: int = Field(default=5, gt=0)
    login_lockout_minutes: int = Field(default=15, gt=0)
    # Per client address (R4-2): this many failed logins within the window, for any accounts,
    # and the address gets 429 until the oldest of them leaves the window. Unset: no limit.
    login_ip_max_failures: int | None = Field(default=20, gt=0)
    login_ip_window_minutes: int = Field(default=15, gt=0)
    # Proxies whose X-Forwarded-For the api believes (addresses or networks, as JSON, for
    # example ["172.16.0.0/12"]); the client is the right-most address that is not one of them.
    # Empty: the header is ignored and the client is the connecting address.
    trusted_proxies: list[str] = []
    # DATEV-style booking export (ADR-013). The defaults are placeholders for a demo client on
    # SKR03; a real export needs the numbers and accounts the tax advisor uses for the client.
    datev_advisor_number: int = Field(default=1001, ge=1001, le=9_999_999)
    datev_client_number: int = Field(default=1, ge=1, le=99_999)
    # First month of the fiscal year; DATEV accepts one fiscal year per file.
    datev_fiscal_year_start_month: int = Field(default=1, ge=1, le=12)
    datev_account_length: int = Field(default=4, ge=4, le=8)
    datev_chart_of_accounts: Literal["03", "04"] = "03"
    # Konto: the creditor (supplier) account. One collective creditor until suppliers get their
    # own creditor numbers.
    datev_creditor_account: str = Field(default="70000", pattern=r"^\d{5,9}$")
    # Gegenkonto when the reviewer chose no accounts (ADR-020), or chose several and the lines do
    # not add up to the totals (ADR-013): the expense account, not an automatic tax account (the
    # BU key adds the tax). SKR03 4900 "Sonstige betriebliche Aufwendungen".
    datev_expense_account: str = Field(default="4900", pattern=r"^\d{4,8}$")
    # Input VAT rate -> BU key (SKR03: 9 = 19 % Vorsteuer, 8 = 7 % Vorsteuer). Set as JSON in
    # the environment, for example {"19": "9", "7": "8"}.
    datev_tax_keys: dict[Decimal, Annotated[str, Field(pattern=r"^\d{1,4}$")]] = {
        Decimal(19): "9",
        Decimal(7): "8",
    }

    # The public demo (ADR-014): allows `invoiceguard-demo-reset`, which deletes every invoice,
    # and refuses PDF uploads without embedded e-invoice XML (no visitor PDF goes to a model).
    demo_mode: bool = False
    # The seeded demo accounts, from the variables `invoiceguard-seed-user` reads (never their
    # passwords). In demo mode they are not locked after failed logins (ADR-042).
    seed_user_email: str | None = None
    seed_approver_email: str | None = None

    @model_validator(mode="after")
    def _imap_complete(self) -> "Settings":
        if self.imap_host is None:
            return self
        if self.imap_user is None or self.imap_password is None:
            raise ValueError("INVOICEGUARD_IMAP_HOST needs INVOICEGUARD_IMAP_USER and _PASSWORD.")
        if self.imap_security == "none" and self.env == "prod":
            raise ValueError("INVOICEGUARD_IMAP_SECURITY=none sends the password in clear text.")
        return self

    @model_validator(mode="after")
    def _smtp_complete(self) -> "Settings":
        if self.smtp_host is None:
            return self
        if self.mail_from is None:
            raise ValueError("INVOICEGUARD_SMTP_HOST needs INVOICEGUARD_MAIL_FROM.")
        if (self.smtp_user is None) != (self.smtp_password is None):
            raise ValueError("Set INVOICEGUARD_SMTP_USER and _PASSWORD together, or neither.")
        if self.smtp_security == "none" and self.env == "prod":
            raise ValueError("INVOICEGUARD_SMTP_SECURITY=none sends mail in clear text.")
        return self

    @property
    def inbox_enabled(self) -> bool:
        return self.imap_host is not None

    @property
    def secure_cookies(self) -> bool:
        """Session cookies only over HTTPS in prod; dev and test run on plain http://localhost."""
        return self.env == "prod"


@lru_cache
def get_settings() -> Settings:
    return Settings()
