import type { ListingState, SubscriptionStatus, VersionStatus } from "../../api/marketplace";

type Tone = "ok" | "info" | "warn" | "bad" | "muted";

const SUBSCRIPTION: Record<SubscriptionStatus, [string, Tone]> = {
  PENDING: ["Pending", "info"],
  CHANGES_REQUESTED: ["Changes requested", "warn"],
  APPROVED: ["Active", "ok"],
  REJECTED: ["Rejected", "bad"],
  CANCELLED: ["Cancelled", "muted"],
  ENDED: ["Ended", "muted"],
};

const VERSION: Record<VersionStatus, [string, Tone]> = {
  PENDING: ["Pending", "info"],
  CHANGES_REQUESTED: ["Changes requested", "warn"],
  APPROVED: ["Approved", "ok"],
  REJECTED: ["Rejected", "bad"],
  WITHDRAWN: ["Withdrawn", "muted"],
};

const LISTING: Record<ListingState["status"], [string, Tone]> = {
  PUBLISHED: ["Published", "ok"],
  UNPUBLISHED: ["Unpublished", "muted"],
  NEVER: ["Not published", "muted"],
};

const Pill = ([label, tone]: [string, Tone]) => <span className={`pill pill--${tone}`}>{label}</span>;

export const SubscriptionPill = ({ status }: { status: SubscriptionStatus }) => Pill(SUBSCRIPTION[status]);
export const VersionPill = ({ status }: { status: VersionStatus }) => Pill(VERSION[status]);
export const ListingPill = ({ status }: { status: ListingState["status"] }) => Pill(LISTING[status]);
export const subscriptionLabel = (s: SubscriptionStatus) => SUBSCRIPTION[s][0];

/** Why a subscription ended, in words. */
export const END_REASON: Record<string, string> = {
  CANCELLED: "Cancelled by you",
  REVOKED: "Revoked by an owner",
  UNPUBLISHED: "Unpublished",
};

/** "75%", "66.7%"; "—" when not checked. */
export const score = (q: number | null) => (q == null ? "—" : `${q}%`);
