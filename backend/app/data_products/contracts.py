"""Reading a data product's contracts, all YAML:

    product contract    Open Data Product Standard (ODPS): kind: DataProduct. Its inputPorts and
                        outputPorts (at least one of each) each name a contract (contractId)
    port contracts      Open Data Contract Standard v3 (ODCS): kind: DataContract, one per contract a
                        port names; its `schema` lists the tables (objects) and their columns (properties),
                        each with optional data quality rules (`quality`: see rules())

    read(what, name, content)               check one upload: a .yaml/.yml file, UTF-8, not too large
    parse(product, inputs, outputs)         all of them parsed and matched up: each port gets the
                                            uploaded contract whose id it names -> Parsed
    specification(product_text)             the data product page's Product specification, from the
                                            product contract -> Specification (read when shown; never refuses)

A data contract's tables, columns and rules are read once, when it's first uploaded, and kept in
dc_table, dc_table_column and dc_quality_rule: pages read those, not the YAML.

Only what the portal uses is checked: each file's kind, apiVersion and id; the product's name and
ports; each port contract's tables, columns and quality rules; and that the contracts uploaded for the
input (output) ports are exactly the ones those ports name. Everything else in the files is kept as
uploaded.
"""

import hashlib
import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from app.core.errors import InvalidRequest

MAX_KB = 512  # per contract file
EXTENSIONS = (".yaml", ".yml")


@dataclass(frozen=True)
class Upload:
    file_name: str
    text: str

    @property
    def size(self) -> int:
        return len(self.text.encode())

    @property
    def sha256(self) -> str:
        return hashlib.sha256(self.text.encode()).hexdigest()


@dataclass(frozen=True)
class Column:
    name: str
    type: str | None  # the physical type, if the contract gives one
    required: bool
    logical_type: str | None = None
    primary_key: bool = False
    description: str = ""


@dataclass(frozen=True)
class Rule:
    """One data quality rule (ODCS v3 `quality`), on a table or one of its columns."""

    column: str | None  # None: on the table
    position: int  # its order among its table's rules (the table's own first), from 0
    type: str  # library, sql, text or custom
    name: str = ""
    description: str = ""
    metric: str | None = None  # library: nullValues, missingValues, invalidValues, duplicateValues, rowCount
    arguments: dict | None = None  # library: e.g. validValues, pattern
    query: str | None = None  # sql
    operator: str | None = None  # mustBe, mustBeLessThan, ...
    threshold: object = None  # a number, or [low, high] for the between operators
    unit: str | None = None
    dimension: str | None = None
    severity: str | None = None
    business_impact: str | None = None
    schedule: str | None = None
    scheduler: str | None = None
    definition: dict = field(default_factory=dict)  # the rule as written


@dataclass(frozen=True)
class Table:
    name: str
    physical_name: str
    columns: tuple[Column, ...]
    rules: tuple[Rule, ...] = ()
    description: str = ""


@dataclass(frozen=True)
class PortContract:
    """A port of the product, and the contract uploaded for it."""

    kind: str  # INPUT or OUTPUT
    port_name: str
    contract_id: str  # the id the port names (= the contract's id)
    upload: Upload
    contract_name: str
    contract_version: str
    tables: tuple[Table, ...]
    contract_status: str = ""
    contract_domain: str = ""
    contract_tenant: str = ""
    api_version: str = ""


@dataclass(frozen=True)
class Parsed:
    product_id: str
    product_name: str
    product_version: str
    product_status: str
    product_domain: str
    product_tenant: str
    description: str  # its description (or purpose)
    owners: tuple[str, ...]  # team members with role owner (name, else LAN ID)
    ports: tuple[PortContract, ...] = field(default_factory=tuple)

    @property
    def output_tables(self) -> tuple[Table, ...]:
        """The output ports' tables (once each, if two ports share a contract)."""
        out: dict[str, Table] = {}
        for p in self.ports:
            if p.kind == "OUTPUT":
                for t in p.tables:
                    out.setdefault(t.physical_name.lower(), t)
        return tuple(out.values())


