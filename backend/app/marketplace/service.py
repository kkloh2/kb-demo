"""Marketplace: publishing, unpublishing, subscribing, and what the catalogs show.

Owners (manage on the space or business domain)
    listing_state(...)    their item's listing: status, live version, every version
    publish(...)          declare a version (number, what changed) and submit it to the Admin group; a
                          version back for changes is resubmitted (its next round)
    withdraw(...)         take back a version waiting for approval (or back for changes)
    unpublish(...)        out of the catalog: every subscription ends (subscribers are notified) and
                          waiting ones are cancelled
    subscribers(...)      who subscribed; revoke(...) ends one

Everyone (marketplace.use)
    catalog(...)          the published listings of one catalog, with what each shows
    detail(...)           one published listing: owners, what's inside, versions
    subscribe(...)        ask for a subscription (with a reason) to a published listing: the item's
                          owners decide on the Approvals page
    mine(...)             your subscriptions; resubmit(...) one back for changes; cancel(...) one

A subscription is a record only: it grants nothing in the portal. The approval kinds and their workflows
are in approvals.py, which calls on_version_decided / on_subscription_decided.
"""

import uuid
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.approvals import service as approvals
from app.approvals.models import ApprovalRequest, Decision
from app.audit import service as audit
from app.core.errors import Conflict, Forbidden, InvalidRequest, NotFound
from app.core.limits import TEXT_MAX
from app.data_products import service as dps
from app.data_products.models import BusinessDomainProduct, DataProduct, DpPort
from app.data_products.monitoring import last_runs
from app.db.base import utcnow
from app.knowledge_bases.models import KnowledgeBase
from app.marketplace.models import MktListing, MktListingVersion, MktSubscription
from app.notifications.service import notify
from app.spaces import service as spaces
from app.spaces.models import SpaceDocument, SpaceKnowledgeBase
from app.users import access
from app.users.catalog import P, SystemCode
from app.users.models import HierarchyNode, User, UserGroup

PUBLISH_KIND = "MARKETPLACE_PUBLISH"  # approval kinds (approvals.py)
SUBSCRIBE_KIND = "MARKETPLACE_SUBSCRIPTION"
OPEN_VERSION = ("PENDING", "CHANGES_REQUESTED")
OPEN_SUBSCRIPTION = ("PENDING", "CHANGES_REQUESTED", "APPROVED")
CATALOG = {"DATA": "Data Product Catalog", "KNOWLEDGE": "Knowledge Product Catalog"}


@dataclass(frozen=True)
class Item:
    """A space (KNOWLEDGE) or business domain (DATA), as the Marketplace sees it."""

    kind: str
    id: uuid.UUID
    node: HierarchyNode
    description: str

    @property
    def name(self) -> str:
        return self.node.name


def _who(u: User | None) -> str | None:
    return (u.display_name or u.lan_id) if u else None


def _user(db: Session, user_id: int | None) -> User | None:
    return db.get(User, user_id) if user_id else None


def item(db: Session, kind: str, item_id: uuid.UUID) -> Item:
    if kind == "KNOWLEDGE":
        space, node = spaces.require_space(db, item_id)
        return Item(kind, space.id, node, space.description)
    if kind == "DATA":
        domain, node = dps.require_business_domain(db, item_id)
        return Item(kind, domain.id, node, domain.description)
    raise InvalidRequest("kind is DATA or KNOWLEDGE.")


def _item_of(db: Session, listing: MktListing) -> Item | None:
    """The listing's item, or None when it was deleted."""
    try:
        return item(db, listing.kind, listing.space_id or listing.business_domain_id)
    except NotFound:
        return None


def can_manage(db: Session, user: User, it: Item) -> bool:
    if it.kind == "KNOWLEDGE":
        return spaces.access_to(db, user, it.node).manage
    return P.DP_MANAGE in dps.permissions_on(db, user, it.node)


def _require_manage(db: Session, user: User, it: Item) -> None:
    if not can_manage(db, user, it):
        raise Forbidden(f"Only the owners of {it.name} publish it to the Marketplace.")


def _listing(db: Session, it: Item) -> MktListing | None:
    col = MktListing.space_id if it.kind == "KNOWLEDGE" else MktListing.business_domain_id
    return db.scalar(select(MktListing).where(col == it.id))


