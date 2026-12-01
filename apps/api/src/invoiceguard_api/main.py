"""FastAPI application factory.

Run locally with: uv run uvicorn --factory invoiceguard_api.main:create_app --reload
The factory (instead of a module-level app) means importing this module does not read settings.
"""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

from invoiceguard_api.agent.tools import AgentTools
from invoiceguard_api.auth import router as auth_router
from invoiceguard_api.bank_change_routes import router as bank_changes_router
from invoiceguard_api.body_limit import ContentLengthLimitMiddleware
from invoiceguard_api.booking.routes import router as bookings_router
from invoiceguard_api.booking.rule_routes import router as supplier_rules_router
from invoiceguard_api.checkpoints import engine_of
from invoiceguard_api.exports import router as exports_router
from invoiceguard_api.health import router as health_router
from invoiceguard_api.inbox.routes import router as mails_router
from invoiceguard_api.investigations import router as investigations_router
from invoiceguard_api.invoices import router as invoices_router
from invoiceguard_api.job_routes import router as jobs_router
from invoiceguard_api.llm import Embedder, LLMClient
from invoiceguard_api.logging import configure_logging
from invoiceguard_api.metrics import HttpMetricsMiddleware, make_registry
from invoiceguard_api.metrics import router as metrics_router
from invoiceguard_api.payment_routes import router as payments_router
from invoiceguard_api.review import router as review_router
from invoiceguard_api.routing_routes import router as routing_router
from invoiceguard_api.security_events import router as security_events_router
from invoiceguard_api.services import build_services
from invoiceguard_api.settings import Settings, get_settings
from invoiceguard_api.suppliers import router as suppliers_router
from invoiceguard_api.visualization import Visualizer

logger = logging.getLogger(__name__)

# Room for the multipart boundaries and headers around the file itself.
MULTIPART_OVERHEAD_BYTES = 64 * 1024


def create_app(
    settings: Settings | None = None,
    llm_client: LLMClient | None = None,
    agent_tools: AgentTools | None = None,
    embedder: Embedder | None = None,
) -> FastAPI:
    """`llm_client` replaces the LiteLLM client, `agent_tools` the MCP servers and `embedder`
    the embedding client, for tests with recorded model replies and fake tools (services.py).

    The api only adds jobs; a worker runs them (ADR-030), and recovers what a stopped process
    left behind when it starts."""
    settings = settings or get_settings()
    configure_logging(settings.log_level)
    services = build_services(settings, llm_client, agent_tools, embedder)
    validator_url = None if settings.validator_url is None else str(settings.validator_url)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        engine_of(services.session_factory).dispose()

    app = FastAPI(title="InvoiceGuard API", version="0.1.0", lifespan=lifespan)
    app.state.settings = settings
    app.state.services = services
    app.state.engine = engine_of(services.session_factory)
    app.state.session_factory = services.session_factory
    app.state.storage = services.storage
    app.state.validator = services.validator
    app.state.visualizer = Visualizer(
        None if settings.visualization_url is None else str(settings.visualization_url),
        settings.visualization_timeout_seconds,
    )
    app.state.extractor = services.extractor
    app.state.agent = services.agent
    app.state.embedder = services.embedder
    app.state.metrics_registry = make_registry(validator_url)
    app.add_middleware(
        ContentLengthLimitMiddleware,
        max_bytes=settings.max_upload_bytes + MULTIPART_OVERHEAD_BYTES,
    )
    # Outside the body limit, so its 413s are counted too.
    app.add_middleware(HttpMetricsMiddleware)
    # Added last, so it runs first: the client address (per-IP login limit) comes from
    # X-Forwarded-For only when a trusted proxy connected. uvicorn's own handling of the header
    # is off (--no-proxy-headers in the Dockerfile), so this is the only place that reads it.
    if settings.trusted_proxies:
        app.add_middleware(ProxyHeadersMiddleware, trusted_hosts=settings.trusted_proxies)
    app.include_router(health_router)
    app.include_router(metrics_router)
    app.include_router(auth_router)
    app.include_router(invoices_router)
    app.include_router(review_router)
    app.include_router(routing_router)
    app.include_router(bank_changes_router)
    app.include_router(bookings_router)
    app.include_router(investigations_router)
    app.include_router(exports_router)
    app.include_router(security_events_router)
    app.include_router(jobs_router)
    app.include_router(mails_router)
    app.include_router(suppliers_router)
    app.include_router(supplier_rules_router)
    app.include_router(payments_router)
    return app
