export interface Trace {
  id: string;
  completeness: 'complete' | 'partial';
  steps: { label: string; detail: string }[];
}
export interface Ticket {
  id: string;
  title: string;
  phase: 'before' | 'after';
  version: string | null;
  environment: string | null;
  revision: string | null;
  usage: 'viewed' | 'used' | null;
  outcome: 'accepted' | 'rejected' | 'held';
  reason: string;
  reviewNeeded: boolean;
  risk: { margin: number | null; threshold: number } | null;
  trace: Trace | null;
}
export interface Correction {
  id: string;
  fromRevision: string;
  toRevision: string;
  previous: string;
  replacement: string;
  version: string;
  environment: string;
  reason: string;
  evidence: string;
  reviewer: string;
  state: 'approved' | 'pending' | 'rejected';
}
export interface Snapshot {
  tenant: { id: string; name: string };
  tickets: Ticket[];
  correction: Correction | null;
}
export interface FixRecallClient {
  load(signal?: AbortSignal): Promise<Snapshot>;
}