def _audit(db: Session, action: str, by: User | None, it: Item, **details) -> None:
    audit.record(db, action, actor_id=by.id if by else None, system_code=SystemCode.MARKETPLACE, node_id=it.node.id,
                 target_type="space" if it.kind == "KNOWLEDGE" else "business_domain", target_id=str(it.id),
                 node_name=it.name, **details)


def versions_of(db: Session, listing_id: uuid.UUID) -> list[MktListingVersion]:
    """Newest first."""
    return list(db.scalars(select(MktListingVersion).where(MktListingVersion.listing_id == listing_id)
                           .order_by(MktListingVersion.submitted_at.desc(), MktListingVersion.id.desc())))


def live_version(db: Session, listing: MktListing) -> MktListingVersion | None:
    """The latest approved version, while the listing is published."""
    if listing.status != "PUBLISHED":
        return None
    return db.scalar(select(MktListingVersion).where(MktListingVersion.listing_id == listing.id,
                                                     MktListingVersion.status == "APPROVED")
                     .order_by(MktListingVersion.decided_at.desc(), MktListingVersion.id.desc()).limit(1))


def _text(value: str, what: str, limit: int, required: bool = True) -> str:
    value = " ".join((value or "").split()) if what == "Version" else (value or "").strip()
    if required and not value:
        raise InvalidRequest(f"{what} is needed.")
    if len(value) > limit:
        raise InvalidRequest(f"Keep the {what.lower()} under {limit} characters.")
    return value


# --------------------------------------------------------------------------- publishing (owners)


def publish(db: Session, by: User, kind: str, item_id: uuid.UUID, version: str, notes: str) -> MktListingVersion:
    """Submit a version for approval. A version back for changes is resubmitted (the request's next
    round), with the version and notes given. Commits."""
    it = item(db, kind, item_id)
    _require_manage(db, by, it)
    version, notes = _text(version, "Version", 64), _text(notes, "What changed", TEXT_MAX, required=False)
    listing = _listing(db, it)
    if listing is None:
        listing = MktListing(kind=kind, space_id=it.id if kind == "KNOWLEDGE" else None,
                             business_domain_id=it.id if kind == "DATA" else None, node_id=it.node.id)
        db.add(listing)
        db.flush()
    existing = versions_of(db, listing.id)
    if any(v.status == "PENDING" for v in existing):
        raise Conflict(f"A version of {it.name} is already waiting for approval.")
    back = next((v for v in existing if v.status == "CHANGES_REQUESTED"), None)
    if any(v.version.lower() == version.lower() and v.status == "APPROVED" and v is not back for v in existing):
        raise Conflict(f"{it.name} already has a version {version}: give this one a new number.")
    now = utcnow()
    if back is not None:
        v = back
        v.version, v.notes, v.status, v.submitted_by_id, v.submitted_at = version, notes, "PENDING", by.id, now
    else:
        v = MktListingVersion(listing_id=listing.id, version=version, notes=notes, status="PENDING",
                              submitted_by_id=by.id, submitted_at=now)
        db.add(v)
        db.flush()
    request = approvals.submit(
        db, PUBLISH_KIND, subject_id=str(v.id), subject_version=None,
        node_id=access.root_node(db, SystemCode.MARKETPLACE).id, title=f"{it.name} {version}", maker_id=by.id,
        submitter=by, details={"kind": kind, "catalog": CATALOG[kind], "item_id": str(it.id), "item_name": it.name,
                               "description": it.description, "version": version, "notes": notes,
                               "listing_status": listing.status})
    v.approval_request_id = request.id
    _audit(db, "mkt.version_submitted", by, it, version=version, notes=notes, round=request.round)
    db.commit()
    return v


def withdraw(db: Session, by: User, kind: str, item_id: uuid.UUID, version_id: uuid.UUID) -> None:
    it = item(db, kind, item_id)
    _require_manage(db, by, it)
    listing = _listing(db, it)
    v = db.get(MktListingVersion, version_id)
    if listing is None or v is None or v.listing_id != listing.id:
        raise NotFound("No such version.")
    if v.status not in OPEN_VERSION:
        raise Conflict(f"Version {v.version} isn't waiting for approval.")
    _withdraw(db, by, v, "The owner withdrew it.")
    _audit(db, "mkt.version_withdrawn", by, it, version=v.version)
    db.commit()


