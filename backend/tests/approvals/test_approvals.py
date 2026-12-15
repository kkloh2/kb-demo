"""Approvals (app/approvals) with Spaces' documents: submit, the inbox, decisions, rounds, bulk,
cancelling, history, and who may decide (live from the space's grants)."""

import pytest


@pytest.fixture
def people(client, login):
    for lan in ("analyst", "ben"):
        login(lan)
    return login("admin"), login("analyst"), login("ben")


@pytest.fixture
def space(client, people):
    """admin owns it; analyst is a maker; ben is a checker."""
    admin, _, _ = people
    r = client.post("/api/spaces", headers=admin, json={"name": "Credit policies",
                                                        "metadata": [{"label": "Country", "value": "Singapore"}]})
    assert r.status_code == 201, r.text
    s = r.json()
    _share(client, admin, s, "analyst", "MAKER")
    _share(client, admin, s, "ben", "CHECKER")
    return s


def _share(client, admin, space, lan_id, *roles, change=False):
    who = {"lan_id": lan_id} if change else {"people": [{"lan_id": lan_id}]}
    r = (client.put if change else client.post)(f"/api/spaces/{space['id']}/members", headers=admin,
                                                json={**who, "roles": list(roles)})
    assert r.status_code in (200, 201), r.text


def _upload(client, headers, space, *names):
    r = client.post(f"/api/spaces/{space['id']}/documents", headers=headers,
                    files=[("files", (n.rsplit("/", 1)[-1], f"content of {n}".encode(), "application/pdf")) for n in names],
                    data={"paths": list(names)})
    assert r.status_code == 201, r.text
    return {d["filename"]: d for d in r.json()}


def _submit(client, headers, space, *docs, expected=None):
    return client.post(f"/api/spaces/{space['id']}/documents/submit", headers=headers,
                       json={"ids": [d["id"] for d in docs], "expected": expected or {}})


