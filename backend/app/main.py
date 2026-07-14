import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from langgraph.checkpoint.memory import MemorySaver
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

from app.agent.graph import build_graph
from app.flows.registry import GraphRegistry
from app.api.routes import admin_ragflow, auth, chat, flows, health, langflow as langflow_routes, rag, sessions, skills, threads
from app.flows.langflow_registry import DynamicFlowRegistry
from app.audit.store import MemoryAuditStore, PostgresAuditStore
from app.auth.users_store import MemoryUsersStore, PostgresUsersStore
from app.config import get_settings
from app.logging_setup import setup_logging
from app.middleware.rate_limit import RateLimitMiddleware, reset_rate_limiter
from app.rag.bindings_store import MemoryRagflowBindingsStore, PostgresRagflowBindingsStore
from app.rag.db import create_tables
from app.sessions.store import MemorySessionStore, PostgresSessionStore

setup_logging()
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # uvicorn may reconfigure logging on startup; re-attach the file handler
    setup_logging()
    settings = get_settings()
    mode = settings.checkpointer.lower()

    if mode == "memory":
        dynamic_registry = DynamicFlowRegistry()
        app.state.dynamic_registry = dynamic_registry
        registry = GraphRegistry.load_all(checkpointer=MemorySaver(), dynamic_registry=dynamic_registry)
        app.state.graph_registry = registry
        app.state.graph = registry.get("default")
        app.state.session_store = MemorySessionStore()
        app.state.audit_store = MemoryAuditStore()
        app.state.ragflow_bindings_store = MemoryRagflowBindingsStore()
        app.state.users_store = MemoryUsersStore()
        logger.info("Checkpointer: MemorySaver (in-process, dev only)")
        yield
        return

    if mode in ("postgres", "auto"):
        try:
            async with AsyncPostgresSaver.from_conn_string(
                settings.database_url
            ) as checkpointer:
                await checkpointer.setup()
                dynamic_registry = DynamicFlowRegistry()
                app.state.dynamic_registry = dynamic_registry
                registry = GraphRegistry.load_all(checkpointer=checkpointer, dynamic_registry=dynamic_registry)
                app.state.graph_registry = registry
                app.state.graph = registry.get("default")
                await create_tables()
                app.state.session_store = PostgresSessionStore()
                app.state.audit_store = PostgresAuditStore()
                app.state.ragflow_bindings_store = PostgresRagflowBindingsStore()
                app.state.users_store = PostgresUsersStore()
                logger.info("Checkpointer: Postgres")
                yield
            return
        except Exception as exc:
            if mode == "postgres":
                raise
            logger.warning(
                "Postgres unavailable (%s); falling back to MemorySaver. "
                "Start DB with: docker compose up -d db",
                exc,
            )

    dynamic_registry = DynamicFlowRegistry()
    app.state.dynamic_registry = dynamic_registry
    registry = GraphRegistry.load_all(checkpointer=MemorySaver(), dynamic_registry=dynamic_registry)
    app.state.graph_registry = registry
    app.state.graph = registry.get("default")
    app.state.session_store = MemorySessionStore()
    app.state.audit_store = MemoryAuditStore()
    app.state.ragflow_bindings_store = MemoryRagflowBindingsStore()
    app.state.users_store = MemoryUsersStore()
    yield


reset_rate_limiter()

app = FastAPI(title="Agent Flow API", lifespan=lifespan)
app.add_middleware(RateLimitMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:3000",
        "http://127.0.0.1:3000",
        "http://1.14.158.173:3000",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(health.router)
app.include_router(auth.router)
app.include_router(chat.router)
app.include_router(flows.router)
app.include_router(langflow_routes.router)
app.include_router(rag.router)
app.include_router(admin_ragflow.router)
app.include_router(sessions.router)
app.include_router(skills.router)
app.include_router(threads.router)