def _withdraw(db: Session, by: User | None, v: MktListingVersion, reason: str) -> None:
    v.status, v.decided_at = "WITHDRAWN", utcnow()
    approvals.cancel_subject(db, PUBLISH_KIND, str(v.id), by, reason)


def on_version_decided(db: Session, request: ApprovalRequest, decision: Decision, by: User, comment: str | None) -> None:
    """The Admin group decided on a version (inside the decision's transaction)."""
    v = db.get(MktListingVersion, uuid.UUID(request.subject_id))
    if v is None or v.status != "PENDING":
        raise Conflict(f"{request.title} isn't waiting for approval any more.")
    listing = db.get(MktListing, v.listing_id)
    it = _item_of(db, listing)
    if it is None:
        raise Conflict(f"{request.title}: its space or business domain was deleted.")
    now = utcnow()
    v.decided_by_id, v.decided_at = by.id, now
    submitter = _user(db, v.submitted_by_id)
    if decision == Decision.APPROVED:
        v.status = "APPROVED"
        if listing.status != "PUBLISHED":
            listing.status, listing.published_at, listing.unpublished_at, listing.unpublished_by_id = "PUBLISHED", now, None, None
        _audit(db, "mkt.version_published", by, it, version=v.version)
        notify(db, submitter, f"{it.name} {v.version} is in the Marketplace",
               f"Version {v.version} was approved and is now live in the {CATALOG[listing.kind]}.")
    elif decision == Decision.REJECTED:
        v.status = "REJECTED"
        notify(db, submitter, f"{it.name} {v.version} wasn't approved", comment or "")
    else:
        v.status = "CHANGES_REQUESTED"
        notify(db, submitter, f"Changes requested on {it.name} {v.version}", comment or "")


def unpublish(db: Session, by: User, kind: str, item_id: uuid.UUID) -> None:
    """Out of the catalog. Every approved subscription ends and waiting ones are cancelled (subscribers
    are notified); a version waiting for approval is withdrawn. Commits."""
    it = item(db, kind, item_id)
    _require_manage(db, by, it)
    listing = _listing(db, it)
    if listing is None or listing.status != "PUBLISHED":
        raise Conflict(f"{it.name} isn't published.")
    now = utcnow()
    listing.status, listing.unpublished_at, listing.unpublished_by_id = "UNPUBLISHED", now, by.id
    for v in versions_of(db, listing.id):
        if v.status in OPEN_VERSION:
            _withdraw(db, by, v, f"{it.name} was unpublished.")
    ended = 0
    for s in db.scalars(select(MktSubscription).where(MktSubscription.listing_id == listing.id,
                                                      MktSubscription.status.in_(OPEN_SUBSCRIPTION))).all():
        _end(db, by, s, "UNPUBLISHED", now)
        if s.status == "ENDED":
            ended += 1
        notify(db, _user(db, s.user_id), f"{it.name} was unpublished",
               f"{it.name} is no longer in the {CATALOG[kind]}, so your subscription has ended.")
    _audit(db, "mkt.unpublished", by, it, subscriptions_ended=ended)
    db.commit()


def _end(db: Session, by: User | None, s: MktSubscription, reason: str, now: datetime) -> None:
    """Approved -> ENDED; still waiting -> CANCELLED (its request closed)."""
    if s.status in ("PENDING", "CHANGES_REQUESTED"):
        approvals.cancel_subject(db, SUBSCRIBE_KIND, str(s.id), by, f"Subscription {reason.lower()}.")
        s.status = "CANCELLED"
    else:
        s.status = "ENDED"
    s.end_reason, s.ended_by_id, s.ended_at = reason, by.id if by else None, now


@dataclass(frozen=True)
class ListingState:
    item: Item
    listing: MktListing | None
    live: MktListingVersion | None
    versions: list[MktListingVersion]
    subscribers: int


def listing_state(db: Session, by: User, kind: str, item_id: uuid.UUID) -> ListingState:
    it = item(db, kind, item_id)
    _require_manage(db, by, it)
    listing = _listing(db, it)
    if listing is None:
        return ListingState(it, None, None, [], 0)
    return ListingState(it, listing, live_version(db, listing), versions_of(db, listing.id),
                        subscriber_counts(db, [listing.id]).get(listing.id, 0))


