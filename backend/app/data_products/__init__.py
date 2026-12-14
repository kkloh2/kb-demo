"""Data products: one or more warehouse tables curated into a product that users subscribe to from
the marketplace (through the data product catalogue). The producer's side, like knowledge bases.

    models.py      domains, data products, their contracts (ODPS, ODCS), columns, quality rules and
                   quality check runs, approval evidence
    contracts.py   read the product contract (ODPS YAML) and the port contracts (ODCS v3 YAML)
    approvals.py   the approval evidence files
    service.py     domains and data products: create; what a user can see
    monitoring.py  Product Monitoring: each data contract's quality check runs
    router.py      /api/data-products
    schemas.py     request and response bodies

Access is the users module's: the Data Products system (catalog.py, shown as "Product Dashboard")
has USER at its root and OWNER / VIEWER on each data product. Members of the Admin group create
domains and data products; a data product's creator becomes OWNER.

The quality rules are checked by a separate job, run and maintained outside the portal: it reads
dc_quality_rule (each data contract's rules) and writes dc_quality_run (each rule's result in it). The
portal shows them in Product Monitoring.
"""
