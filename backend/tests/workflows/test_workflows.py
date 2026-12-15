"""Workflows (app/workflows) with Spaces' approvals: the default flow, checking and publishing flows,
a space choosing one, multi-level reviews, groups, refusals and pinned versions."""

import copy

import pytest

DEFAULT = "SPACES.DOCUMENT_APPROVAL"


@pytest.fixture
def people(client, login):
    for lan in ("analyst", "ben"):
        login(lan)
    return login("admin"), login("analyst"), login("ben")


@pytest.fixture
def space(client, people):
    """admin owns it; analyst is a maker; ben is a checker."""
    admin, _, _ = people
    s = client.post("/api/spaces", headers=admin, json={"name": "Credit policies"}).json()
    _roles(client, admin, s, "analyst", "MAKER", new=True)
    _roles(client, admin, s, "ben", "CHECKER", new=True)
    return s


def _roles(client, admin, space, lan_id, *roles, new=False):
    who = {"people": [{"lan_id": lan_id}]} if new else {"lan_id": lan_id}
    r = (client.post if new else client.put)(f"/api/spaces/{space['id']}/members", headers=admin,
                                             json={**who, "roles": list(roles)})
    assert r.status_code in (200, 201), r.text


def _flow(code="SPACES.TWO_LEVEL", second_role="OWNER", group=None, changes_to="submit"):
    """Maker submits; a checker reviews; then a second review (role, optionally in a group)."""
    second = {"role": second_role, **({"group": group} if group else {})}
    return {"code": code, "name": "Two-level approval", "start": "submit", "steps": [
        {"id": "submit", "type": "SPACE_DOCUMENT_SUBMIT", "name": "Submitted", "role": {"role": "MAKER"},
         "on": {"PASSED": "check", "FAILED": "END:UNAUTHORIZED"}},
        {"id": "check", "type": "SPACE_DOCUMENT_REVIEW", "name": "Checker review", "role": {"role": "CHECKER"},
         "on": {"APPROVED": "final", "REJECTED": "END:REJECTED", "CHANGES_REQUESTED": "submit"}},
        {"id": "final", "type": "SPACE_DOCUMENT_REVIEW", "name": "Final review", "role": second,
         "on": {"APPROVED": "END:APPROVED", "REJECTED": "END:REJECTED", "CHANGES_REQUESTED": changes_to}},
    ]}


def _create(client, admin, definition):
    r = client.post("/api/workflows", headers=admin, json={"definition": definition})
    assert r.status_code == 201, r.text
    return r.json()


def _use(client, admin, space, wf):
    r = client.put(f"/api/spaces/{space['id']}/workflow", headers=admin, json={"workflow_id": wf["id"]})
    assert r.status_code == 200, r.text
    return r.json()


def _upload_and_submit(client, headers, space, name="a.pdf"):
    r = client.post(f"/api/spaces/{space['id']}/documents", headers=headers,
                    files=[("files", (name, b"content", "application/pdf"))], data={"paths": [name]})
    assert r.status_code == 201, r.text
    doc = r.json()[0]
    return doc, client.post(f"/api/spaces/{space['id']}/documents/submit", headers=headers, json={"ids": [doc["id"]]})


def _inbox(client, headers):
    return client.get("/api/approvals?page_size=100", headers=headers).json()["items"]


def _decide(client, headers, task, decision, comment=""):
    r = client.post(f"/api/approvals/{task['id']}/decision", headers=headers, json={"decision": decision, "comment": comment})
    assert r.status_code == 204, r.text


def _status(client, headers, space, doc):
    return client.get(f"/api/spaces/{space['id']}/documents/{doc['id']}", headers=headers).json()["status"]


def test_the_default_flow_is_there_and_only_admins_manage_flows(client, people, space):
    admin, analyst, _ = people
    listed = [w for w in client.get("/api/workflows", headers=admin).json()["items"] if w["code"].startswith("SPACES.")]
    assert [(w["code"], w["is_default"], w["latest_version"]) for w in listed] == [(DEFAULT, True, 1)]
    assert [s["id"] for s in listed[0]["steps"]] == ["submit", "review"]
    assert client.get("/api/workflows", headers=analyst).status_code == 403
    mine = client.get(f"/api/spaces/{space['id']}/workflow", headers=admin).json()
    assert (mine["current"]["code"], mine["chosen"]) == (DEFAULT, False)
    assert client.get(f"/api/spaces/{space['id']}/workflow", headers=analyst).status_code == 403  # owners only


