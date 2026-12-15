"""Marketplace endpoints (all need marketplace.use at the Marketplace root: everyone has it).

    GET    /api/marketplace/catalog?kind=DATA|KNOWLEDGE         a page of a catalog's published listings
    GET    /api/marketplace/catalog/{listing_id}                one, with owners, what's inside and versions
    POST   /api/marketplace/catalog/{listing_id}/subscriptions  {reason}: ask for a subscription
    GET    /api/marketplace/subscriptions                       a page of your subscriptions
    POST   /api/marketplace/subscriptions/{id}/resubmit         {reason}: one back for changes, again
    POST   /api/marketplace/subscriptions/{id}/cancel           end yours (or withdraw your request)

    The owners of a space (kind KNOWLEDGE) or business domain (kind DATA):
    GET    /api/marketplace/items/{kind}/{item_id}                       its listing: status and versions
    POST   /api/marketplace/items/{kind}/{item_id}/versions              {version, notes}: publish (or resubmit)
    POST   /api/marketplace/items/{kind}/{item_id}/versions/{id}/withdraw
    POST   /api/marketplace/items/{kind}/{item_id}/unpublish             every subscription ends
    GET    /api/marketplace/items/{kind}/{item_id}/subscribers           a page of its subscribers
    POST   /api/marketplace/items/{kind}/{item_id}/subscribers/{id}/revoke
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Query, Response, status

from app.auth.dependencies import CurrentUser
from app.core.paging import Col, Page, Paging, contains, page_list, page_of
from app.db.session import Db
from app.marketplace import service
from app.marketplace.schemas import (
    CatalogDetailOut,
    CatalogItemOut,
    Kind,
    ListingStateOut,
    MySubscriptionOut,
    MySubscriptionRef,
    ProductOut,
    PublishIn,
    SubscribeIn,
    SubscriberOut,
    VersionOut,
)
from app.users import service as users
from app.users.authorization import Can, Root
from app.users.catalog import P, SystemCode
from app.users.models import User

router = APIRouter(prefix="/marketplace", tags=["marketplace"])
ROOT = Root(SystemCode.MARKETPLACE)
DENIED = {403: {"description": "Caller lacks the permission"}}
MISSING = {404: {"description": "No such listing, item or subscription"}}
NO_CONTENT = dict(status_code=status.HTTP_204_NO_CONTENT, response_class=Response)


def _entry(e: service.Entry) -> dict:
    return dict(id=e.listing.id, kind=e.listing.kind, item_id=e.item.id, name=e.item.name, description=e.item.description,
                version=e.live.version, published_at=e.listing.published_at, subscribers=e.subscribers, quality=e.quality,
                my_subscription=MySubscriptionRef(id=e.mine.id, status=e.mine.status) if e.mine else None)


def _versions(db, versions) -> list[VersionOut]:
    comments = service.version_comments(db, versions)
    return [VersionOut(id=v.id, version=v.version, notes=v.notes, status=v.status, submitted_by=service.who(db, v.submitted_by_id),
                       submitted_at=v.submitted_at, decided_by=service.who(db, v.decided_by_id), decided_at=v.decided_at,
                       comment=comments.get(v.id)) for v in versions]


# --------------------------------------------------------------------------- catalogs


CATALOG_SORT = {"name": Col(lambda c: c.name), "version": Col(lambda c: c.version),
                "published": Col(lambda c: c.published_at, desc=True), "subscribers": Col(lambda c: c.subscribers, desc=True),
                "quality": Col(lambda c: c.quality, desc=True)}


@router.get("/catalog", response_model=Page[CatalogItemOut], responses=DENIED)
@Can(P.MARKETPLACE_USE, at=ROOT)
def list_catalog(db: Db, p: CurrentUser, pg: Paging, kind: Annotated[Kind, Query()]) -> Page[CatalogItemOut]:
    """A page of one catalog's published listings (?q= name or description)."""
    me = users.actor(db, p.lan_id)
    every = sorted((CatalogItemOut(**_entry(e)) for e in service.catalog(db, me, kind)), key=lambda c: c.name.lower())
    rows, total = page_list(every, pg, CATALOG_SORT, "name", lambda c, s: contains(s, c.name, c.description))
    return Page[CatalogItemOut](**page_of(rows, total, pg))


