import { describe, expect, it, vi } from 'vitest';
import { createHttpClient, mockClient } from './api';

const payload = {
  tenant_id: 'tenant-x', tenant_name: 'Tenant X', correction: null,
  tickets: [{ ticket_id: 'FR-1', title: 'Export stalls', phase: 'before', version_at_reply: 'v2', environment_at_reply: 'cloud', memory_revision: 'rev-1', usage: null, outcome: 'held', reason: 'No trace captured', review_needed: true, risk: null, trace: null }],
};

describe('read-only snapshot boundary', () => {
  it('maps snake case without making missing evidence negative evidence', async () => {
    const request = vi.fn(async () => new Response(JSON.stringify(payload)));
    const signal = new AbortController().signal;
    const snapshot = await createHttpClient('/configured-snapshot', request).load(signal);
    expect(request).toHaveBeenCalledWith('/configured-snapshot', expect.objectContaining({signal}));
    expect(snapshot.tenant.id).toBe('tenant-x');
    expect(snapshot.tickets[0]).toMatchObject({ id:'FR-1', version:'v2', environment:'cloud', revision:'rev-1', usage:null, reviewNeeded:true, trace:null });
  });
  it('maps correction scope, decision margin, and partial timeline details from the wire', async () => {
    const wire = {...payload, correction:{correction_id:'COR-1', from_revision:'old', to_revision:'new',
      previous:'Batch exports', replacement:'Queue exports', version:'v2', environment:'cloud',
      reason:'Scope changed', evidence:'Runbook', reviewer:'Engineering', state:'approved'},
      tickets:[{...payload.tickets[0], risk:{margin:0,threshold:.101}, trace:{trace_id:'TR-1', completeness:'partial', steps:[{label:'Context',detail:'Cloud v2'}]}}]};
    const mapped = await createHttpClient('/configured', async () => Response.json(wire)).load();
    expect(mapped.correction).toMatchObject({id:'COR-1',fromRevision:'old',toRevision:'new',version:'v2',environment:'cloud',state:'approved'});
    expect(mapped.tickets[0]).toMatchObject({risk:{margin:0,threshold:.101},trace:{id:'TR-1',completeness:'partial',steps:[{label:'Context',detail:'Cloud v2'}]}});
  });
  it('rejects invalid enum values rather than silently treating them as known', async () => {
    const invalid = {...payload, tickets:[{...payload.tickets[0], usage:'sent'}]};
    await expect(createHttpClient('/configured', async () => Response.json(invalid)).load()).rejects.toThrow(/usage/);
  });
  it('rejects a failed HTTP response without echoing its body', async () => {
    await expect(createHttpClient('/configured', async () => new Response('private', {status:503})).load()).rejects.toThrow('Snapshot request failed (503)');
  });
  it('serves an independent empty tenant fixture', async () => {
    const first = await mockClient('demo').load();
    const second = await mockClient('empty').load();
    expect(second.tenant.id).not.toBe(first.tenant.id);
    expect(second.tickets).toEqual([]);
  });
});