@pytest.mark.parametrize("change, message", [
    (lambda f: f["steps"][1].update(type="NOPE"), "no step type 'NOPE'"),
    (lambda f: f["steps"][1]["on"].pop("REJECTED"), '"on" needs exactly'),
    (lambda f: f["steps"][1]["role"].update(role="BOSS"), "isn't a space role"),
    (lambda f: f["steps"][2]["role"].update(group="NO_SUCH_GROUP"), "no user group"),
    (lambda f: f["steps"][1]["on"].update(APPROVED="nowhere"), "isn't a step or END"),
    (lambda f: f.update(start="later"), "isn't a step"),
])
def test_flows_are_checked(client, people, change, message):
    admin, _, _ = people
    flow = _flow()
    change(flow)
    r = client.post("/api/workflows/validate", headers=admin, json={"definition": flow})
    assert r.status_code == 422 and message in r.json()["detail"], r.text
    assert client.post("/api/workflows/validate", headers=admin, json={"definition": _flow()}).json()["ok"]


def test_two_levels_and_nobody_decides_twice(client, people, space):
    admin, analyst, ben = people
    _use(client, admin, space, _create(client, admin, _flow()))
    _roles(client, admin, space, "ben", "OWNER", "CHECKER")  # ben could do both levels ...
    doc, r = _upload_and_submit(client, analyst, space)
    assert r.status_code == 200, r.text
    [t1] = _inbox(client, ben)
    assert t1["step"] == "Checker review" and _inbox(client, admin) == []  # admin isn't a checker
    _decide(client, ben, t1, "approve")
    assert _status(client, analyst, space, doc) == "pending_approval"  # the next level is waiting
    assert _inbox(client, ben) == []  # ... but not both in one round
    [t2] = _inbox(client, admin)
    assert t2["step"] == "Final review" and t2["round"] == 1
    _decide(client, admin, t2, "approve")
    assert _status(client, analyst, space, doc) == "approved"
    [h] = client.get(f"/api/spaces/{space['id']}/documents/{doc['id']}/history", headers=analyst).json()
    assert [(r["step"], r["outcome"]) for r in h["rounds"]] == [("Final review", "APPROVED"), ("Checker review", "APPROVED")]


def test_changes_at_the_second_level_start_a_new_round(client, people, space):
    admin, analyst, ben = people
    _use(client, admin, space, _create(client, admin, _flow()))
    doc, _ = _upload_and_submit(client, analyst, space)
    _decide(client, ben, _inbox(client, ben)[0], "approve")
    _decide(client, admin, _inbox(client, admin)[0], "request_changes", "Add the date")
    assert _status(client, analyst, space, doc) == "changes_requested"
    assert client.post(f"/api/spaces/{space['id']}/documents/submit", headers=analyst,
                       json={"ids": [doc["id"]]}).status_code == 200
    [t] = _inbox(client, ben)
    assert (t["step"], t["round"]) == ("Checker review", 2)  # back to the start of the flow


def test_a_group_narrows_who_decides(client, people, space):
    admin, analyst, ben = people
    r = client.post("/api/groups", headers=admin, json={"name": "Compliance", "code": "COMPLIANCE", "owners": ["admin"]})
    assert r.status_code == 201, r.text
    _use(client, admin, space, _create(client, admin, _flow(second_role="CHECKER", group="COMPLIANCE")))
    _roles(client, admin, space, "admin", "OWNER", "CHECKER")
    doc, _ = _upload_and_submit(client, analyst, space)
    _decide(client, ben, _inbox(client, ben)[0], "approve")
    assert [t["step"] for t in _inbox(client, admin)] == ["Final review"]  # admin: checker and in Compliance
    assert client.put("/api/groups/COMPLIANCE/members/ben", headers=admin, json={"is_owner": True}).status_code == 200
    assert client.delete("/api/groups/COMPLIANCE/members/admin", headers=admin).status_code == 204  # ben owns it now
    assert _inbox(client, admin) == []  # no longer in the group
    assert _inbox(client, ben) == []  # in the group, but decided the first level
    assert _status(client, analyst, space, doc) == "pending_approval"


