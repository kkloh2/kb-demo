"""Marketplace: spaces and business domains published as products, and subscriptions to them.

    models.py      mkt_listing, mkt_listing_version, mkt_subscription
    service.py     publishing (versions), unpublishing, the catalogs, subscribing
    approvals.py   the two approval kinds (publishing, subscribing), their workflow steps and default flows
    router.py      /api/marketplace
    schemas.py     request and response bodies

A space published is a knowledge product (Knowledge Product Catalog); a business domain published is a
data product listing (Data Product Catalog). An owner declares a version and submits it; the Admin
group approves it on the Approvals page (self-approval allowed for now); the latest approved version is
live until the owner unpublishes. A subscription is a record only: it grants nothing in the portal; a
process outside it acts on approved subscriptions. Unpublishing ends every subscription.
"""