@router.get("/catalog/{listing_id}", response_model=CatalogDetailOut, responses={**DENIED, **MISSING})
@Can(P.MARKETPLACE_USE, at=ROOT)
def get_catalog_item(listing_id: uuid.UUID, db: Db, p: CurrentUser) -> CatalogDetailOut:
    d = service.detail(db, users.actor(db, p.lan_id), listing_id)
    return CatalogDetailOut(**_entry(d.entry), owners=d.owners, versions=_versions(db, d.versions),
                            products=[ProductOut(name=n, product_domain=pd, tables=t) for n, pd, t in d.products],
                            knowledge_bases=d.knowledge_bases, documents=d.documents)


@router.post("/catalog/{listing_id}/subscriptions", status_code=status.HTTP_201_CREATED, response_model=MySubscriptionRef,
             responses={**DENIED, **MISSING, 409: {"description": "You already have a subscription"}})
@Can(P.MARKETPLACE_USE, at=ROOT)
def subscribe(listing_id: uuid.UUID, body: SubscribeIn, db: Db, p: CurrentUser) -> MySubscriptionRef:
    s = service.subscribe(db, users.actor(db, p.lan_id), listing_id, body.reason)
    return MySubscriptionRef(id=s.id, status=s.status)


# --------------------------------------------------------------------------- my subscriptions


MINE_SORT = {"name": Col(lambda m: m.name), "catalog": Col(lambda m: m.catalog), "status": Col(lambda m: m.status),
             "requested": Col(lambda m: m.requested_at, desc=True), "decided": Col(lambda m: m.decided_at, desc=True)}


@router.get("/subscriptions", response_model=Page[MySubscriptionOut], responses=DENIED)
@Can(P.MARKETPLACE_USE, at=ROOT)
def my_subscriptions(db: Db, p: CurrentUser, pg: Paging,
                     state: Annotated[str | None, Query(alias="status")] = None) -> Page[MySubscriptionOut]:
    """A page of your subscriptions, newest first (?q= name, ?status=)."""
    every = [MySubscriptionOut(id=m.subscription.id, listing_id=m.listing.id, kind=m.listing.kind,
                               catalog=service.CATALOG[m.listing.kind], name=m.item_name, version=m.subscription.version,
                               reason=m.subscription.reason, status=m.subscription.status,
                               end_reason=m.subscription.end_reason, requested_at=m.subscription.requested_at,
                               decided_at=m.subscription.decided_at, ended_at=m.subscription.ended_at, comment=m.comment)
             for m in service.mine(db, users.actor(db, p.lan_id)) if not state or m.subscription.status == state]
    rows, total = page_list(every, pg, MINE_SORT, "requested", lambda m, s: contains(s, m.name, m.catalog))
    return Page[MySubscriptionOut](**page_of(rows, total, pg))


@router.post("/subscriptions/{subscription_id}/resubmit", response_model=MySubscriptionRef, responses={**DENIED, **MISSING})
@Can(P.MARKETPLACE_USE, at=ROOT)
def resubmit(subscription_id: uuid.UUID, body: SubscribeIn, db: Db, p: CurrentUser) -> MySubscriptionRef:
    s = service.resubmit(db, users.actor(db, p.lan_id), subscription_id, body.reason)
    return MySubscriptionRef(id=s.id, status=s.status)


