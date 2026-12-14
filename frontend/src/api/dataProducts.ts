/** Data products: warehouse tables curated into a product, described by a product contract (ODPS) that
 *  names its input and output ports, and a data contract (ODCS) for each port. A separate check job (outside the portal) checks the tables; the portal shows
 *  each product's latest run (see backend app/data_products). */

import type { ApprovalFile } from "./knowledgeBases";
import { listQuery, type ListParams, type Page } from "./paging";
import { api, apiBlob } from "./http";

export interface BusinessDomain {
  id: string;
  node_id: number;
  name: string;
  description: string;
  products: number; // data products in it that you can see
  created_by: string | null;
  created_at: string;
  updated_by: string | null;
  updated_at: string; // when its name or description last changed
  permissions: string[]; // yours on the domain: data_products.view, data_products.manage (owners)
}

export interface BusinessDomainList extends Page<BusinessDomain> {
  stats: { business_domains: number; products: number; updated_24h: number }; // across all
  can_create: boolean; // an administrator: may create business domains (and data products)
}

export interface Column {
  name: string;
  type: string | null; // the physical type the contract gives, if any
  required: boolean;
}

export interface ContractTable {
  name: string;
  physical_name: string; // in the warehouse, e.g. sales.orders
  columns: Column[];
}

export type PortKind = "INPUT" | "OUTPUT";

/** A port of the product and the contract uploaded for it. */
export interface PortReview {
  kind: PortKind;
  port_name: string;
  contract_id: string; // the id the port names (the contract's own id)
  file_name: string;
  contract_name: string;
  contract_version: string;
  tables: ContractTable[];
}

/** What the contracts say, as the portal reads them: for reviewing before creating. */
export interface Contracts {
  product_id: string;
  product_name: string;
  product_version: string;
  product_status: string;
  product_domain: string; // as the product contract gives it (not a portal domain)
  product_tenant: string;
  description: string;
  owners: string[];
  ports: PortReview[];
}

export interface Dp {
  id: string; // UUIDv7
  node_id: number;
  name: string;
  product_domain: string; // the product contract's domain, as it gives it
  product_status: string; // the product contract's status, e.g. active or draft
  description: string;
  contract_product_id: string;
  contract_version: string;
  tables: number;
  created_by: string | null;
  created_at: string;
  updated_by: string | null;
  updated_at: string;
  permissions: string[];
}

export interface TeamMember {
  lan_id: string;
  name: string;
  role: string;
}

/** Read from the product contract (ODPS v1) when shown. Missing fields are empty. */
export interface Specification {
  name: string;
  version: string;
  status: string;
  domain: string;
  tenant: string;
  tags: string[];
  description: { label: string; text: string }[]; // Purpose, Usage, Limitations; or one Description
  authoritative_definitions: { type: string; url: string; description: string }[];
  input_ports: string[]; // names
  output_ports: string[];
  team_name: string;
  members: TeamMember[];
  custom_properties: { property: string; value: string; description: string }[];
}

/** A table (schema object) in a port's contract, read when shown, with its columns' descriptions. */
export interface SchemaObject {
  name: string;
  physical_name: string;
  description: string;
  columns: { name: string; description: string }[];
}

/** A port's contract (read when shown) and its tables. */
export interface PortContract {
  id: string; // the contract file
  kind: PortKind;
  port_name: string;
  contract_id: string;
  name: string;
  version: string;
  tables: SchemaObject[];
}

export interface ContractFile {
  id: string;
  kind: "PRODUCT" | PortKind;
  port_name: string; // empty for the product contract
  contract_ref: string; // the contract's own id
  file_name: string;
  size: number;
  sha256: string;
  uploaded_by: string | null;
  uploaded_at: string;
}

export interface DpDetail extends Dp {
  specification: Specification;
  data_contract: PortContract[];
  contracts: ContractFile[]; // product first, then input and output ports
}

export interface DpList extends Page<Dp> {
  stats: { total: number; product_domains: number }; // across all: data products, different product domains
  can_create: boolean;
  business_domains: BusinessDomain[];
  product_domains: string[]; // the product contracts' domains, for the Domain filter
}

/** The name and description come from the product contract. */
export interface DpIn {
  id: string; // from newDpId(): the data product gets this id (required)
  business_domain_id?: string; // optional: a business domain to connect it to; without it, the one named like the product contract's domain, if any
}

