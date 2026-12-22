import {useEffect, useState} from 'react';
import type {Ticket} from './model';

export function Disposition({ticket}:{ticket:Ticket}){
  const [state,setState]=useState('loading');
  const [reason,setReason]=useState('');
  useEffect(()=>{
    fetch('/api/reviews').then(r=>r.json()).then(data=>{setReason(data[ticket.id]?.reason??'');setState(data[ticket.id]?.outcome??'open')}).catch(()=>setState('unavailable'));
  },[ticket.id]);
  if(!ticket.reviewNeeded) return null;
  return <section style={{padding:'1.3rem',background:'#fff',border:'1px solid #ccd9d7',borderRadius:16,marginTop:20}}>
    <h2>Reviewer decision</h2>
    <p>Local simulation · No customer message will be sent.</p>
    {state==='open'? <form onSubmit={async e=>{
      e.preventDefault();
      const fields = new FormData(e.currentTarget);
      const outcome=String(fields.get('outcome'));
      setState('saving');
      try {
        const r=await fetch('/api/reviews/'+encodeURIComponent(ticket.id),{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({revision:'rev-02',outcome,reason:fields.get('reason')})});
        if(r.ok) setReason(String(fields.get('reason')).trim());
        setState(r.ok?outcome:'Save failed. Reload to verify.');
      } catch {setState('Save failed. Reload to verify.')}
    }} style={{display:'flex',flexWrap:'wrap',gap:12,marginTop:14}}>
      <select aria-label="Action" name="outcome"><option value="escalate">Escalate to engineering</option><option value="close">Close review</option></select>
      <input style={{flex:'1 1 180px',padding:10}} name="reason" required minLength={3} maxLength={300} placeholder="Reason for this decision" aria-label="Reason"/>
      <button className="action">Save decision</button></form>:<p role="status">{{close:'Closed',escalate:'Escalated'}[state]??state}</p>}
    {reason && <p style={{overflowWrap:'anywhere'}}><strong>Saved reason</strong> {reason}</p>}
  </section>
}
