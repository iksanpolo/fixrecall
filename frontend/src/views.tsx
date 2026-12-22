import type { ReactNode } from 'react';
import type { Correction, Snapshot, Ticket } from './model';
import { classify, groups } from './impact';

export const usage = (t: Ticket) => t.usage === 'used' ? 'Used in reply' : t.usage === 'viewed' ? 'Viewed only' : 'Usage unknown';
export const context = (t: Ticket) => `${t.version ?? 'Version unknown'} · ${t.environment ?? 'Environment unknown'}`;
export const ticketTrace = (t: Ticket) => t.trace ? `${t.trace.completeness === 'complete' ? 'Complete' : 'Partial'} trace` : 'Missing trace';
const correctionStatus = {approved:'Approved',pending:'Pending review',rejected:'Rejected'} as const;
export function Badge({children, tone = 'neutral'}: {children: ReactNode; tone?: string}) {
  return <span className={`badge ${tone}`}><i aria-hidden="true"/>{children}</span>;
}
export function State({title, children, kind = 'neutral'}: {title: string; children: ReactNode; kind?: string}) {
  return <section className={`state ${kind}`} role={kind === 'error' ? 'alert' : kind === 'loading' ? 'status' : undefined}>
    <h2>{title}</h2><div>{children}</div>
  </section>;
}
export function Overview({snapshot, open, impact}: {snapshot: Snapshot; open: (id: string) => void; impact: () => void}) {
  const {tickets, correction} = snapshot;
  return <>
    {correction && <section className="signal" aria-label="Scoped correction">
      <div><div className="eyebrow">CORRECTION / {correction.id}</div><h2>Scoped guidance correction</h2><p>{correction.reason}</p><button type="button" className="action" onClick={impact}>Explore correction impact <span aria-hidden="true">↗</span></button></div>
      <div className="signal-route"><code>{correction.fromRevision}</code><span aria-hidden="true">→</span><code>{correction.toRevision}</code><small>{correction.version} · {correction.environment} only</small><small>{correctionStatus[correction.state]}</small></div>
    </section>}
    {!tickets.length ? <State title="No tickets yet">There are no ticket records in this workspace snapshot.</State> : <section className="panel ledger" aria-labelledby="ledger-title">
      <div className="panel-head"><div><div className="eyebrow">01 / EVIDENCE LEDGER</div><h2 id="ledger-title">Ticket activity</h2></div><span className="muted">{tickets.length} {tickets.length === 1 ? 'record' : 'records'} in this snapshot</span></div>
      <ul className="ticket-list">{tickets.map(t => <li key={t.id}>
        <button className="ticket" type="button" onClick={() => open(t.id)}>
          <span><code>{t.id}</code><strong>{t.title}</strong></span><span className="ticket-context">{context(t)}<small>{t.revision ?? 'Revision unknown'}</small></span>
          <span className="ticket-status"><Badge tone={t.usage === 'used' ? 'good' : t.usage === null ? 'warn' : 'neutral'}>{usage(t)}</Badge><small>{ticketTrace(t)}{t.reviewNeeded ? ' · Flagged at replay' : ''}</small></span><span className="arrow" aria-hidden="true">↗</span>
        </button>
      </li>)}</ul>
    </section>}
  </>;
}
export function Decision({snapshot, ticket: t, select}: {snapshot: Snapshot; ticket: Ticket | undefined; select: (id: string) => void}) {
  if (!t) return <State title="No ticket trace to inspect">Load a snapshot with tickets to see decision evidence.</State>;
  return <>
    <div className="toolbar"><label htmlFor="trace-ticket">Inspect ticket</label><select id="trace-ticket" value={t.id} onChange={e => select(e.target.value)}>{snapshot.tickets.map(t => <option key={t.id} value={t.id}>{t.id} · {t.title}</option>)}</select></div>
    <div className="inspect-grid">
      <section className="panel padded"><div className="eyebrow">TICKET / {t.id}</div><h2>{t.title}</h2>
        <div className="badge-row"><Badge tone={t.outcome === 'accepted' ? 'good' : 'warn'}>{{accepted:'Accepted',rejected:'Rejected',held:'Held'}[t.outcome]}</Badge><Badge tone={t.reviewNeeded ? 'warn' : 'neutral'}>{t.reviewNeeded ? 'Flagged at replay' : 'No review flagged'}</Badge></div>
        <dl className="facts"><div><dt>Tenant</dt><dd>{snapshot.tenant.name}</dd></div><div><dt>Version / environment at reply</dt><dd>{context(t)}</dd></div><div><dt>Memory revision</dt><dd><code>{t.revision ?? 'Unknown'}</code></dd></div><div><dt>Reply usage</dt><dd>{usage(t)}</dd></div><div><dt>Risk threshold (margin)</dt><dd><code>{t.risk?.threshold ?? 'Not recorded'}</code></dd></div><div><dt>Observed margin</dt><dd><code>{t.risk?.margin ?? 'Not recorded'}</code></dd></div></dl>
        <h3>Decision reason</h3><p>{t.reason}</p><small className="muted">A retrieval margin is not a probability of correctness.</small>
      </section>
      <section className="panel padded"><div className="eyebrow">TRACE / {t.trace?.id ?? 'NOT CAPTURED'}</div><h2>Evidence timeline</h2><Badge tone={t.trace?.completeness === 'complete' ? 'good' : 'warn'}>{ticketTrace(t)}</Badge>
        {!t.trace ? <State title="Trace unavailable" kind="warn">No trace was supplied. Do not infer usage or clearance from this gap.</State> : <>
          {t.trace.completeness === 'partial' && <p className="muted">Only the recorded steps are shown; evidence is incomplete.</p>}
          {t.trace.steps.length ? <ol className="timeline">{t.trace.steps.map((s,i) => <li key={i}><span aria-hidden="true">{String(i+1).padStart(2,'0')}</span><div><h3>{s.label}</h3><p>{s.detail}</p></div></li>)}</ol> : <p>No trace steps were supplied.</p>}
        </>}
      </section>
    </div>
  </>;
}
function RevisionPair({correction: c}: {correction: Correction}) {
  return <div className="revision-pair"><section className="revision"><div className="eyebrow">BEFORE / {c.fromRevision}</div><h3>{c.previous}</h3><p>Guidance before the scoped correction.</p></section><span className="pair-arrow" aria-hidden="true">→</span><section className="revision next"><div className="eyebrow">{c.state === 'approved' ? 'AFTER' : 'PROPOSED'} / {c.toRevision}</div><h3>{c.replacement}</h3><p>Scope: {c.version} · {c.environment}.</p></section></div>;
}
export function Review({correction: c, impact}: {correction: Correction | null; impact: () => void}) {
  if (!c) return <State title="No correction to review">This workspace snapshot has no correction record.</State>;
  return <section className="panel padded"><div className="eyebrow">CORRECTION / {c.id}</div><h2>Compare the guidance</h2><Badge tone={c.state === 'approved' ? 'good' : 'warn'}>{correctionStatus[c.state]}</Badge>
    <RevisionPair correction={c}/><dl className="facts"><div><dt>Reviewer</dt><dd>{c.reviewer}</dd></div><div><dt>Evidence</dt><dd>{c.evidence}</dd></div><div><dt>Review reason</dt><dd>{c.reason}</dd></div></dl><button className="action" type="button" onClick={impact}>Open impact map</button><p className="muted">Read-only review. No revision is published and no message is sent here.</p>
  </section>;
}
export function Impact({snapshot, open}: {snapshot: Snapshot; open: (id: string) => void}) {
  const c = snapshot.correction;
  if (!c) return <State title="No correction to map">The impact map needs a scoped correction and a ticket snapshot.</State>;
  const classified = snapshot.tickets.map(t => ({t, ...classify(t,c)}));
  return <>
    <section className="panel padded impact-intro"><div className="eyebrow">CORRECTION / {c.id}</div><h2>What changed</h2><RevisionPair correction={c}/><p>Matches use the configuration at reply time. Only replies that used the superseded revision in the corrected scope are confirmed. Counts describe this snapshot only.</p></section>
    {c.state !== 'approved' ? <State title="Correction is not active">No historical impact is shown for an unapproved correction.</State> : <div className="impact-grid">
      {(Object.keys(groups) as (keyof typeof groups)[]).map(group => {
        const rows = classified.filter(r => r.group === group);
        return <section className={`panel impact-group ${group}`} key={group} aria-labelledby={`group-${group}`}><div className="panel-head"><h2 id={`group-${group}`}>{groups[group]}</h2><span className="count" aria-label={`${rows.length} records`}>{rows.length}</span></div>
          {rows.length ? <ul>{rows.map(({t,reason}) => <li key={t.id}><button type="button" className="impact-ticket" onClick={() => open(t.id)}><span><code>{t.id}</code> <strong>{t.title}</strong></span><span className="arrow" aria-hidden="true">↗</span></button><p>{reason}</p><small>{context(t)} · {t.revision ?? 'Revision unknown'} · {usage(t)}</small></li>)}</ul> : <p className="empty-group">No records in this group.</p>}
        </section>;
      })}
    </div>}
  </>;
}