def read(what: str, name: str, content: bytes) -> Upload:
    """One contract file, checked: YAML by its name, UTF-8, at most MAX_KB."""
    clean = Path((name or "").replace("\\", "/")).name.strip()
    if not clean.lower().endswith(EXTENSIONS):
        raise InvalidRequest(f"The {what} must be a YAML file (.yaml or .yml).")
    if len(content) > MAX_KB * 1024:
        raise InvalidRequest(f"The {what} is larger than {MAX_KB} KB.")
    if not content.strip():
        raise InvalidRequest(f"The {what} is empty.")
    try:
        return Upload(clean[:255], content.decode("utf-8-sig"))
    except UnicodeDecodeError:
        raise InvalidRequest(f"The {what} isn't UTF-8 text.") from None


def _load(what: str, text: str) -> dict:
    try:
        doc = yaml.safe_load(text)
    except yaml.YAMLError as e:
        mark = getattr(e, "problem_mark", None)
        where = f" (line {mark.line + 1})" if mark is not None else ""
        raise InvalidRequest(f"The {what} isn't valid YAML{where}.") from None
    if not isinstance(doc, dict):
        raise InvalidRequest(f"The {what} isn't a YAML document of fields.")
    return doc


def _text(doc: dict, key: str) -> str:
    value = doc.get(key)
    return "" if value is None else str(value).strip()


def _need(what: str, doc: dict, key: str) -> str:
    value = _text(doc, key)
    if not value:
        raise InvalidRequest(f"The {what} has no {key}.")
    return value


def _product(text: str) -> dict:
    what = "product contract"
    doc = _load(what, text)
    if _text(doc, "kind") != "DataProduct":
        raise InvalidRequest("The product contract isn't an Open Data Product Standard file (kind: DataProduct).")
    _need(what, doc, "apiVersion")
    _need(what, doc, "id")
    _need(what, doc, "name")
    return doc


PORTS = (("INPUT", "inputPorts", "input"), ("OUTPUT", "outputPorts", "output"))


def _ports(doc: dict) -> list[tuple[str, str, str]]:
    """(kind, port name, contract id) of every port: at least one input and one output port, each with
    a name and a contractId, names not repeated."""
    out = []
    for kind, key, word in PORTS:
        ports = doc.get(key)
        if not isinstance(ports, list) or not ports:
            raise InvalidRequest(f"The product contract has no {word} ports ({key}). A data product needs at least one.")
        seen: set[str] = set()
        for port in ports:
            name = _text(port, "name") if isinstance(port, dict) else ""
            if not name:
                raise InvalidRequest(f"An {word} port in the product contract has no name.")
            if name.lower() in seen:
                raise InvalidRequest(f"The product contract names {word} port {name} twice.")
            seen.add(name.lower())
            contract_id = _text(port, "contractId")
            if not contract_id:
                raise InvalidRequest(f"{word.capitalize()} port {name} in the product contract has no contractId.")
            out.append((kind, name, contract_id))
    return out


def _columns(table: str, props, where: str) -> tuple[Column, ...]:
    if not isinstance(props, list) or not props:
        raise InvalidRequest(f"Table {table} in {where} has no columns (properties).")
    out: list[Column] = []
    seen: set[str] = set()
    for p in props:
        if not isinstance(p, dict) or not _text(p, "name"):
            raise InvalidRequest(f"A column of table {table} in {where} has no name.")
        name = _text(p, "name")
        if name.lower() in seen:
            raise InvalidRequest(f"Table {table} in {where} names column {name} twice.")
        seen.add(name.lower())
        out.append(Column(name, _text(p, "physicalType") or None, bool(p.get("required", False)),
                          logical_type=_text(p, "logicalType") or None, primary_key=bool(p.get("primaryKey", False)),
                          description=_description(p.get("description"))))
    return tuple(out)


RULE_TYPES = ("library", "sql", "text", "custom")
METRICS = ("nullValues", "missingValues", "invalidValues", "duplicateValues", "rowCount")
OPERATORS = ("mustBe", "mustNotBe", "mustBeGreaterThan", "mustBeGreaterOrEqualTo", "mustBeLessThan",
             "mustBeLessOrEqualTo", "mustBeBetween", "mustNotBeBetween")
DIMENSIONS = ("accuracy", "completeness", "conformity", "consistency", "coverage", "timeliness", "uniqueness")


