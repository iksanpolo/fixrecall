import { demo, empty } from './fixtures';
import type { Correction, FixRecallClient, Snapshot, Ticket, Trace } from './model';

function invalid(field: string): never { throw new Error(`Invalid snapshot field: ${field}`); }
function obj(value: unknown, field: string): Record<string, unknown> {
  return value !== null && typeof value === 'object' && !Array.isArray(value) ? value as Record<string, unknown> : invalid(field);
}
function text(value: unknown, field: string): string {
  return typeof value === 'string' && value.trim() ? value : invalid(field);
}
function choice<T extends string>(value: unknown, field: string, ...values: T[]): T {
  return values.find(item => item === value) ?? invalid(field);
}
function unit(value: unknown, field: string): number {
  return typeof value === 'number' && Number.isFinite(value) && value >= 0 && value <= 1 ? value : invalid(field);
}
function array(value: unknown, field: string): unknown[] { return Array.isArray(value) ? value : invalid(field); }
function nullable<T>(value: unknown, map: (input: unknown) => T): T | null { return value === null ? null : map(value); }
function mapTrace(value: unknown): Trace {
  const t = obj(value, 'trace');
  return { id: text(t.trace_id, 'trace_id'), completeness: choice(t.completeness, 'completeness', 'complete', 'partial'),
    steps: array(t.steps, 'steps').map(value => {
      const s = obj(value, 'step');
      return {label: text(s.label, 'label'), detail: text(s.detail, 'detail')};
    }),
  };
}
function mapTicket(value: unknown): Ticket {
  const t = obj(value, 'ticket');
  return {
    id: text(t.ticket_id, 'ticket_id'), title: text(t.title, 'title'), phase: choice(t.phase, 'phase', 'before', 'after'),
    version: nullable(t.version_at_reply, v => text(v, 'version_at_reply')),
    environment: nullable(t.environment_at_reply, v => text(v, 'environment_at_reply')),
    revision: nullable(t.memory_revision, v => text(v, 'memory_revision')),
    usage: nullable(t.usage, v => choice(v, 'usage', 'used', 'viewed')),
    outcome: choice(t.outcome, 'outcome', 'accepted', 'rejected', 'held'), reason: text(t.reason, 'reason'),
    reviewNeeded: typeof t.review_needed === 'boolean' ? t.review_needed : invalid('review_needed'),
    risk: nullable(t.risk, value => {
      const r = obj(value, 'risk');
      return { margin: nullable(r.margin, v => unit(v, 'margin')), threshold: unit(r.threshold, 'threshold') };
    }), trace: nullable(t.trace, mapTrace),
  };
}
function mapCorrection(value: unknown): Correction {
  const c = obj(value, 'correction');
  return {
    id: text(c.correction_id, 'correction_id'), fromRevision: text(c.from_revision, 'from_revision'), toRevision: text(c.to_revision, 'to_revision'),
    previous: text(c.previous, 'previous'), replacement: text(c.replacement, 'replacement'), version: text(c.version, 'version'),
    environment: text(c.environment, 'environment'), reason: text(c.reason, 'reason'), evidence: text(c.evidence, 'evidence'),
    reviewer: text(c.reviewer, 'reviewer'), state: choice(c.state, 'state', 'approved', 'pending', 'rejected'),
  };
}
export function mapSnapshot(value: unknown): Snapshot {
  const s = obj(value, 'snapshot');
  const tickets = array(s.tickets, 'tickets').map(mapTicket);
  if (new Set(tickets.map(t => t.id)).size !== tickets.length) invalid('duplicate ticket_id');
  return {tenant: {id: text(s.tenant_id, 'tenant_id'), name: text(s.tenant_name, 'tenant_name')}, tickets, correction: nullable(s.correction, mapCorrection)};
}
export function createHttpClient(url: string, request: typeof fetch = fetch): FixRecallClient {
  return { async load(signal) {
    if (!url) throw new Error('Snapshot URL is not configured');
    const response = await request(url, {method:'GET', headers:{Accept:'application/json'}, credentials:'same-origin', cache:'no-store', signal});
    if (!response.ok) throw new Error(`Snapshot request failed (${response.status})`);
    return mapSnapshot(await response.json());
  } };
}
export type Scenario = 'demo' | 'empty' | 'error';
export function mockClient(scenario: Scenario): FixRecallClient {
  return { async load(signal) {
    signal?.throwIfAborted();
    await new Promise<void>((resolve, reject) => {
      const cancel = () => { clearTimeout(timer); reject(signal?.reason); };
      const timer = setTimeout(() => { signal?.removeEventListener('abort', cancel); resolve(); }, 180);
      signal?.addEventListener('abort', cancel, {once:true});
    });
    if (scenario === 'error') throw new Error('Fixture unavailable');
    return structuredClone(scenario === 'empty' ? empty : demo);
  } };
}
