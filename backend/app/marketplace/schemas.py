import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.core.limits import TEXT_MAX
from app.core.paging import Page

Kind = Literal["DATA", "KNOWLEDGE"]


class MySubscriptionRef(BaseModel):
    id: uuid.UUID
    status: str = Field(description="PENDING, CHANGES_REQUESTED, APPROVED, REJECTED, CANCELLED or ENDED")


class CatalogItemOut(BaseModel):
    """A published listing, as its catalog shows it."""

    id: uuid.UUID
    kind: Kind
    item_id: uuid.UUID = Field(description="The space (KNOWLEDGE) or business domain (DATA)")
    name: str
    description: str
    version: str = Field(description="The live version")
    published_at: datetime
    subscribers: int = Field(description="Approved subscriptions")
    quality: float | None = Field(description="DATA: the average Quality score of its data contracts (None: not checked)")
    my_subscription: MySubscriptionRef | None = Field(description="Your latest subscription to it")


class VersionOut(BaseModel):
    id: uuid.UUID
    version: str
    notes: str
    status: str = Field(description="PENDING, CHANGES_REQUESTED, APPROVED, REJECTED or WITHDRAWN")
    submitted_by: str | None
    submitted_at: datetime
    decided_by: str | None
    decided_at: datetime | None
    comment: str | None = Field(description="The latest decision's comment")


class ProductOut(BaseModel):
    name: str
    product_domain: str
    tables: int


class CatalogDetailOut(CatalogItemOut):
    owners: list[str]
    versions: list[VersionOut] = Field(description="Approved versions, newest first")
    products: list[ProductOut] = Field(description="DATA: its data products")
    knowledge_bases: list[str] = Field(description="KNOWLEDGE: its knowledge bases")
    documents: int = Field(description="KNOWLEDGE: its approved documents")


class SubscribeIn(BaseModel):
    reason: str = Field(min_length=1, max_length=TEXT_MAX)


class MySubscriptionOut(BaseModel):
    id: uuid.UUID
    listing_id: uuid.UUID
    kind: Kind
    catalog: str
    name: str = Field(description="The space or business domain ('' when it was deleted)")
    version: str = Field(description="The live version when requested")
    reason: str
    status: str
    end_reason: str | None = Field(description="CANCELLED, REVOKED or UNPUBLISHED")
    requested_at: datetime
    decided_at: datetime | None
    ended_at: datetime | None
    comment: str | None = Field(description="The latest decision's comment")


class PublishIn(BaseModel):
    version: str = Field(min_length=1, max_length=64)
    notes: str = Field(default="", max_length=TEXT_MAX)


class ListingStateOut(BaseModel):
    """An owner's view of their item's listing."""

    listing_id: uuid.UUID | None
    status: str = Field(description="PUBLISHED, UNPUBLISHED or NEVER (never submitted)")
    live_version: str | None
    published_at: datetime | None
    unpublished_at: datetime | None
    subscribers: int
    versions: list[VersionOut] = Field(description="Every version, newest first")


class SubscriberOut(BaseModel):
    id: uuid.UUID
    lan_id: str
    name: str
    reason: str
    status: str
    end_reason: str | None
    version: str
    requested_at: datetime
    decided_at: datetime | None
    ended_at: datetime | None


SubscriberPage = Page[SubscriberOut]