def test_a_flow_can_refuse_the_submission(client, people, space):
    admin, analyst, _ = people
    flow = _flow(code="SPACES.OWNERS_SUBMIT")
    flow["steps"][0]["role"] = {"role": "OWNER"}
    _use(client, admin, space, _create(client, admin, flow))
    doc, r = _upload_and_submit(client, analyst, space)
    assert r.status_code == 409 and "Alex Tan isn't an owner of Credit policies" in r.json()["detail"], r.text
    assert _status(client, analyst, space, doc) == "draft"  # nothing was submitted


def test_running_requests_keep_their_version(client, people, space):
    admin, analyst, ben = people
    wf = _create(client, admin, _flow())
    _use(client, admin, space, wf)
    first, _ = _upload_and_submit(client, analyst, space, "first.pdf")
    one_level = copy.deepcopy(_flow())
    one_level["steps"][1]["on"]["APPROVED"] = "END:APPROVED"
    one_level["steps"].pop()
    r = client.post(f"/api/workflows/{wf['id']}/versions", headers=admin, json={"definition": one_level})
    assert r.status_code == 200 and r.json()["latest_version"] == 2, r.text
    assert client.post(f"/api/workflows/{wf['id']}/versions", headers=admin,
                       json={"definition": one_level}).status_code == 409  # nothing changed
    second, _ = _upload_and_submit(client, analyst, space, "second.pdf")
    for t in _inbox(client, ben):
        _decide(client, ben, t, "approve")
    assert _status(client, analyst, space, second) == "approved"  # version 2: one level
    assert _status(client, analyst, space, first) == "pending_approval"  # version 1: a second level waits
    assert [t["title"] for t in _inbox(client, admin)] == ["first.pdf"]


def test_owners_choose_the_spaces_flow(client, people, space):
    admin, analyst, _ = people
    wf = _create(client, admin, _flow())
    used = lambda: {w["code"]: w["used_by"] for w in client.get("/api/workflows", headers=admin).json()["items"]  # noqa: E731
                    if w["code"].startswith("SPACES.")}
    assert used() == {DEFAULT: 1, "SPACES.TWO_LEVEL": 0}  # the space chose nothing, so it uses the default
    out = _use(client, admin, space, wf)
    assert used() == {DEFAULT: 0, "SPACES.TWO_LEVEL": 1}
    assert (out["current"]["code"], out["chosen"]) == ("SPACES.TWO_LEVEL", True)
    assert {c["code"] for c in out["choices"]} == {DEFAULT, "SPACES.TWO_LEVEL"}
    assert client.put(f"/api/spaces/{space['id']}/workflow", headers=analyst,
                      json={"workflow_id": wf["id"]}).status_code == 403
    detail = client.get(f"/api/workflows/{wf['id']}", headers=admin).json()
    assert detail["used_by_names"] == ["Credit policies"] and detail["versions"][0]["published_by"] == "admin"


def test_owners_with_a_review_step_see_approvals(client, people, space):
    admin, analyst, ben = people
    _use(client, admin, space, _create(client, admin, _flow()))
    modules = lambda h: [m["code"] for m in client.get("/api/me/access", headers=h).json()["modules"]]
    assert "APPROVALS" not in modules(admin)
    _upload_and_submit(client, analyst, space)
    _decide(client, ben, _inbox(client, ben)[0], "approve")
    assert "APPROVALS" in modules(admin)  # something is waiting for them now


def test_a_reviewer_can_open_what_waits_for_them(client, people, space):
    admin, analyst, ben = people
    _use(client, admin, space, _create(client, admin, _flow()))  # the second level is for owners
    doc, _ = _upload_and_submit(client, analyst, space)
    url = f"/api/spaces/{space['id']}/documents/{doc['id']}"
    assert client.get(url, headers=admin).status_code == 404  # an owner doesn't see drafts or pending ones ...
    _decide(client, ben, _inbox(client, ben)[0], "approve")
    assert client.get(url, headers=admin).json()["status"] == "pending_approval"  # ... until it waits for them
    assert client.get(f"{url}/file", headers=admin).status_code == 200
    assert len(client.get(f"{url}/history", headers=admin).json()[0]["rounds"]) == 2
    _decide(client, admin, _inbox(client, admin)[0], "approve")
    assert client.get(url, headers=admin).json()["status"] == "approved"  # published: everyone sees it
