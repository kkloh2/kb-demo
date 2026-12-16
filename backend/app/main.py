import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.approvals import hooks as approval_hooks
from app.approvals import router as approvals_router
from app.approvals import service as approvals
from app.audit import router as audit_router
from app.auth import router as auth_router
from app.auth.hooks import on_sign_in
from app.core.config import DEV_JWT_SECRET, get_settings
from app.core.errors import DomainError
from app.data_products import monitoring as dp_monitoring
from app.data_products import router as dp_router
from app.db.session import init_db
from app.doc_checker import router as doc_checker_router
from app.doc_checker import service as doc_checker
from app.doc_checker import worker as doc_checker_worker
from app.knowledge_bases import hooks as kb_hooks
from app.spaces import hooks as space_hooks
from app.knowledge_bases import router as kb_router
from app.knowledge_bases import scheduler as kb_scheduler
from app.marketplace import approvals as marketplace_approvals
from app.marketplace import router as marketplace_router
from app.spaces import approvals as space_approvals
from app.spaces import router as spaces_router
from app.spaces import workflow_steps as space_workflow_steps  # noqa: F401  (registers the step types)
from app.users import access
from app.users import routers as users_routers
from app.users.catalog import SystemCode
from app.workflows import router as workflows_router
from app.users.hooks import record_sign_in

log = logging.getLogger("datahub")
settings = get_settings()


@asynccontextmanager
async def lifespan(_: FastAPI):
    if settings.jwt_secret == DEV_JWT_SECRET:
        log.warning("Using the development JWT secret. Set PORTAL_JWT_SECRET outside local development.")
    init_db()
    if settings.knowledge_base_scheduler:
        kb_scheduler.start()
    if settings.doc_checker_worker:
        doc_checker_worker.start(settings.doc_checker_workers)
    yield
    kb_scheduler.stop()
    doc_checker_worker.stop()


app = FastAPI(title=settings.app_name, version="0.3.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(DomainError)
async def _domain_error(_: Request, exc: DomainError) -> JSONResponse:
    headers = {"WWW-Authenticate": "Bearer"} if exc.status_code == 401 else None
    return JSONResponse({"detail": exc.message}, status_code=exc.status_code, headers=headers)


# Wiring between features happens here, so features don't import each other in both directions.
on_sign_in(record_sign_in)  # users: refuse inactive users; create or refresh the user record
kb_hooks.on_synced(doc_checker.queue_kb)  # document checker: check new and changed synced files
space_hooks.on_files_changed(doc_checker.queue_space)  # ... and each space document version's file
approval_hooks.register(space_approvals.KIND_DEF)  # spaces: documents are approved by the space's checkers
approval_hooks.register(marketplace_approvals.PUBLISH_KIND_DEF)  # the Admin group approves publishing
approval_hooks.register(marketplace_approvals.SUBSCRIBE_KIND_DEF)  # an item's owners approve subscriptions
access.show_module_when(SystemCode.APPROVALS, approvals.can_decide)  # Approvals only for people who decide

app.include_router(auth_router.router, prefix="/api")
app.include_router(users_routers.router, prefix="/api")
app.include_router(audit_router.router, prefix="/api")
app.include_router(kb_router.router, prefix="/api")
app.include_router(spaces_router.router, prefix="/api")
app.include_router(dp_monitoring.router, prefix="/api")  # before dp_router: its /{dp_id} would take /data-contracts
app.include_router(dp_router.router, prefix="/api")
app.include_router(dp_router.business_domains, prefix="/api")
app.include_router(approvals_router.router, prefix="/api")
app.include_router(marketplace_router.router, prefix="/api")
app.include_router(workflows_router.router, prefix="/api")
app.include_router(doc_checker_router.router, prefix="/api")
app.include_router(doc_checker_router.kb_router, prefix="/api")
app.include_router(doc_checker_router.space_router, prefix="/api")


@app.get("/api/health", tags=["meta"])
def health() -> dict[str, str]:
    return {"status": "ok"}