/** What a contract file can be (the server checks it too). */
export const CONTRACT_ACCEPT = ".yaml,.yml";
export const isContractFile = (name: string) => /\.ya?ml$/i.test(name);

/** The product contract and the contracts of its input and output ports (matched to ports by id). */
export interface ContractUploads {
  product: File;
  inputs: File[];
  outputs: File[];
}

const contractForm = ({ product, inputs, outputs }: ContractUploads) => {
  const form = new FormData();
  form.append("product_contract", product, product.name);
  inputs.forEach((f) => form.append("input_contracts", f, f.name));
  outputs.forEach((f) => form.append("output_contracts", f, f.name));
  return form;
};

export const listBusinessDomains = (t: string, p: ListParams) => api<BusinessDomainList>(t, `/business-domains?${listQuery(p)}`);
export const getBusinessDomain = (t: string, id: string) => api<BusinessDomain>(t, `/business-domains/${id}`);
export const createBusinessDomain = (t: string, body: { name: string; description: string }) =>
  api<BusinessDomain>(t, "/business-domains", { method: "POST", body: JSON.stringify(body) });
export const updateBusinessDomain = (t: string, id: string, body: { name?: string; description?: string }) =>
  api<BusinessDomain>(t, `/business-domains/${id}`, { method: "PATCH", body: JSON.stringify(body) });
export const deleteBusinessDomain = (t: string, id: string) => api<void>(t, `/business-domains/${id}`, { method: "DELETE" });

/** A data product connected to a domain (by one of the domain's owners). */
export interface ConnectedDp {
  dp_id: string;
  name: string;
  product_domain: string;
  product_status: string;
  connected_by: string | null;
  connected_at: string;
  can_open: boolean; // you can view the data product yourself
}

/** A data product you can open that isn't connected to the domain yet. */
export interface DpCandidate {
  dp_id: string;
  name: string;
  product_domain: string;
  product_status: string;
  updated_at: string;
}

export const listConnectedDps = (t: string, domainId: string, p: ListParams) =>
  api<Page<ConnectedDp>>(t, `/business-domains/${domainId}/products?${listQuery(p)}`);
export const dpCandidates = (t: string, domainId: string, p: ListParams) =>
  api<Page<DpCandidate>>(t, `/business-domains/${domainId}/products/candidates?${listQuery(p)}`);
/** Connect data products to the domain: all of them, or none. */
export const connectDps = (t: string, domainId: string, dpIds: string[]) =>
  api<void>(t, `/business-domains/${domainId}/products`, { method: "POST", body: JSON.stringify({ dp_ids: dpIds }) });
export const disconnectDp = (t: string, domainId: string, dpId: string) =>
  api<void>(t, `/business-domains/${domainId}/products/${dpId}`, { method: "DELETE" });

export const listDps = (t: string, p: ListParams, f: { product_domain?: string } = {}) =>
  api<DpList>(t, `/data-products?${listQuery(p, f)}`);
export const newDpId = (t: string) => api<{ id: string }>(t, "/data-products/new-id");
export const checkContracts = (t: string, files: ContractUploads) =>
  api<Contracts>(t, "/data-products/contracts/check", { method: "POST", body: contractForm(files) });

/** Create a data product with its contracts and its approval evidence (at least one file). */
export function createDp(t: string, body: DpIn, files: ContractUploads, approvals: File[]) {
  const form = contractForm(files);
  form.append("data", JSON.stringify(body));
  approvals.forEach((f) => form.append("approvals", f, f.name));
  return api<DpDetail>(t, "/data-products", { method: "POST", body: form });
}

export const getDp = (t: string, id: string) => api<DpDetail>(t, `/data-products/${id}`);
export const updateDp = (t: string, id: string, body: { name?: string; description?: string }) =>
  api<DpDetail>(t, `/data-products/${id}`, { method: "PATCH", body: JSON.stringify(body) });
export const deleteDp = (t: string, id: string) => api<void>(t, `/data-products/${id}`, { method: "DELETE" });
/** A contract as uploaded (YAML). */
export const contractFile = (t: string, id: string, fileId: string) =>
  apiBlob(t, `/data-products/${id}/contracts/${fileId}`);