def subscribers(db: Session, by: User, kind: str, item_id: uuid.UUID) -> list[MktSubscription]:
    it = item(db, kind, item_id)
    _require_manage(db, by, it)
    listing = _listing(db, it)
    if listing is None:
        return []
    return list(db.scalars(select(MktSubscription).where(MktSubscription.listing_id == listing.id)
                           .order_by(MktSubscription.requested_at.desc())))


def revoke(db: Session, by: User, kind: str, item_id: uuid.UUID, subscription_id: uuid.UUID) -> None:
    it = item(db, kind, item_id)
    _require_manage(db, by, it)
    listing = _listing(db, it)
    s = db.get(MktSubscription, subscription_id)
    if listing is None or s is None or s.listing_id != listing.id:
        raise NotFound("No such subscription.")
    if s.status != "APPROVED":
        raise Conflict("Only an approved subscription can be revoked.")
    _end(db, by, s, "REVOKED", utcnow())
    subscriber = _user(db, s.user_id)
    _audit(db, "mkt.subscription_revoked", by, it, subscriber=subscriber.lan_id if subscriber else None)
    notify(db, subscriber, f"Your subscription to {it.name} was revoked",
           f"An owner of {it.name} ended your subscription.")
    db.commit()


# --------------------------------------------------------------------------- the catalogs (everyone)


def subscriber_counts(db: Session, listing_ids: list[uuid.UUID]) -> dict[uuid.UUID, int]:
    if not listing_ids:
        return {}
    return dict(db.execute(select(MktSubscription.listing_id, func.count())
                           .where(MktSubscription.listing_id.in_(listing_ids), MktSubscription.status == "APPROVED")
                           .group_by(MktSubscription.listing_id)).all())


def _products(db: Session, domain_id: uuid.UUID) -> list[tuple[DataProduct, HierarchyNode]]:
    return [(dp, n) for dp, n in db.execute(
        select(DataProduct, HierarchyNode).join(BusinessDomainProduct, BusinessDomainProduct.dp_id == DataProduct.id)
        .join(HierarchyNode, HierarchyNode.id == DataProduct.node_id)
        .where(BusinessDomainProduct.business_domain_id == domain_id, HierarchyNode.deleted_at.is_(None))
        .order_by(func.lower(HierarchyNode.name)))]


def quality(db: Session, domain_id: uuid.UUID) -> float | None:
    """The average of the latest Quality scores of the data contracts its data products' ports use
    (unchecked ones left out); None when none has been checked."""
    dp_ids = [dp.id for dp, _ in _products(db, domain_id)]
    contract_ids = list(set(db.scalars(select(DpPort.contract_id).where(DpPort.dp_id.in_(dp_ids))))) if dp_ids else []
    rates = [r.passed / r.total * 100 for r in last_runs(db, contract_ids).values() if r.total]
    return round(sum(rates) / len(rates), 1) if rates else None


def owners(db: Session, node: HierarchyNode) -> list[str]:
    out = []
    for g in access.grants_on(db, node):
        if g.role_code != "OWNER":
            continue
        if g.user_id:
            out.append(_who(db.get(User, g.user_id)) or "")
        elif g.group_id:
            group = db.get(UserGroup, g.group_id)
            out.append(group.name if group else "")
    return sorted({o for o in out if o}, key=str.lower)


def _my_subscriptions(db: Session, user: User, listing_ids: list[uuid.UUID]) -> dict[uuid.UUID, MktSubscription]:
    """The user's latest subscription to each listing."""
    out: dict[uuid.UUID, MktSubscription] = {}
    if listing_ids:
        for s in db.scalars(select(MktSubscription).where(MktSubscription.user_id == user.id,
                                                          MktSubscription.listing_id.in_(listing_ids))
                            .order_by(MktSubscription.requested_at)):
            out[s.listing_id] = s
    return out


@dataclass(frozen=True)
class Entry:
    listing: MktListing
    item: Item
    live: MktListingVersion
    subscribers: int
    quality: float | None
    mine: MktSubscription | None


