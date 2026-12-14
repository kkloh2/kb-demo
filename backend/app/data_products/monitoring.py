"""Product Monitoring: each data contract's quality check runs.

    GET  /api/data-products/data-contracts                            a page of the data contracts you see,
                                                                      each with its last run
    GET  /api/data-products/data-contracts/{id}                       one, with its last run
    GET  /api/data-products/data-contracts/{id}/products              a page of the data products (you see)
                                                                      with a port that uses it
    GET  /api/data-products/data-contracts/{id}/runs                  a page of its runs, newest first
    GET  /api/data-products/data-contracts/{id}/runs/{run_id}         one run, and a page of its checks
    GET  /api/data-products/data-contracts/{id}/runs/{run_id}/results.csv  the run's checks, as CSV

All need data_products.use at the root. A data contract isn't shared on its own: you see it when you see
a data product with a port that uses it (administrators: every one); others get 404.

The runs are written by the check job outside the portal (see __init__.py); the portal only reads them.
"""

import csv
import io
import urllib.parse
import uuid
from dataclasses import replace
from datetime import timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Query, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.auth.dependencies import CurrentUser
from app.core.errors import NotFound
from app.core.paging import Col, Page, Paging, contains, page_list, page_of
from app.data_products import service
from app.data_products.models import DcOdcs, DpPort, DcQualityRule, DcQualityRun
from app.data_products.schemas import (
    ContractProductOut,
    QualityContractOut,
    QualityResultOut,
    QualityRunOut,
    QualityRunReportOut,
)
from app.db.base import utcnow
from app.db.session import Db
from app.users import service as users
from app.users.authorization import Can, Root
from app.users.catalog import P, SystemCode
from app.users.models import User

router = APIRouter(prefix="/data-products", tags=["product monitoring"])
ROOT = Root(SystemCode.DATA_PRODUCTS)
DENIED = {403: {"description": "Caller lacks the permission"}}
MISSING = {404: {"description": "No such data contract or run (or you don't see it)"}}
RunStatus = Literal["RUNNING", "PASSED", "FAILED"]


def run_out(r: DcQualityRun) -> QualityRunOut:
    rate = round(100 * r.passed / r.total, 1) if r.total else None
    return QualityRunOut(id=r.id, started_at=r.started_at, finished_at=r.finished_at, status=r.status, total=r.total,
                         passed=r.passed, failed=r.failed, pass_rate=rate, error=r.error)


def last_runs(db: Session, contract_ids: list[uuid.UUID]) -> dict[uuid.UUID, DcQualityRun]:
    """Each data contract's newest run (those with none are left out)."""
    if not contract_ids:
        return {}
    newest = (select(DcQualityRun.contract_id, func.max(DcQualityRun.started_at).label("at"))
              .where(DcQualityRun.contract_id.in_(contract_ids)).group_by(DcQualityRun.contract_id).subquery())
    runs = db.scalars(select(DcQualityRun).join(newest, (DcQualityRun.contract_id == newest.c.contract_id)
                                                & (DcQualityRun.started_at == newest.c.at)))
    return {r.contract_id: r for r in runs}


def _uses(db: Session, me: User) -> tuple[dict[uuid.UUID, list[ContractProductOut]], bool]:
    """The data products the user sees, by the data contract each port uses; and whether they're an
    administrator (who sees every data contract, even one no data product uses any more)."""
    names = {dp.id: node.name for dp, node, _ in service.visible(db, me)}
    out: dict[uuid.UUID, list[ContractProductOut]] = {}
    if names:
        for port in db.scalars(select(DpPort).where(DpPort.dp_id.in_(names))):
            out.setdefault(port.contract_id, []).append(
                ContractProductOut(id=port.dp_id, name=names[port.dp_id], kind=port.kind, port_name=port.port_name))
    return out, service.is_platform_admin(db, me)


def _contract_out(c: DcOdcs, products: int, last: DcQualityRun | None) -> QualityContractOut:
    return QualityContractOut(id=c.id, odcs_id=c.odcs_id, name=c.name or c.odcs_id, version=c.version,
                              products=products, last_run=run_out(last) if last else None)


def _require_contract(db: Session, p, contract_id: uuid.UUID) -> tuple[DcOdcs, list[ContractProductOut]]:
    """The data contract, if the user sees it, and the data products they see that use it."""
    uses, admin = _uses(db, users.actor(db, p.lan_id))
    c = db.get(DcOdcs, contract_id)
    if c is None or not (admin or contract_id in uses):
        raise NotFound(f"No data contract {contract_id}.")
    return c, uses.get(contract_id, [])


