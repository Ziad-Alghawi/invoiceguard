"""What the api and the worker work with (ADR-030): the database, the file storage, the KoSIT
validator and, with a model key, the PDF extractor, the embedder and the exception agent. Built
once per process from the settings; tests pass fake model clients and tools.
"""

import logging
import uuid
from dataclasses import dataclass

from pydantic import AnyHttpUrl
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from invoiceguard_api.agent.loop import ExceptionAgent, Limits
from invoiceguard_api.agent.schema import Server
from invoiceguard_api.agent.tools import AgentTools, McpTools
from invoiceguard_api.checks import KositValidator
from invoiceguard_api.db import make_engine, make_session_factory
from invoiceguard_api.extraction import PdfExtractor
from invoiceguard_api.inbox.sorting import MailSorter
from invoiceguard_api.jobs import QueueSettings, enqueue
from invoiceguard_api.llm import Embedder, LLMClient
from invoiceguard_api.mailer import Mailer, SmtpMailer
from invoiceguard_api.metrics_rows import count_committed_rows
from invoiceguard_api.models import Invoice, InvoiceStatus, JobKind
from invoiceguard_api.processing import Services
from invoiceguard_api.settings import Settings
from invoiceguard_api.storage import FileStorage
from invoiceguard_api.vies import ViesClient

logger = logging.getLogger(__name__)


def make_llm_client(settings: Settings, llm_client: LLMClient | None) -> LLMClient | None:
    """The given client (tests), a LiteLLM client when an API key is set, else None."""
    if llm_client is not None or settings.llm_api_key is None:
        return llm_client
    # Imported here: LiteLLM takes seconds to import and is not needed without a key.
    from invoiceguard_api.llm.litellm_client import LiteLLMClient

    return LiteLLMClient(settings.llm_api_key.get_secret_value(), settings.llm_timeout_seconds)


def make_embedder(settings: Settings, embedder: Embedder | None) -> Embedder | None:
    """The given embedder (tests, evals), a LiteLLM client when an API key is set, else None:
    booking suggestions then use the text match for lines without a stored vector (ADR-020)."""
    if embedder is not None or settings.llm_api_key is None:
        return embedder
    from invoiceguard_api.llm.litellm_client import LiteLLMClient

    return LiteLLMClient(settings.llm_api_key.get_secret_value(), settings.llm_timeout_seconds)


def make_extractor(settings: Settings, llm_client: LLMClient | None) -> PdfExtractor | None:
    """The PDF extractor, or None without an API key: plain PDFs then wait (ADR-010)."""
    llm_client = make_llm_client(settings, llm_client)
    if llm_client is None:
        logger.info("LLM extraction is off: INVOICEGUARD_LLM_API_KEY is not set")
        return None
    return PdfExtractor(
        llm_client,
        settings.extraction_model,
        settings.extraction_confidence_threshold,
        settings.extraction_reasoning_effort,
        settings.llm_daily_budget_usd,
    )


def make_agent(
    settings: Settings,
    llm_client: LLMClient | None,
    tools: AgentTools | None,
    embedder: Embedder | None = None,
) -> ExceptionAgent | None:
    """The exception agent (ADR-018), or None without a model or without the MCP servers: the
    "Investigate" button then shows a recorded run where there is one."""
    if llm_client is None:
        logger.info("The exception agent is off: no LLM API key")
        return None
    if tools is None:
        urls: dict[Server, AnyHttpUrl | None] = {
            "erp": settings.mcp_erp_url,
            "registry": settings.mcp_registry_url,
            "history": settings.mcp_history_url,
        }
        if any(url is None for url in urls.values()):
            logger.info("The exception agent is off: INVOICEGUARD_MCP_*_URL is not set")
            return None
        tools = McpTools(
            {server: str(url) for server, url in urls.items()}, settings.mcp_timeout_seconds
        )
    return ExceptionAgent(
        llm_client,
        tools,
        settings.agent_model or settings.extraction_model,
        settings.agent_reasoning_effort,
        Limits(
            settings.agent_max_steps,
            settings.agent_max_tool_calls,
            settings.agent_cost_cap_usd,
            settings.agent_timeout_seconds,
        ),
        settings.llm_daily_budget_usd,
        embedder=embedder,
        embedding_model=settings.embedding_model,
    )