@router.post("/subscriptions/{subscription_id}/cancel", **NO_CONTENT, responses={**DENIED, **MISSING})
@Can(P.MARKETPLACE_USE, at=ROOT)
def cancel(subscription_id: uuid.UUID, db: Db, p: CurrentUser) -> Response:
    service.cancel(db, users.actor(db, p.lan_id), subscription_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# --------------------------------------------------------------------------- owners


@router.get("/items/{kind}/{item_id}", response_model=ListingStateOut, responses={**DENIED, **MISSING})
@Can(P.MARKETPLACE_USE, at=ROOT)
def listing_state(kind: Kind, item_id: uuid.UUID, db: Db, p: CurrentUser) -> ListingStateOut:
    st = service.listing_state(db, users.actor(db, p.lan_id), kind, item_id)
    x = st.listing
    return ListingStateOut(listing_id=x.id if x else None, status=x.status if x else "NEVER",
                           live_version=st.live.version if st.live else None, published_at=x.published_at if x else None,
                           unpublished_at=x.unpublished_at if x else None, subscribers=st.subscribers,
                           versions=_versions(db, st.versions))


@router.post("/items/{kind}/{item_id}/versions", status_code=status.HTTP_201_CREATED, response_model=VersionOut,
             responses={**DENIED, **MISSING, 409: {"description": "One is already waiting, or that version exists"}})
@Can(P.MARKETPLACE_USE, at=ROOT)
def publish(kind: Kind, item_id: uuid.UUID, body: PublishIn, db: Db, p: CurrentUser) -> VersionOut:
    v = service.publish(db, users.actor(db, p.lan_id), kind, item_id, body.version, body.notes)
    return _versions(db, [v])[0]


@router.post("/items/{kind}/{item_id}/versions/{version_id}/withdraw", **NO_CONTENT, responses={**DENIED, **MISSING})
@Can(P.MARKETPLACE_USE, at=ROOT)
def withdraw(kind: Kind, item_id: uuid.UUID, version_id: uuid.UUID, db: Db, p: CurrentUser) -> Response:
    service.withdraw(db, users.actor(db, p.lan_id), kind, item_id, version_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/items/{kind}/{item_id}/unpublish", **NO_CONTENT, responses={**DENIED, **MISSING})
@Can(P.MARKETPLACE_USE, at=ROOT)
def unpublish(kind: Kind, item_id: uuid.UUID, db: Db, p: CurrentUser) -> Response:
    service.unpublish(db, users.actor(db, p.lan_id), kind, item_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


SUBSCRIBER_SORT = {"name": Col(lambda s: s.name), "status": Col(lambda s: s.status),
                   "requested": Col(lambda s: s.requested_at, desc=True), "decided": Col(lambda s: s.decided_at, desc=True)}


@router.get("/items/{kind}/{item_id}/subscribers", response_model=Page[SubscriberOut], responses={**DENIED, **MISSING})
@Can(P.MARKETPLACE_USE, at=ROOT)
def subscribers(kind: Kind, item_id: uuid.UUID, db: Db, p: CurrentUser, pg: Paging,
                state: Annotated[str | None, Query(alias="status")] = None) -> Page[SubscriberOut]:
    """A page of its subscribers, newest first (?q= name or LAN ID, ?status=)."""
    every = []
    for s in service.subscribers(db, users.actor(db, p.lan_id), kind, item_id):
        if state and s.status != state:
            continue
        u = db.get(User, s.user_id)
        every.append(SubscriberOut(id=s.id, lan_id=u.lan_id, name=u.display_name or u.lan_id, reason=s.reason, status=s.status,
                                   end_reason=s.end_reason, version=s.version, requested_at=s.requested_at,
                                   decided_at=s.decided_at, ended_at=s.ended_at))
    rows, total = page_list(every, pg, SUBSCRIBER_SORT, "requested", lambda s, q: contains(q, s.name, s.lan_id))
    return Page[SubscriberOut](**page_of(rows, total, pg))


@router.post("/items/{kind}/{item_id}/subscribers/{subscription_id}/revoke", **NO_CONTENT, responses={**DENIED, **MISSING})
@Can(P.MARKETPLACE_USE, at=ROOT)
def revoke(kind: Kind, item_id: uuid.UUID, subscription_id: uuid.UUID, db: Db, p: CurrentUser) -> Response:
    service.revoke(db, users.actor(db, p.lan_id), kind, item_id, subscription_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