def _require_run(db: Session, p, contract_id: uuid.UUID, run_id: uuid.UUID) -> DcQualityRun:
    _require_contract(db, p, contract_id)
    r = db.get(DcQualityRun, run_id)
    if r is None or r.contract_id != contract_id:
        raise NotFound(f"No run {run_id} for this data contract.")
    return r


# --------------------------------------------------------------------------- data contracts


def _last(c: QualityContractOut, read):
    return read(c.last_run) if c.last_run else None


CONTRACT_SORT = {"name": Col(lambda c: c.name), "version": Col(lambda c: c.version),
                 "products": Col(lambda c: c.products, desc=True),
                 "last": Col(lambda c: _last(c, lambda r: r.started_at), desc=True),
                 "status": Col(lambda c: _last(c, lambda r: r.status)),
                 "rate": Col(lambda c: _last(c, lambda r: r.pass_rate), desc=True)}


@router.get("/data-contracts", response_model=Page[QualityContractOut], responses=DENIED)
@Can(P.DP_USE, at=ROOT)
def list_contracts(db: Db, p: CurrentUser, pg: Paging, run_status: Annotated[
        RunStatus | Literal["NONE"] | None, Query(alias="status", description="The last run's; NONE: never checked")] = None
                   ) -> Page[QualityContractOut]:
    """A page of the data contracts you see, each with its last quality check run (?q= name or id, ?status=)."""
    uses, admin = _uses(db, users.actor(db, p.lan_id))
    query = select(DcOdcs)
    if not admin:
        query = query.where(DcOdcs.id.in_(list(uses)))
    found = list(db.scalars(query)) if admin or uses else []
    last = last_runs(db, [c.id for c in found])
    every = [_contract_out(c, len({u.id for u in uses.get(c.id, [])}), last.get(c.id)) for c in found]
    if run_status:
        every = [c for c in every if (c.last_run.status if c.last_run else "NONE") == run_status]
    every.sort(key=lambda c: (c.name.lower(), c.version))
    rows, total = page_list(every, pg, CONTRACT_SORT, "name", lambda c, s: contains(s, c.name, c.odcs_id))
    return Page[QualityContractOut](**page_of(rows, total, pg))


@router.get("/data-contracts/{contract_id}", response_model=QualityContractOut, responses={**DENIED, **MISSING})
@Can(P.DP_USE, at=ROOT)
def get_contract(contract_id: uuid.UUID, db: Db, p: CurrentUser) -> QualityContractOut:
    c, products = _require_contract(db, p, contract_id)
    return _contract_out(c, len({u.id for u in products}), last_runs(db, [c.id]).get(c.id))


PRODUCT_SORT = {"name": Col(lambda d: d.name), "port": Col(lambda d: d.port_name), "kind": Col(lambda d: d.kind)}


@router.get("/data-contracts/{contract_id}/products", response_model=Page[ContractProductOut],
            responses={**DENIED, **MISSING})
@Can(P.DP_USE, at=ROOT)
def contract_products(contract_id: uuid.UUID, db: Db, p: CurrentUser, pg: Paging) -> Page[ContractProductOut]:
    """A page of the data products you see with a port that uses it (one row per port; ?q= name or port)."""
    _, products = _require_contract(db, p, contract_id)
    every = sorted(products, key=lambda d: (d.name.lower(), d.kind, d.port_name.lower()))
    rows, total = page_list(every, pg, PRODUCT_SORT, "name", lambda d, s: contains(s, d.name, d.port_name))
    return Page[ContractProductOut](**page_of(rows, total, pg))


# --------------------------------------------------------------------------- runs


def _duration(r: QualityRunOut) -> float:
    return (r.finished_at - r.started_at).total_seconds() if r.finished_at else -1


RUN_SORT = {"started": Col(lambda r: r.started_at, desc=True), "status": Col(lambda r: r.status),
            "duration": Col(_duration, desc=True), "total": Col(lambda r: r.total, desc=True),
            "passed": Col(lambda r: r.passed, desc=True), "failed": Col(lambda r: r.failed, desc=True),
            "rate": Col(lambda r: r.pass_rate, desc=True)}


@router.get("/data-contracts/{contract_id}/runs", response_model=Page[QualityRunOut],
            responses={**DENIED, **MISSING})
