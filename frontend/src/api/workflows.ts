/** Approval workflows: JSON flows of steps (see backend app/workflows). */

import { listQuery, type ListParams, type Page } from "./paging";
import { api } from "./http";

export interface StepBrief {
  id: string;
  name: string;
  type: string;
  role: string | null;
  group: string | null;
}

export interface WorkflowSummary {
  id: string;
  code: string;
  name: string;
  kind: string;
  kind_label: string;
  is_default: boolean; // used wherever nothing else was chosen
  latest_version: number;
  last_published_at: string;
  used_by: number;
  steps: StepBrief[];
}

export interface WorkflowVersion {
  version: number;
  published_at: string;
  published_by: string | null;
  definition: Record<string, unknown>;
}

export interface Workflow extends WorkflowSummary {
  used_by_names: string[];
  versions: WorkflowVersion[]; // newest first
}

export interface StepType {
  code: string;
  kind: string;
  kind_label: string;
  outcomes: string[];
  description: string;
}

export interface FlowCheck {
  ok: boolean;
  kind: string;
  steps: StepBrief[];
}

export interface NodeWorkflow {
  current: WorkflowSummary;
  chosen: boolean; // false: the default, because nothing was chosen
  choices: WorkflowSummary[];
}

const json = (body: unknown) => JSON.stringify(body);

export const listWorkflows = (t: string, p: ListParams) => api<Page<WorkflowSummary>>(t, `/workflows?${listQuery(p)}`);
export const getWorkflow = (t: string, id: string) => api<Workflow>(t, `/workflows/${id}`);
export const listStepTypes = (t: string) => api<StepType[]>(t, "/workflows/step-types");
export const checkFlow = (t: string, definition: unknown) =>
  api<FlowCheck>(t, "/workflows/validate", { method: "POST", body: json({ definition }) });
export const createWorkflow = (t: string, definition: unknown) =>
  api<Workflow>(t, "/workflows", { method: "POST", body: json({ definition }) });
export const publishWorkflow = (t: string, id: string, definition: unknown) =>
  api<Workflow>(t, `/workflows/${id}/versions`, { method: "POST", body: json({ definition }) });

export const getSpaceWorkflow = (t: string, spaceId: string) => api<NodeWorkflow>(t, `/spaces/${spaceId}/workflow`);
export const setSpaceWorkflow = (t: string, spaceId: string, workflowId: string) =>
  api<NodeWorkflow>(t, `/spaces/${spaceId}/workflow`, { method: "PUT", body: json({ workflow_id: workflowId }) });

/** "Checker (in COMPLIANCE)". */
export const stepWho = (s: StepBrief) =>
  s.role ? `${s.role.charAt(0)}${s.role.slice(1).toLowerCase()}${s.group ? ` in ${s.group}` : ""}` : "—";

/** A starting point for a new flow. */
export const NEW_FLOW = {
  code: "SPACES.MY_APPROVAL",
  name: "My approval",
  start: "submit",
  steps: [
    {
      id: "submit",
      type: "SPACE_DOCUMENT_SUBMIT",
      name: "Submitted by a maker",
      role: { role: "MAKER" },
      on: { PASSED: "review", FAILED: "END:UNAUTHORIZED" },
    },
    {
      id: "review",
      type: "SPACE_DOCUMENT_REVIEW",
      name: "Checker review",
      role: { role: "CHECKER" },
      on: { APPROVED: "END:APPROVED", REJECTED: "END:REJECTED", CHANGES_REQUESTED: "submit" },
    },
  ],
};
