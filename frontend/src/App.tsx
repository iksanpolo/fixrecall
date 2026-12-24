import { Disposition } from './Disposition';
import { Guide } from './Guide';
import { LiveMekoView } from './LiveMekoView';
import { useEffect, useMemo, useRef, useState } from 'react';
import { createHttpClient, mockClient, type Scenario } from './api';
import type { FixRecallClient, Snapshot } from './model';
import { Decision, Impact, Overview, Review, State } from './views';

const pages = {
  overview: {name:'Overview', icon:'overview', sector:'WORKSPACE', description:'Inspect decisions and follow a scoped correction back to the replies it may affect.'},
  trace: {name:'Decision Trace', icon:'trace', sector:'EVIDENCE', description:'See what the agent considered, why it made a decision, and what the reply actually used.'},
  review: {name:'Correction Review', icon:'review', sector:'REVISION', description:'Review the change, its approval evidence, and where the replacement applies.'},
  impact: {name:'Resolution Impact Map', icon:'impact', sector:'HISTORICAL AUDIT', description:'Separate confirmed exposure from evidence gaps, excluded controls, and later replies.'},
  guide: {name:'How It Works & Math', icon:'guide', sector:'EXPLAINER & MATH', description:'Animated plain-language walkthrough of FixRecall, the live Meko memory hook, and the four mathematical safeguards.'},
  live: {name:'Live Meko Hook', icon:'live', sector:'SANDBOX', description:'Follow a fix from publication to correction, then review the earlier reply. Use fictional data only.'},
} as const;
type Page = keyof typeof pages;
type Result = {source: FixRecallClient; attempt: number} & ({kind:'ready'; snapshot: Snapshot} | {kind:'error'});
function Glyph({kind}: {kind: string}) {
  const paths: Record<string,string> = {
    brand:'M12 3 4 7v5c0 5 5 8 8 9 3-1 8-4 8-9V7l-8-4Zm-3 9 2 2 4-4',
    overview:'M4 4h6v6H4zM14 4h6v6h-6zM4 14h6v6H4zM14 14h6v6h-6z',
    trace:'M5 5h3m4 0h7M5 12h3m4 0h7M5 19h3m4 0h7',
    review:'M6 3h9l4 4v14H6zM9 13l2 2 4-4',
    impact:'M12 4v6m0 0H5v6m7-6h7v6M3 16h4v4H3zM17 16h4v4h-4z',
    guide:'M12 6.5a4.5 4.5 0 0 0-4.5 4.5c0 1.8 1 3.3 2.5 4v2h4v-2c1.5-.7 2.5-2.2 2.5-4A4.5 4.5 0 0 0 12 6.5ZM9.5 20h5M12 3v1',
    live:'M4 12h4l2-5 4 10 2-5h4',
  };
  return <svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round"><path d={paths[kind]}/></svg>;
}
export function App({client}: {client?: FixRecallClient}) {
  const http = import.meta.env.VITE_DATA_MODE === 'http';
  const [scenario,setScenario] = useState<Scenario>('demo');
  const source = useMemo(() => client ?? (http ? createHttpClient(import.meta.env.VITE_SNAPSHOT_URL ?? '') : mockClient(scenario)),[client,http,scenario]);
  const [page,setPage] = useState<Page>('overview');
  const [ticket,setTicket] = useState('');
  const [attempt,retry] = useState(0);
  const [result,setResult] = useState<Result>();
  const heading = useRef<HTMLHeadingElement>(null);
  const focusNext = useRef(false);
  useEffect(() => {
    const controller = new AbortController();
    Promise.resolve().then(() => source.load(controller.signal)).then(
      snapshot => { if (!controller.signal.aborted) setResult({source, attempt, snapshot, kind:'ready'}); },
      () => { if (!controller.signal.aborted) setResult({source, attempt, kind:'error'}); },
    );
    return () => controller.abort();
  },[source,attempt]);
  useEffect(() => { if (focusNext.current) { heading.current?.focus(); focusNext.current = false; } },[page]);
  function navigate(next: Page) { if (page !== next) {focusNext.current = true; setPage(next);} }
  function open(id: string) {setTicket(id); navigate('trace');}
  const active = result?.source === source && result.attempt === attempt ? result : undefined;
  const snapshot = active?.kind === 'ready' ? active.snapshot : undefined;
  const selected = snapshot?.tickets.find(t => t.id === ticket) ?? snapshot?.tickets[0];
  const demo = !client && !http;
  return <div className="shell">
    <a className="skip" href="#main">Skip to content</a>
    <aside className="sidebar">
      <div className="brand"><span className="brand-mark"><Glyph kind="brand"/></span><div><strong>FixRecall</strong><small>SUPPORT MEMORY</small></div></div>
      <div className="nav-label">WORKBENCH</div>
      <nav aria-label="Workbench">{(Object.keys(pages) as Page[]).map(key => <button type="button" key={key} aria-current={page === key ? 'page' : undefined} onClick={() => navigate(key)}><Glyph kind={pages[key].icon}/>{pages[key].name}</button>)}</nav>
      <div className="side-foot"><span className="status-dot" aria-hidden="true"/> Local workspace<br/><small>CONTEXTCON / FIXRECALL</small></div>
    </aside>
    <div className="workspace">
      <header className="topbar">{page === 'live' ? <>
        <strong>{http ? 'Shared local sandbox' : 'Browser simulation'}</strong>
        <span className="demo-label">{http ? 'Synthetic records' : 'No Meko connection'}</span>
      </> : <><div className="tenant"><span className="tenant-mark" aria-hidden="true">{snapshot?.tenant.name.charAt(0) ?? '–'}</span><div><strong>{snapshot?.tenant.name ?? 'Workspace'}</strong><small>{snapshot?.tenant.id ?? 'No snapshot loaded'}</small></div></div><div className="top-actions">{demo ? <><span className="demo-label"><span className="status-dot" aria-hidden="true"/> Synthetic demo</span><label className="scenario">Scenario <select value={scenario} onChange={e => {setTicket(''); setScenario(e.target.value as Scenario);}}><option value="demo">Export case</option><option value="empty">Empty tenant</option><option value="error">Load failure</option></select></label></> : <span className="demo-label">Saved replay</span>}</div></>}</header>
      <main id="main" tabIndex={-1}>
        <div className="page-intro"><div className="eyebrow">FIXRECALL / {pages[page].sector}</div><h1 ref={heading} tabIndex={-1}>{pages[page].name}</h1><p>{pages[page].description}</p></div>
        {page === 'guide' ? <Guide onOpenLive={() => navigate('live')}/> : page === 'live' ? <LiveMekoView httpEnabled={http}/> : !active ? <State title="Loading workspace" kind="loading">Fetching the tenant snapshot.</State> : active.kind === 'error' ? <State title="Workspace unavailable" kind="error"><p>FixRecall could not load the snapshot. No ticket or correction data is being shown.</p><button className="action" type="button" onClick={() => retry(n => n+1)}>Retry</button></State> : snapshot && <>
          {page === 'overview' && <Overview snapshot={snapshot} open={open} impact={() => navigate('impact')}/>}
          {page === 'trace' && <Decision snapshot={snapshot} ticket={selected} select={setTicket}/>}
          {http && page === "trace" && selected && <Disposition key={selected.id} ticket={selected}/>}
          {http && page === "overview" && <p style={{marginTop:20}}>Saved synthetic replay · <a href="/api/metrics" download="metrics.json">Export benchmark metrics</a></p>}
          {page === 'review' && <Review correction={snapshot.correction} impact={() => navigate('impact')}/>}
          {page === 'impact' && <Impact snapshot={snapshot} open={open}/>}
        </>}
      </main>
    </div>
  </div>;
}