def _doc(client, headers, space, doc):
    r = client.get(f"/api/spaces/{space['id']}/documents/{doc['id']}", headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


def _inbox(client, headers):
    r = client.get("/api/approvals?page_size=100", headers=headers)
    assert r.status_code == 200, r.text
    return r.json()["items"]


def _decide(client, headers, task, decision, comment=""):
    return client.post(f"/api/approvals/{task['id']}/decision", headers=headers,
                       json={"decision": decision, "comment": comment})


def _modules(client, headers):
    return [m["code"] for m in client.get("/api/me/access", headers=headers).json()["modules"]]


def test_approvals_is_shown_only_to_people_who_can_decide(client, people, space):
    admin, analyst, ben = people
    assert "APPROVALS" in _modules(client, ben)  # checker of the space
    assert "APPROVALS" not in _modules(client, analyst)  # maker only
    assert "APPROVALS" not in _modules(client, admin)  # owner, not a checker
    assert _inbox(client, analyst) == []


def test_submit_and_approve(client, people, space):
    _, analyst, ben = people
    doc = _upload(client, analyst, space, "Policies/a.pdf")["a.pdf"]
    assert doc["actions"]["submit"]
    r = _submit(client, analyst, space, doc)
    assert r.status_code == 200, r.text
    assert r.json()[0]["status"] == "pending_approval" and not r.json()[0]["actions"]["edit"]

    [task] = _inbox(client, ben)
    assert (task["title"], task["round"], task["kind_label"], task["submitted_by"]["lan_id"]) == ("Policies/a.pdf", 1, "Document", "analyst")
    assert task["details"]["space_name"] == "Credit policies" and task["details"]["version"] == 1
    assert client.get(f"/api/approvals/{task['id']}", headers=analyst).status_code == 404  # not theirs to decide

    assert _decide(client, ben, task, "approve").status_code == 204
    d = _doc(client, ben, space, doc)
    assert (d["status"], d["approved_version"], d["last_decision"]["decision"]) == ("approved", 1, "APPROVED")
    assert _inbox(client, ben) == []
    assert _decide(client, ben, task, "approve").status_code == 404  # already decided
    # Approved: metadata locked, and it is published.
    r = client.put(f"/api/spaces/{space['id']}/documents/{doc['id']}/metadata", headers=analyst, json={"own": []})
    assert r.status_code == 409
    published = client.get(f"/api/spaces/{space['id']}/documents?view=published", headers=analyst).json()["items"]
    assert [p["filename"] for p in published] == ["a.pdf"]


def test_changes_requested_then_next_round(client, people, space):
    _, analyst, ben = people
    doc = _upload(client, analyst, space, "a.pdf")["a.pdf"]
    _submit(client, analyst, space, doc)
    [task] = _inbox(client, ben)
    assert _decide(client, ben, task, "request_changes").status_code == 422  # a comment is needed
    assert _decide(client, ben, task, "request_changes", "Add the country").status_code == 204

    d = _doc(client, analyst, space, doc)
    assert d["status"] == "changes_requested" and d["actions"]["submit"] and d["actions"]["edit"]
    assert (d["last_decision"]["comment"], d["last_decision"]["decided_by"]) == ("Add the country", "Ben Lim")

    # Re-uploading replaces the file in the same version; resubmitting is round 2 of the same request.
    _upload(client, analyst, space, "a.pdf")
    assert _submit(client, analyst, space, doc).status_code == 200
    [task2] = _inbox(client, ben)
    assert (task2["round"], task2["request_id"]) == (2, task["request_id"])
    _decide(client, ben, task2, "approve")

    history = client.get(f"/api/spaces/{space['id']}/documents/{doc['id']}/history", headers=analyst).json()
    assert len(history) == 1 and history[0]["status"] == "APPROVED"
    assert [(r["round"], r["outcome"], (r["decision"] or {}).get("comment")) for r in history[0]["rounds"]] == [
        (2, "APPROVED", None), (1, "CHANGES_REQUESTED", "Add the country")]


def test_rejected_then_a_new_request(client, people, space):
    _, analyst, ben = people
    doc = _upload(client, analyst, space, "a.pdf")["a.pdf"]
    _submit(client, analyst, space, doc)
    [task] = _inbox(client, ben)
    assert _decide(client, ben, task, "reject", "Wrong file").status_code == 204
    assert _doc(client, analyst, space, doc)["status"] == "rejected"
    assert _submit(client, analyst, space, doc).status_code == 200
    [task2] = _inbox(client, ben)
    assert task2["request_id"] != task["request_id"] and task2["round"] == 1


def test_nobody_decides_their_own(client, people, space):
    admin, analyst, ben = people
    _share(client, admin, space, "ben", "MAKER", "CHECKER", change=True)
    doc = _upload(client, ben, space, "mine.pdf")["mine.pdf"]  # ben uploads ...
    _submit(client, analyst, space, doc)  # ... analyst submits
    assert _inbox(client, ben) == []  # ben made it
    _share(client, admin, space, "analyst", "MAKER", "CHECKER", change=True)
    assert _inbox(client, analyst) == []  # analyst submitted it
    _share(client, admin, space, "admin", "OWNER", "CHECKER", change=True)
    assert [t["title"] for t in _inbox(client, admin)] == ["mine.pdf"]


def test_deciders_follow_the_space_grants_live(client, people, space):
    admin, analyst, ben = people
    doc = _upload(client, analyst, space, "a.pdf")["a.pdf"]
    _submit(client, analyst, space, doc)
    assert len(_inbox(client, ben)) == 1
    _share(client, admin, space, "ben", "VIEWER", change=True)
    assert _inbox(client, ben) == [] and "APPROVALS" not in _modules(client, ben)


def test_bulk_decide_is_all_or_none(client, people, space):
    _, analyst, ben = people
    docs = _upload(client, analyst, space, "a.pdf", "b.pdf", "c.pdf")
    _submit(client, analyst, space, *docs.values())
    tasks = _inbox(client, ben)
    assert len(tasks) == 3
    _decide(client, ben, tasks[0], "approve")
    r = client.post("/api/approvals/decisions", headers=ben,
                    json={"task_ids": [t["id"] for t in tasks], "decision": "reject", "comment": "No"})
    assert r.status_code == 409
    assert len(_inbox(client, ben)) == 2  # nothing decided
    r = client.post("/api/approvals/decisions", headers=ben,
                    json={"task_ids": [t["id"] for t in tasks[1:]], "decision": "reject", "comment": "No"})
    assert r.json() == {"decided": 2}
    assert {_doc(client, ben, space, d)["status"] for d in docs.values()} == {"approved", "rejected"}


def test_bulk_submit_is_all_or_none(client, people, space):
    _, analyst, ben = people
    docs = _upload(client, analyst, space, "a.pdf", "b.pdf")
    a, b = docs["a.pdf"], docs["b.pdf"]
    _submit(client, analyst, space, a)
    assert _submit(client, analyst, space, a, b).status_code == 409  # a is waiting already
    assert _submit(client, analyst, space, b, expected={b["id"]: "rejected"}).status_code == 409  # changed since
    assert _doc(client, analyst, space, b)["status"] == "draft"
    assert len(_inbox(client, ben)) == 1
    # While it waits, a new file for it is refused.
    r = client.post(f"/api/spaces/{space['id']}/documents", headers=analyst,
                    files=[("files", ("a.pdf", b"v2", "application/pdf"))], data={"paths": ["a.pdf"]})
    assert r.status_code == 409


def test_deleting_cancels_the_open_request(client, people, space):
    admin, analyst, ben = people
    docs = _upload(client, analyst, space, "a.pdf", "b.pdf")
    _submit(client, analyst, space, *docs.values())
    first, second = _inbox(client, ben)
    _decide(client, ben, first, "request_changes", "Fix it")
    changed = next(d for d in docs.values() if d["filename"] == first["title"])
    r = client.post(f"/api/spaces/{space['id']}/documents/delete", headers=analyst, json={"ids": [changed["id"]]})
    assert r.status_code == 204
    history = client.get(f"/api/spaces/{space['id']}/documents/{changed['id']}/history", headers=admin)
    assert history.status_code == 404  # deleted
    # Deleting the space cancels what is still waiting.
    assert len(_inbox(client, ben)) == 1
    assert client.delete(f"/api/spaces/{space['id']}", headers=admin).status_code == 204
    assert _inbox(client, ben) == []
    assert _decide(client, ben, second, "approve").status_code == 404


def test_viewers_see_only_the_approving_request(client, people, space):
    admin, analyst, ben = people
    doc = _upload(client, analyst, space, "a.pdf")["a.pdf"]
    _submit(client, analyst, space, doc)
    [t] = _inbox(client, ben)
    _decide(client, ben, t, "request_changes", "Fix")
    _submit(client, analyst, space, doc)
    [t] = _inbox(client, ben)
    _decide(client, ben, t, "approve")
    _upload(client, analyst, space, "a.pdf")  # version 2, a draft
    _submit(client, analyst, space, doc)
    _share(client, admin, space, "admin", "OWNER", "VIEWER", change=True)
    url = f"/api/spaces/{space['id']}/documents/{doc['id']}/history"
    assert len(client.get(url, headers=analyst).json()) == 2  # maker: both requests
    seen = client.get(url, headers=admin).json()  # viewer (and owner): only what approved version 1
    assert [(h["status"], h["subject_version"]) for h in seen] == [("APPROVED", 1)]


def test_the_inbox_is_paged_searched_and_filtered(client, people, space):
    admin, analyst, ben = people
    other = client.post("/api/spaces", headers=admin, json={"name": "Market risk"}).json()
    _share(client, admin, other, "analyst", "MAKER")
    _share(client, admin, other, "ben", "CHECKER")
    _submit(client, analyst, space, *_upload(client, analyst, space, *[f"c{i:02}.pdf" for i in range(11)]).values())
    _submit(client, analyst, other, *_upload(client, analyst, other, "m.pdf").values())
    first = client.get("/api/approvals?page_size=10", headers=ben).json()
    assert (len(first["items"]), first["total"]) == (10, 12)
    assert [k["code"] for k in first["kinds"]] == ["SPACE_DOCUMENT", "MARKETPLACE_PUBLISH",
                                                   "MARKETPLACE_SUBSCRIPTION"]  # every registered kind
    assert client.get("/api/approvals?kind=SPACE_DOCUMENT", headers=ben).json()["total"] == 12
    assert client.get("/api/approvals?kind=OTHER", headers=ben).json()["total"] == 0
    assert client.get("/api/approvals?q=c1", headers=ben).json()["total"] == 1  # c10.pdf
    by_name = client.get("/api/approvals?sort=title&dir=desc&page_size=10", headers=ben).json()["items"]
    assert by_name[0]["title"] == "m.pdf"