def _number(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _rule(q, where: str, column: str | None, position: int) -> Rule:
    """One quality rule, checked: what it is (type), what it measures (metric or query) and the one
    threshold it's held to. `where` names it in messages."""
    if not isinstance(q, dict):
        raise InvalidRequest(f"A quality rule on {where} isn't a set of fields.")
    label = f"Quality rule {_text(q, 'name')!r} on {where}" if _text(q, "name") else f"A quality rule on {where}"
    kind = (_text(q, "type") or "library").lower()
    if kind not in RULE_TYPES:
        raise InvalidRequest(f"{label} has type {_text(q, 'type')}: use {', '.join(RULE_TYPES)}.")
    metric = _text(q, "metric") or _text(q, "rule") or None  # `rule` is what ODCS 3.0 called it
    query = _text(q, "query") or None
    if kind == "library":
        if not metric:
            raise InvalidRequest(f"{label} has no metric.")
        if metric not in METRICS:
            raise InvalidRequest(f"{label} has metric {metric}: use {', '.join(METRICS)}.")
    if kind == "sql" and not query:
        raise InvalidRequest(f"{label} is an SQL rule without a query.")
    if kind == "custom" and not _text(q, "engine"):
        raise InvalidRequest(f"{label} is a custom rule without an engine.")
    if kind == "text" and not _description(q.get("description")):
        raise InvalidRequest(f"{label} is a text rule without a description.")
    given = [op for op in OPERATORS if op in q]
    if len(given) > 1:
        raise InvalidRequest(f"{label} has {' and '.join(given)}: give one threshold.")
    if not given and kind in ("library", "sql"):
        raise InvalidRequest(f"{label} has no threshold (e.g. mustBe: 0).")
    operator = given[0] if given else None
    threshold = q.get(operator) if operator else None
    if operator in ("mustBeBetween", "mustNotBeBetween"):
        if not (isinstance(threshold, list) and len(threshold) == 2 and all(_number(v) for v in threshold)
                and threshold[0] <= threshold[1]):
            raise InvalidRequest(f"{label}: {operator} takes two numbers, low then high (e.g. [0, 1]).")
    elif operator and not _number(threshold):
        raise InvalidRequest(f"{label}: {operator} must be a number.")
    dimension = _text(q, "dimension") or None
    if dimension and dimension.lower() not in DIMENSIONS:
        raise InvalidRequest(f"{label} has dimension {dimension}: use {', '.join(DIMENSIONS)}.")
    arguments = q.get("arguments")
    if arguments is not None and not isinstance(arguments, dict):
        raise InvalidRequest(f"{label}: arguments must be a set of fields.")
    return Rule(
        column=column, position=position, type=kind, name=_text(q, "name")[:256],
        description=_description(q.get("description")), metric=metric, arguments=_plain(arguments), query=query,
        operator=operator, threshold=threshold, unit=_text(q, "unit")[:32] or None,
        dimension=dimension.lower() if dimension else None, severity=_text(q, "severity")[:32] or None,
        business_impact=_text(q, "businessImpact")[:64] or None, schedule=_text(q, "schedule")[:128] or None,
        scheduler=_text(q, "scheduler")[:64] or None, definition=_plain(q))


def _plain(value):
    """As JSON can hold it (YAML dates become text)."""
    if isinstance(value, dict):
        return {str(k): _plain(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_plain(v) for v in value]
    return value if value is None or isinstance(value, (str, int, float, bool)) else str(value)


def rules(obj: dict, table: str, what: str) -> tuple[Rule, ...]:
    """A table's quality rules: its own (`quality` on the schema object), then its columns' (`quality`
    on each property), in the contract's order."""
    out: list[Rule] = []
    scopes = [(None, obj.get("quality"))] + [
        (_text(p, "name"), p.get("quality")) for p in obj.get("properties") or [] if isinstance(p, dict)]
    for column, listed in scopes:
        if listed is None:
            continue
        where = f"column {column} of table {table} in {what}" if column else f"table {table} in {what}"
        if not isinstance(listed, list):
            raise InvalidRequest(f"The quality of {where} must be a list of rules.")
        out += [_rule(q, where, column, len(out) + i) for i, q in enumerate(listed)]
    return tuple(out)


def _contract(up: Upload) -> tuple[dict, tuple[Table, ...]]:
    """One port contract (ODCS v3) and its tables. Messages name the file."""
    what = up.file_name
    doc = _load(what, up.text)
    if _text(doc, "kind") != "DataContract":
        raise InvalidRequest(f"{what} isn't an Open Data Contract Standard file (kind: DataContract).")
    if not re.match(r"^v?3\.", _need(what, doc, "apiVersion")):
        raise InvalidRequest(f"{what} must use Open Data Contract Standard version 3 (apiVersion: v3.x).")
    _need(what, doc, "id")
    schema = doc.get("schema")
    if not isinstance(schema, list) or not schema:
        raise InvalidRequest(f"{what} lists no tables (schema).")
    tables: list[Table] = []
    seen: set[str] = set()
    for obj in schema:
        if not isinstance(obj, dict) or not _text(obj, "name"):
            raise InvalidRequest(f"A table in {what} has no name.")
        name = _text(obj, "name")
        physical = _text(obj, "physicalName") or name
        if physical.lower() in seen:
            raise InvalidRequest(f"{what} names table {physical} twice.")
        seen.add(physical.lower())
        tables.append(Table(name, physical, _columns(name, obj.get("properties"), what), rules(obj, name, what),
                            _description(obj.get("description"))))
    return doc, tuple(tables)


def parse(product: Upload, inputs: list[Upload], outputs: list[Upload]) -> Parsed:
    """The product contract and the contracts for its input and output ports: each port gets the
    uploaded contract (of its side) whose id it names; every uploaded contract must belong to a port."""
    p = _product(product.text)
    ports = _ports(p)
    out: list[PortContract] = []
    for kind, uploads in (("INPUT", inputs), ("OUTPUT", outputs)):
        word = kind.lower()
        by_id: dict[str, tuple[Upload, dict, tuple[Table, ...]]] = {}
        for up in uploads:
            doc, tables = _contract(up)
            cid = _text(doc, "id")
            if cid in by_id:
                raise InvalidRequest(f"{by_id[cid][0].file_name} and {up.file_name} are the same contract (id {cid}).")
            by_id[cid] = (up, doc, tables)
        named = {cid for k, _, cid in ports if k == kind}
        for cid, (up, _, _) in by_id.items():
            if cid not in named:
                raise InvalidRequest(f"{up.file_name} (id {cid}) isn't the contract of any {word} port in the product contract.")
        for k, name, cid in ports:
            if k != kind:
                continue
            if cid not in by_id:
                raise InvalidRequest(f"Upload the contract for {word} port {name} (id {cid}).")
            up, doc, tables = by_id[cid]
            out.append(PortContract(kind, name, cid, up, _text(doc, "name"), _text(doc, "version"), tables,
                                    contract_status=_text(doc, "status"), contract_domain=_text(doc, "domain"),
                                    contract_tenant=_text(doc, "tenant"), api_version=_text(doc, "apiVersion")))
    seen: dict[str, str] = {}
    for port in out:
        if port.kind != "OUTPUT":
            continue
        for t in port.tables:
            if t.physical_name.lower() in seen and seen[t.physical_name.lower()] != port.contract_id:
                raise InvalidRequest(f"Two output contracts name table {t.physical_name}.")
            seen[t.physical_name.lower()] = port.contract_id
    spec = specification(product.text)
    return Parsed(
        product_id=_text(p, "id"), product_name=_text(p, "name"), product_version=_text(p, "version"),
        product_status=_text(p, "status"), product_domain=_text(p, "domain"), product_tenant=_text(p, "tenant"),
        description=next((t for _, t in spec.description), ""),
        owners=tuple(m.name or m.lan_id for m in spec.members if m.role.lower() == "owner"),
        ports=tuple(out),
    )


# --------------------------------------------------------------------------- what the page shows


@dataclass(frozen=True)
class Member:
    lan_id: str
    name: str
    role: str


@dataclass(frozen=True)
class Definition:
    type: str
    url: str
    description: str


@dataclass(frozen=True)
class Property:
    property: str
    value: str
    description: str


@dataclass(frozen=True)
class Specification:
    """From the product contract (ODPS v1), for the data product page's Product specification:

        name, version, status, domain, tenant   the top-level fields
        tags                                    tags (a list, or one text)
        description                             (label, text) pairs: Purpose, Usage, Limitations, or
                                                just Description when it's a text
        authoritative_definitions               authoritativeDefinitions: type, url, description
        input_ports, output_ports               the names in inputPorts / outputPorts
        team_name, members                      team.name; team.members: lanId, name, role (team may
                                                also be a list of members)
        custom_properties                       customProperties: property, value (as text), description
    """

    name: str = ""
    version: str = ""
    status: str = ""
    domain: str = ""
    tenant: str = ""
    tags: tuple[str, ...] = ()
    description: tuple[tuple[str, str], ...] = ()
    authoritative_definitions: tuple[Definition, ...] = ()
    input_ports: tuple[str, ...] = ()
    output_ports: tuple[str, ...] = ()
    team_name: str = ""
    members: tuple[Member, ...] = ()
    custom_properties: tuple[Property, ...] = ()


def _key(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", name.lower())  # useCases, use_cases, Use cases -> usecases


def _first(d: dict, *keys: str) -> str:
    found = {_key(k): v for k, v in d.items() if isinstance(k, str)}
    for k in keys:
        v = found.get(_key(k))
        if v is not None and not isinstance(v, (dict, list)) and str(v).strip():
            return str(v).strip()
    return ""


def _texts(value) -> tuple[str, ...]:
    if value is None:
        return ()
    if isinstance(value, list):
        out = []
        for v in value:
            text = _first(v, "name", "useCase", "title", "description") if isinstance(v, dict) else str(v).strip()
            if text:
                out.append(text)
        return tuple(out)
    return (str(value).strip(),) if str(value).strip() else ()


def _description(value) -> str:
    """One text: a text as it is, or ODPS's {purpose, ...}: its purpose (or else what it has)."""
    if isinstance(value, dict):
        return _first(value, "purpose") or " ".join(_texts([v for v in value.values() if not isinstance(v, dict)]))
    return "" if value is None or isinstance(value, list) else str(value).strip()


def _as_text(value) -> str:
    """Any YAML value as one line: lists joined with commas, mappings as key: value."""
    if value is None:
        return ""
    if isinstance(value, list):
        return ", ".join(t for t in (_as_text(v) for v in value) if t)
    if isinstance(value, dict):
        return "; ".join(f"{k}: {_as_text(v)}" for k, v in value.items() if _as_text(v))
    return str(value).strip()


def _list(value) -> list:
    return value if isinstance(value, list) else []


def _doc(text: str) -> dict:
    try:
        doc = yaml.safe_load(text)
    except yaml.YAMLError:
        return {}
    return doc if isinstance(doc, dict) else {}


DESCRIPTION_PARTS = (("purpose", "Purpose"), ("usage", "Usage"), ("limitations", "Limitations"))


def specification(text: str) -> Specification:
    """What the page shows from a product contract. A field that's missing or not as expected is left
    empty: the contract was accepted when the data product was created."""
    doc = _doc(text)
    team = doc.get("team")
    listed = team.get("members") if isinstance(team, dict) else team
    members = tuple(
        Member(_first(m, "lanId"), _first(m, "name", "lanId"), _first(m, "role"))
        for m in _list(listed) if isinstance(m, dict)
    )
    raw = doc.get("description")
    if isinstance(raw, dict):
        found = {_key(k): v for k, v in raw.items() if isinstance(k, str)}
        description = tuple((label, _as_text(found[key])) for key, label in DESCRIPTION_PARTS if _as_text(found.get(key)))
    else:
        description = (("Description", _as_text(raw)),) if _as_text(raw) else ()
    tags = doc.get("tags")
    return Specification(
        name=_first(doc, "name"), version=_first(doc, "version"), status=_first(doc, "status"),
        domain=_first(doc, "domain"), tenant=_first(doc, "tenant"),
        tags=tuple(t for t in (_as_text(x) for x in (tags if isinstance(tags, list) else [tags])) if t),
        description=description,
        authoritative_definitions=tuple(
            Definition(_first(d, "type"), _first(d, "url"), _first(d, "description"))
            for d in _list(doc.get("authoritativeDefinitions")) if isinstance(d, dict)),
        input_ports=tuple(_first(p, "name", "id") for p in _list(doc.get("inputPorts")) if isinstance(p, dict)
                          and _first(p, "name", "id")),
        output_ports=tuple(_first(p, "name", "id") for p in _list(doc.get("outputPorts")) if isinstance(p, dict)
                           and _first(p, "name", "id")),
        team_name=_first(team, "name") if isinstance(team, dict) else "",
        members=members,
        custom_properties=tuple(
            Property(_first(p, "property"), _as_text(p.get("value")), _first(p, "description"))
            for p in _list(doc.get("customProperties")) if isinstance(p, dict) and _first(p, "property")),
    )


