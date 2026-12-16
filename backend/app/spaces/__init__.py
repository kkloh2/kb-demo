"""Spaces: places to keep documents with a maker-checker life cycle (ported from Doc Hub on the
document-views branch, onto this branch's access model).

    models.py      space, space_document, space_document_version, space_metadata_field, space_metadata_value
    service.py     spaces: create, change, delete; what each person may do in one
    members.py     sharing a space: users and groups, each with one or more roles
    metadata.py    a space's metadata fields and each document's copy of them
    versions.py    document versions, and who sees which
    documents.py   upload, metadata, delete, discard and restore versions
    hooks.py       what other features do after files change (the document checker checks them)
    router.py      /api/spaces
"""
