"""Knowledge bases: SharePoint document libraries whose selected folders and files are synced into
Enterprise Data & Knowledge Portal's local storage, modelled on Amazon Quick's knowledge bases.

    models.py     knowledge_base, kb_scope, kb_item, kb_sync_run, kb_sync_item
    token.py      where the Microsoft Graph bearer token comes from (pluggable; never stored)
    graph.py      a small Graph client: resolve a library link, list a folder, download a file
    sync.py       the sync: crawl the selection, download, mark each item's status, keep a report
    scheduler.py  starts DAILY syncs when they're due (a background thread)
    service.py    create, change, delete; what a user can see
    router.py     /api/knowledge-bases
    schemas.py    request and response bodies

Access is the users module's: the Knowledge bases system (catalog.py) has ADMIN and USER at its
root and OWNER / VIEWER on each knowledge base. Only ADMIN (given to the bootstrap administrators)
can create one; its creator becomes OWNER.
"""
