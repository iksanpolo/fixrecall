import type { Snapshot, Ticket, Trace } from './model';

const trace = (number: number, decision: string, use: string): Trace => ({
  id: `TR-${number}`, completeness: 'complete', steps: [
    {label: 'Context captured', detail: 'Tenant and configuration were recorded at reply time.'},
    {label: 'Scoped memory retrieved', detail: 'The candidate came from the same tenant’s approved support memory.'},
    {label: 'Decision recorded', detail: decision},
    {label: 'Reply usage recorded', detail: use},
  ],
});
const prior: Ticket = {
  id: 'FR-1042', title: 'Large export stalls at completion', phase: 'before', version: 'v2', environment: 'cloud', revision: 'rev-01', usage: 'used',
  outcome: 'accepted', reason: 'The approved revision matched the reply context and cleared the margin gate at the time.', reviewNeeded: true,
  risk: {margin: .164, threshold: .101}, trace: trace(1042, 'rev-01 was eligible before the correction.', 'The reply used the monthly export workaround.'),
};
export const empty: Snapshot = {tenant: {id:'tenant_demo_b',name:'Fable Works'}, tickets:[],correction:null};
export const demo: Snapshot = {
  tenant: {id: 'tenant_demo_a', name: 'Aster Support'},
  correction: {
    id: 'COR-017', fromRevision: 'rev-01', toRevision: 'rev-02', version: 'v2', environment: 'cloud',
    previous: 'Split the export into monthly batches.', replacement: 'Queue a background export and download it when the job completes.',
    reason: 'Background export replaces monthly batching for v2 Cloud only. Keep the existing fix outside that scope.',
    reviewer: 'Support engineering', evidence: 'Demo runbook EX-17 · background export verified in the v2 Cloud fixture.', state: 'approved',
  },
  tickets: [prior,
    {...prior, id:'FR-1047', title:'Export history missing context', usage:null, outcome:'held', reason:'Reply-use evidence is unavailable. Verify before calling this ticket affected.', risk:null, trace:null},
    {...prior, id:'FR-1038', title:'Scheduled export times out', environment:'on-prem', reviewNeeded:false, reason:'The original revision matched this on-prem reply and remains in scope there.', trace:trace(1038, 'rev-01 remained eligible on-prem.', 'The on-prem reply used monthly batching.')},
    {...prior, id:'FR-1049', title:'Alternative export path chosen', usage:'viewed', outcome:'rejected', reviewNeeded:false, reason:'Below the illustrative margin gate; the candidate was viewed but left out of the reply.', risk:{margin:.071, threshold:.101}, trace:trace(1049, 'Candidate fell below the margin gate.', 'The candidate was not used.')},
    {...prior, id:'FR-1056', title:'Cloud export after correction', phase:'after', revision:'rev-02', reviewNeeded:false, reason:'The approved replacement matched v2 Cloud and cleared the illustrative margin gate.', risk:{margin:.196, threshold:.101}, trace:trace(1056, 'The approved rev-02 superseded rev-01 in v2 Cloud.', 'The reply used the background export guidance.')},
  ],
};