def catalog(db: Session, user: User, kind: str) -> list[Entry]:
    """The published listings of one catalog whose item is still there."""
    if kind not in CATALOG:
        raise InvalidRequest("kind is DATA or KNOWLEDGE.")
    listings = list(db.scalars(select(MktListing).where(MktListing.kind == kind, MktListing.status == "PUBLISHED")))
    counts = subscriber_counts(db, [x.id for x in listings])
    mine = _my_subscriptions(db, user, [x.id for x in listings])
    out = []
    for x in listings:
        it, live = _item_of(db, x), live_version(db, x)
        if it is None or live is None:
            continue
        out.append(Entry(x, it, live, counts.get(x.id, 0), quality(db, it.id) if kind == "DATA" else None, mine.get(x.id)))
    return out


def require_published(db: Session, listing_id: uuid.UUID) -> tuple[MktListing, Item, MktListingVersion]:
    listing = db.get(MktListing, listing_id)
    it = _item_of(db, listing) if listing is not None else None
    live = live_version(db, listing) if it is not None else None
    if live is None:
        raise NotFound("That isn't in the Marketplace.")
    return listing, it, live


@dataclass(frozen=True)
class Detail:
    entry: Entry
    owners: list[str]
    versions: list[MktListingVersion]  # approved ones, newest first
    products: list[tuple[str, str, int]]  # DATA: name, the product contract's domain, tables
    knowledge_bases: list[str]  # KNOWLEDGE
    documents: int  # KNOWLEDGE: approved documents


def detail(db: Session, user: User, listing_id: uuid.UUID) -> Detail:
    listing, it, live = require_published(db, listing_id)
    entry = Entry(listing, it, live, subscriber_counts(db, [listing.id]).get(listing.id, 0),
                  quality(db, it.id) if it.kind == "DATA" else None, _my_subscriptions(db, user, [listing.id]).get(listing.id))
    approved = [v for v in versions_of(db, listing.id) if v.status == "APPROVED"]
    products, kbs, documents = [], [], 0
    if it.kind == "DATA":
        found = _products(db, it.id)
        tables = dps.table_counts(db, [dp.id for dp, _ in found])
        products = [(n.name, dp.product_domain, tables.get(dp.id, 0)) for dp, n in found]
    else:
        kbs = [n for (n,) in db.execute(
            select(HierarchyNode.name).join(KnowledgeBase, KnowledgeBase.node_id == HierarchyNode.id)
            .join(SpaceKnowledgeBase, SpaceKnowledgeBase.kb_id == KnowledgeBase.id)
            .where(SpaceKnowledgeBase.space_id == it.id, HierarchyNode.deleted_at.is_(None))
            .order_by(func.lower(HierarchyNode.name)))]
        documents = db.scalar(select(func.count()).select_from(SpaceDocument).where(
            SpaceDocument.space_id == it.id, SpaceDocument.deleted_at.is_(None),
            SpaceDocument.approved_version.is_not(None))) or 0
    return Detail(entry, owners(db, it.node), approved, products, kbs, documents)


# --------------------------------------------------------------------------- subscribing (everyone)


def _submit_subscription(db: Session, by: User, s: MktSubscription, listing: MktListing, it: Item) -> None:
    request = approvals.submit(
        db, SUBSCRIBE_KIND, subject_id=str(s.id), subject_version=None, node_id=it.node.id,
        title=f"{it.name}: {_who(by)}", maker_id=by.id, submitter=by,
        details={"kind": listing.kind, "catalog": CATALOG[listing.kind], "item_id": str(it.id), "item_name": it.name,
                 "version": s.version, "subscriber": _who(by), "subscriber_lan_id": by.lan_id, "reason": s.reason})
    s.approval_request_id = request.id


def subscribe(db: Session, by: User, listing_id: uuid.UUID, reason: str) -> MktSubscription:
    """Ask the item's owners for a subscription. Commits."""
    listing, it, live = require_published(db, listing_id)
    reason = _text(reason, "Reason", TEXT_MAX)
    if db.scalar(select(MktSubscription.id).where(MktSubscription.listing_id == listing.id, MktSubscription.user_id == by.id,
                                                  MktSubscription.status.in_(OPEN_SUBSCRIPTION))):
        raise Conflict(f"You already have a subscription to {it.name}.")
    s = MktSubscription(listing_id=listing.id, user_id=by.id, reason=reason, status="PENDING", version=live.version,
                        requested_at=utcnow())
    db.add(s)
    db.flush()
    _submit_subscription(db, by, s, listing, it)
    _audit(db, "mkt.subscription_requested", by, it, version=live.version)
    db.commit()
    return s