def make_mailer(settings: Settings) -> Mailer | None:
    """The SMTP mailer, or None without a server: no reminders are sent (ADR-038)."""
    if settings.smtp_host is None or settings.mail_from is None:
        return None
    login = None
    if settings.smtp_user is not None and settings.smtp_password is not None:
        login = (settings.smtp_user, settings.smtp_password.get_secret_value())
    return SmtpMailer(
        settings.smtp_host,
        settings.smtp_port,
        settings.smtp_security,
        settings.mail_from,
        login,
        settings.smtp_timeout_seconds,
    )


@dataclass(frozen=True)
class AppServices:
    settings: Settings
    session_factory: sessionmaker[Session]
    storage: FileStorage
    validator: KositValidator
    # None without a model key: plain PDFs wait, lines are not embedded, the agent is off.
    extractor: PdfExtractor | None
    embedder: Embedder | None
    agent: ExceptionAgent | None
    # Sorts the mails the rules cannot place (ADR-031); None without a model key.
    mail_sorter: MailSorter | None
    # The seller's VAT ID at VIES (ADR-033); None without INVOICEGUARD_VIES_URL.
    vies: ViesClient | None = None
    # Sends the Skonto reminders (ADR-038); None without INVOICEGUARD_SMTP_HOST.
    mailer: Mailer | None = None

    @property
    def processing(self) -> Services:
        """What the processing graph needs."""
        return Services(
            self.session_factory, self.storage, self.validator, self.extractor, self.vies
        )

    @property
    def queue(self) -> QueueSettings:
        return QueueSettings(
            self.settings.job_max_attempts,
            self.settings.job_backoff_seconds,
            self.settings.job_lease_seconds,
        )


def build_services(
    settings: Settings,
    llm_client: LLMClient | None = None,
    agent_tools: AgentTools | None = None,
    embedder: Embedder | None = None,
) -> AppServices:
    """`llm_client` replaces the LiteLLM client, `agent_tools` the MCP servers and `embedder`
    the embedding client, for tests with recorded model replies and fake tools. A given
    `llm_client` does not embed: without a key or an `embedder`, lines are not embedded."""
    # The engine connects lazily, so building the services does not need a running database.
    engine = make_engine(str(settings.database_url))
    session_factory = make_session_factory(engine)
    count_committed_rows(session_factory)
    validator_url = None if settings.validator_url is None else str(settings.validator_url)
    llm_client = make_llm_client(settings, llm_client)
    embedder = make_embedder(settings, embedder)
    return AppServices(
        settings=settings,
        session_factory=session_factory,
        storage=FileStorage(settings.storage_dir),
        validator=KositValidator(validator_url, settings.validator_timeout_seconds),
        extractor=make_extractor(settings, llm_client),
        embedder=embedder,
        agent=make_agent(settings, llm_client, agent_tools, embedder),
        mail_sorter=None
        if llm_client is None
        else MailSorter(
            llm_client,
            settings.mail_sorting_model or settings.extraction_model,
            settings.mail_sorting_reasoning_effort,
        ),
        mailer=make_mailer(settings),
        vies=None
        if settings.vies_url is None
        else ViesClient(
            str(settings.vies_url), settings.vies_timeout_seconds, settings.vies_cache_days
        ),
    )


def add_follow_ups(services: AppServices, invoice_id: uuid.UUID) -> None:
    """Add the jobs that follow reading an invoice (ADR-030): the extraction of a PDF that waits
    for one, or embedding its lines and investigating it when blocked. Embedding goes first, so
    the agent sees the vectors (ADR-018)."""
    settings = services.settings
    with services.session_factory() as session:
        status = session.scalar(select(Invoice.status).where(Invoice.id == invoice_id))
        kinds: list[JobKind] = []
        if status is InvoiceStatus.AWAITING_EXTRACTION and services.extractor is not None:
            kinds.append(JobKind.EXTRACT)
        if status in (InvoiceStatus.READY, InvoiceStatus.BLOCKED) and services.embedder:
            kinds.append(JobKind.EMBED)
        if (
            status is InvoiceStatus.BLOCKED
            and services.agent is not None
            and settings.agent_auto_investigate
        ):
            kinds.append(JobKind.INVESTIGATE)
        for kind in kinds:
            enqueue(session, kind, settings.job_max_attempts, invoice_id=invoice_id)
        session.commit()