@Can(P.DP_USE, at=ROOT)
def list_runs(contract_id: uuid.UUID, db: Db, p: CurrentUser, pg: Paging,
              run_status: Annotated[RunStatus | None, Query(alias="status")] = None,
              days: Annotated[int | None, Query(ge=1, le=3650, description="Started in the last N days")] = None
              ) -> Page[QualityRunOut]:
    """A page of the data contract's quality check runs (newest first by default)."""
    _require_contract(db, p, contract_id)
    query = select(DcQualityRun).where(DcQualityRun.contract_id == contract_id)
    if run_status:
        query = query.where(DcQualityRun.status == run_status)
    if days:
        query = query.where(DcQualityRun.started_at >= utcnow() - timedelta(days=days))
    every = [run_out(r) for r in db.scalars(query.order_by(DcQualityRun.started_at.desc(), DcQualityRun.id.desc()))]
    rows, total = page_list(every, pg, RUN_SORT, "started")
    return Page[QualityRunOut](**page_of(rows, total, pg))


RESULT_SORT = {"name": Col(lambda r: r.name), "table": Col(lambda r: r.table), "column": Col(lambda r: r.column),
               "status": Col(lambda r: r.status), "error": Col(lambda r: r.error)}


def _results(db: Session, run: DcQualityRun, pg, result_status: str | None) -> list[QualityResultOut]:
    """The run's checks (its `results`, each with its rule) matching ?q= and ?status=, in the contract's
    order (table, then the rule's place). A result naming no rule of the contract is left out."""
    rules = {r.id: r for r in db.scalars(select(DcQualityRule).where(DcQualityRule.contract_id == run.contract_id))}
    out = []
    for x in run.results or []:
        try:
            rule = rules.get(uuid.UUID(str(x.get("rule_id"))))
        except (ValueError, AttributeError):
            rule = None
        if rule is not None:
            out.append((rule, QualityResultOut(rule_id=rule.id, name=rule.name or rule.metric or rule.type,
                                               table=rule.physical_name, column=rule.column_name,
                                               status=x.get("status") or "", error=x.get("error") or None)))
    out = [r for _, r in sorted(out, key=lambda o: (o[0].physical_name, o[0].column_name is not None, o[0].position))]
    s = pg.search
    return [r for r in out if (not result_status or r.status == result_status)
            and (not s or contains(s, r.name, r.table, r.column, r.error))]


@router.get("/data-contracts/{contract_id}/runs/{run_id}", response_model=QualityRunReportOut,
            responses={**DENIED, **MISSING})
@Can(P.DP_USE, at=ROOT)
def get_run(contract_id: uuid.UUID, run_id: uuid.UUID, db: Db, p: CurrentUser, pg: Paging,
            result_status: Annotated[Literal["PASSED", "FAILED"] | None, Query(alias="status")] = None) -> QualityRunReportOut:
    """The run, and a page of its checks (?q= check, table, column or error message; ?status=)."""
    r = _require_run(db, p, contract_id, run_id)
    rows, total = page_list(_results(db, r, pg, result_status), pg, RESULT_SORT, "table")
    return QualityRunReportOut(run=run_out(r), **page_of(rows, total, pg))


@router.get("/data-contracts/{contract_id}/runs/{run_id}/results.csv", response_class=Response,
            responses={**DENIED, **MISSING})
@Can(P.DP_USE, at=ROOT)
def run_results_csv(contract_id: uuid.UUID, run_id: uuid.UUID, db: Db, p: CurrentUser, pg: Paging,
                    result_status: Annotated[Literal["PASSED", "FAILED"] | None, Query(alias="status")] = None) -> Response:
    """Every check of the run matching ?q= and ?status=, in the chosen order, as CSV (page ignored)."""
    r = _require_run(db, p, contract_id, run_id)
    found = _results(db, r, pg, result_status)
    everything = replace(pg, page=1, page_size=max(1, len(found)))
    rows, _ = page_list(found, everything, RESULT_SORT, "table")
    out = io.StringIO()
    w = csv.writer(out, lineterminator="\r\n")
    w.writerow(["Check", "Table", "Column", "Status", "Error message"])
    for x in rows:
        w.writerow([x.name, x.table, x.column or "", x.status, x.error or ""])
    stamp = r.started_at.strftime("%Y-%m-%d %H%M")
    return Response(out.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": f"attachment; filename*=utf-8''{urllib.parse.quote(f'quality check {stamp}.csv')}"})