def _own(db: Session, by: User, subscription_id: uuid.UUID) -> tuple[MktSubscription, MktListing]:
    s = db.get(MktSubscription, subscription_id)
    if s is None or s.user_id != by.id:
        raise NotFound("No such subscription.")
    return s, db.get(MktListing, s.listing_id)


def resubmit(db: Session, by: User, subscription_id: uuid.UUID, reason: str) -> MktSubscription:
    """A subscription back for changes, with a new reason: its request's next round. Commits."""
    s, listing = _own(db, by, subscription_id)
    if s.status != "CHANGES_REQUESTED":
        raise Conflict("Only a subscription back for changes can be resubmitted.")
    listing, it, live = require_published(db, listing.id)
    s.reason, s.status, s.version = _text(reason, "Reason", TEXT_MAX), "PENDING", live.version
    _submit_subscription(db, by, s, listing, it)
    _audit(db, "mkt.subscription_resubmitted", by, it)
    db.commit()
    return s


def cancel(db: Session, by: User, subscription_id: uuid.UUID) -> None:
    """The subscriber ends their subscription, or withdraws their request. Commits."""
    s, listing = _own(db, by, subscription_id)
    if s.status not in OPEN_SUBSCRIPTION:
        raise Conflict("That subscription has already ended.")
    _end(db, by, s, "CANCELLED", utcnow())
    it = _item_of(db, listing)
    if it is not None:
        _audit(db, "mkt.subscription_cancelled", by, it)
    db.commit()


def on_subscription_decided(db: Session, request: ApprovalRequest, decision: Decision, by: User, comment: str | None) -> None:
    """An owner decided on a subscription (inside the decision's transaction)."""
    s = db.get(MktSubscription, uuid.UUID(request.subject_id))
    if s is None or s.status != "PENDING":
        raise Conflict(f"{request.title} isn't waiting for a decision any more.")
    listing = db.get(MktListing, s.listing_id)
    it = _item_of(db, listing)
    if it is None or listing.status != "PUBLISHED":
        raise Conflict(f"{request.title}: it isn't in the Marketplace any more.")
    s.decided_by_id, s.decided_at = by.id, utcnow()
    subscriber = _user(db, s.user_id)
    if decision == Decision.APPROVED:
        s.status = "APPROVED"
        _audit(db, "mkt.subscription_approved", by, it, subscriber=subscriber.lan_id if subscriber else None)
        notify(db, subscriber, f"Your subscription to {it.name} was approved", "")
    elif decision == Decision.REJECTED:
        s.status = "REJECTED"
        notify(db, subscriber, f"Your subscription to {it.name} wasn't approved", comment or "")
    else:
        s.status = "CHANGES_REQUESTED"
        notify(db, subscriber, f"Changes requested on your subscription to {it.name}", comment or "")


@dataclass(frozen=True)
class Mine:
    subscription: MktSubscription
    listing: MktListing
    item_name: str  # "" when the item was deleted
    comment: str | None  # the latest decision's comment


def mine(db: Session, by: User) -> list[Mine]:
    subs = list(db.scalars(select(MktSubscription).where(MktSubscription.user_id == by.id)
                           .order_by(MktSubscription.requested_at.desc())))
    decisions = approvals.latest_decisions(db, {s.approval_request_id for s in subs if s.approval_request_id})
    out = []
    for s in subs:
        listing = db.get(MktListing, s.listing_id)
        it = _item_of(db, listing)
        d = decisions.get(s.approval_request_id) if s.approval_request_id else None
        out.append(Mine(s, listing, it.name if it else "", d.comment if d else None))
    return out


def version_comments(db: Session, versions: list[MktListingVersion]) -> dict[uuid.UUID, str | None]:
    """Each version's latest decision comment (e.g. why changes were requested)."""
    decisions = approvals.latest_decisions(db, {v.approval_request_id for v in versions if v.approval_request_id})
    return {v.id: (decisions[v.approval_request_id].comment if v.approval_request_id in decisions else None) for v in versions}


def who(db: Session, user_id: int | None) -> str | None:
    return _who(_user(db, user_id))
