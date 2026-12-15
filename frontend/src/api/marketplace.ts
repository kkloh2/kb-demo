/** Marketplace: spaces (knowledge products) and business domains (data product listings) published by their owners,
 *  and subscriptions to them. A subscription is a record only: it grants nothing in the portal (see backend
 *  app/marketplace). */

import { api } from "./http";
import { listQuery, type ListParams, type Page } from "./paging";

export type CatalogKind = "DATA" | "KNOWLEDGE";
export type SubscriptionStatus = "PENDING" | "CHANGES_REQUESTED" | "APPROVED" | "REJECTED" | "CANCELLED" | "ENDED";
export type VersionStatus = "PENDING" | "CHANGES_REQUESTED" | "APPROVED" | "REJECTED" | "WITHDRAWN";

export const CATALOG_LABEL: Record<CatalogKind, string> = {
  DATA: "Data Product Catalog",
  KNOWLEDGE: "Knowledge Product Catalog",
};

export interface CatalogItem {
  id: string; // the listing
  kind: CatalogKind;
  item_id: string; // the space or business domain
  name: string;
  description: string;
  version: string; // the live version
  published_at: string;
  subscribers: number; // approved subscriptions
  quality: number | null; // DATA: the average Quality score of its data contracts (null: not checked)
  my_subscription: { id: string; status: SubscriptionStatus } | null;
}

export interface ListingVersion {
  id: string;
  version: string;
  notes: string;
  status: VersionStatus;
  submitted_by: string | null;
  submitted_at: string;
  decided_by: string | null;
  decided_at: string | null;
  comment: string | null; // the latest decision's comment
}

export interface CatalogDetail extends CatalogItem {
  owners: string[];
  versions: ListingVersion[]; // approved ones, newest first
  products: { name: string; product_domain: string; tables: number }[]; // DATA
  knowledge_bases: string[]; // KNOWLEDGE
  documents: number; // KNOWLEDGE: approved documents
}

export interface MySubscription {
  id: string;
  listing_id: string;
  kind: CatalogKind;
  catalog: string;
  name: string; // "" when the space or business domain was deleted
  version: string;
  reason: string;
  status: SubscriptionStatus;
  end_reason: "CANCELLED" | "REVOKED" | "UNPUBLISHED" | null;
  requested_at: string;
  decided_at: string | null;
  ended_at: string | null;
  comment: string | null;
}

/** An owner's view of their space's or business domain's listing. */
export interface ListingState {
  listing_id: string | null;
  status: "PUBLISHED" | "UNPUBLISHED" | "NEVER";
  live_version: string | null;
  published_at: string | null;
  unpublished_at: string | null;
  subscribers: number;
  versions: ListingVersion[]; // every version, newest first
}

export interface Subscriber {
  id: string;
  lan_id: string;
  name: string;
  reason: string;
  status: SubscriptionStatus;
  end_reason: MySubscription["end_reason"];
  version: string;
  requested_at: string;
  decided_at: string | null;
  ended_at: string | null;
}

const post = (body?: unknown) => ({ method: "POST", ...(body === undefined ? {} : { body: JSON.stringify(body) }) });

export const listCatalog = (t: string, kind: CatalogKind, p: ListParams) =>
  api<Page<CatalogItem>>(t, `/marketplace/catalog?${listQuery(p, { kind })}`);
export const getCatalogItem = (t: string, id: string) => api<CatalogDetail>(t, `/marketplace/catalog/${id}`);
export const subscribe = (t: string, id: string, reason: string) =>
  api<{ id: string; status: SubscriptionStatus }>(t, `/marketplace/catalog/${id}/subscriptions`, post({ reason }));

export const mySubscriptions = (t: string, p: ListParams, status = "") =>
  api<Page<MySubscription>>(t, `/marketplace/subscriptions?${listQuery(p, { status })}`);
export const resubmitSubscription = (t: string, id: string, reason: string) =>
  api<{ id: string; status: SubscriptionStatus }>(t, `/marketplace/subscriptions/${id}/resubmit`, post({ reason }));
export const cancelSubscription = (t: string, id: string) => api<void>(t, `/marketplace/subscriptions/${id}/cancel`, post());

const item = (kind: CatalogKind, id: string) => `/marketplace/items/${kind}/${id}`;
export const getListingState = (t: string, kind: CatalogKind, id: string) => api<ListingState>(t, item(kind, id));
export const publishVersion = (t: string, kind: CatalogKind, id: string, body: { version: string; notes: string }) =>
  api<ListingVersion>(t, `${item(kind, id)}/versions`, post(body));
export const withdrawVersion = (t: string, kind: CatalogKind, id: string, versionId: string) =>
  api<void>(t, `${item(kind, id)}/versions/${versionId}/withdraw`, post());
export const unpublish = (t: string, kind: CatalogKind, id: string) => api<void>(t, `${item(kind, id)}/unpublish`, post());
export const listSubscribers = (t: string, kind: CatalogKind, id: string, p: ListParams, status = "") =>
  api<Page<Subscriber>>(t, `${item(kind, id)}/subscribers?${listQuery(p, { status })}`);
export const revokeSubscription = (t: string, kind: CatalogKind, id: string, subscriptionId: string) =>
  api<void>(t, `${item(kind, id)}/subscribers/${subscriptionId}/revoke`, post());