/** The approval evidence (no content), and one file's content. */
export const listDpApprovals = (t: string, id: string) => api<ApprovalFile[]>(t, `/data-products/${id}/approvals`);
export const dpApprovalFile = (t: string, id: string, fileId: string) =>
  apiBlob(t, `/data-products/${id}/approvals/${fileId}/file`);

/** Who a domain or a data product is shared with: api/sharing at these paths. The two are shared
 *  separately, like a space and a knowledge base. */
export const businessDomainMembersPath = (id: string) => `/business-domains/${id}/members`;
export const dpMembersPath = (id: string) => `/data-products/${id}/members`;
export const MANAGE = "data_products.manage";

/** A table in one of a data product's input or output port contracts. */
export interface PortTable {
  file_id: string; // the port's contract file
  schema_name: string;
  name: string;
  physical_name: string;
  description: string;
  columns: number;
}

/** A page of the tables in its input or output port contracts (by schema, then table, unless sorted). */
export const listPortTables = (t: string, id: string, kind: PortKind, p: ListParams) =>
  api<Page<PortTable>>(t, `/data-products/${id}/tables?${listQuery(p, { kind })}`);

/** A page of one table's columns in a port contract (in the contract's order unless sorted). */
export const listContractColumns = (t: string, id: string, fileId: string, table: string, p: ListParams) =>
  api<Page<{ name: string; description: string }>>(
    t, `/data-products/${id}/contracts/${fileId}/columns?${listQuery(p, { table })}`);

// --------------------------------------------------------------------------- Product Monitoring

export type QualityRunStatus = "RUNNING" | "PASSED" | "FAILED";

/** One quality check run of a data contract (written by the check job, outside the portal). */
export interface QualityRun {
  id: string;
  started_at: string;
  finished_at: string | null;
  status: QualityRunStatus;
  total: number; // checks in the run
  passed: number;
  failed: number;
  pass_rate: number | null; // passed checks as a percentage of all (null: no checks)
  error: string | null; // which checks failed, or why the run checked none
}

/** A data contract (ODCS) and its last quality check run. A contract stands on its own: data products'
 *  ports use it. */
export interface QualityContract {
  id: string;
  odcs_id: string; // the contract's own id
  name: string;
  version: string;
  products: number; // data products you see with a port that uses it
  last_run: QualityRun | null;
}

/** A data product with a port that uses the data contract (one per port). */
export interface ContractProduct {
  id: string;
  name: string;
  kind: PortKind;
  port_name: string;
}

/** One check (quality rule) in a run's report. */
export interface QualityResult {
  rule_id: string;
  name: string;
  table: string; // the table's physical name
  column: string | null; // null: a check on the table
  status: "PASSED" | "FAILED";
  error: string | null;
}

export type QualityRunReport = Page<QualityResult> & { run: QualityRun };

/** ?status=: the last run's status, or NONE (never checked). */
export const listQualityContracts = (t: string, p: ListParams, status = "") =>
  api<Page<QualityContract>>(t, `/data-products/data-contracts?${listQuery(p, { status })}`);
const contractUrl = (id: string) => `/data-products/data-contracts/${id}`;
export const getQualityContract = (t: string, id: string) => api<QualityContract>(t, contractUrl(id));
export const listContractProducts = (t: string, id: string, p: ListParams) =>
  api<Page<ContractProduct>>(t, `${contractUrl(id)}/products?${listQuery(p)}`);
export const listQualityRuns = (t: string, id: string, p: ListParams, f: { status?: string; days?: string } = {}) =>
  api<Page<QualityRun>>(t, `${contractUrl(id)}/runs?${listQuery(p, f)}`);
/** The latest 100, for picking a report. */
export const latestQualityRuns = (t: string, id: string) =>
  listQualityRuns(t, id, { page: 1, page_size: 100, q: "", sort: "started", dir: "desc" }).then((r) => r.items);
export const getQualityRun = (t: string, id: string, runId: string, p: ListParams, status = "") =>
  api<QualityRunReport>(t, `${contractUrl(id)}/runs/${runId}?${listQuery(p, { status })}`);
/** The whole report (matching the search, status and order), as CSV. */
export const qualityRunCsv = (t: string, id: string, runId: string, p: ListParams, status = "") =>
  apiBlob(t, `${contractUrl(id)}/runs/${runId}/results.csv?${listQuery(p, { status })}`);
