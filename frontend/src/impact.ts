import type { Correction, Ticket } from './model';

export const groups = {
  confirmed: 'Confirmed affected', verify: 'Needs verification', excluded: 'Excluded', after: 'After correction',
} as const;
type Classification = {group: keyof typeof groups; reason: string};
/** Read-only explanation within one already authorization-scoped snapshot. */
export function classify(t: Ticket, c: Correction): Classification {
  if (t.phase === 'after') return {group:'after', reason:'Recorded after the correction; not part of this historical audit.'};
  if (t.revision !== null && t.revision !== c.fromRevision) return {group:'excluded', reason:'The reply did not reference the superseded revision.'};
  if ((t.environment !== null && t.environment !== c.environment) || (t.version !== null && t.version !== c.version)) {
    return {group:'excluded', reason:'The configuration at reply time is outside the correction scope.'};
  }
  if (t.usage === 'viewed') return {group:'excluded', reason:'The candidate was viewed but not used in the reply.'};
  if (t.revision === null || t.version === null || t.environment === null || t.usage === null || t.trace?.completeness !== 'complete') {
    return {group:'verify', reason:'Evidence is incomplete and exposure is still possible. Verify the reply record.'};
  }
  return {group:'confirmed', reason:'The reply used the superseded revision in the corrected configuration.'};
}
