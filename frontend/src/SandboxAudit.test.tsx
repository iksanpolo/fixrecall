// @vitest-environment jsdom
import { afterEach, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { LiveMekoView } from './LiveMekoView';
import { auditCsv } from './SandboxAudit';

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

it('simulates a complete correction and resets without contacting the API', () => {
  const request = vi.fn();
  vi.stubGlobal('fetch', request);
  render(<LiveMekoView httpEnabled={false}/>);
  fireEvent.click(screen.getByText(/Publish fix & record/));
  expect(screen.getByText('rev-01 · active')).toBeTruthy();
  fireEvent.click(screen.getByText(/Revoke old fix/));
  expect(screen.getByText('rev-01 · revoked')).toBeTruthy();
  expect(screen.getByText('rev-02 · active')).toBeTruthy();
  fireEvent.click(screen.getByText('Escalate'));
  expect(screen.getByText('Review · escalated')).toBeTruthy();
  fireEvent.click(screen.getByText('Reset simulation'));
  expect(screen.getByText('rev-01 · draft')).toBeTruthy();
  expect(request).not.toHaveBeenCalled();
});

const state = {
  mode: 'live_meko', meko_connected: false, tenant: null, tickets: [], replies: [], traces: [],
  revisions: [{revision_id:'r1', status:'active', sync_status:'done'}], decisions: {}, isolation: null,
  review_queue: [{ticket_id:'T', correction_id:'C', reply_id:'R', classification:'affected', reason:'old_revision'}],
};
const response = (body: unknown) => ({ok:true, json:async () => body});

it('requires a successful probe and positive control before reporting isolation', async () => {
  const connected = {...state, meko_connected:true};
  const request = vi.fn().mockResolvedValueOnce(response(state))
    .mockResolvedValueOnce(response(connected))
    .mockResolvedValueOnce(response({...connected, isolation:{own_hit:false,foreign_hit:false}}))
    .mockResolvedValueOnce(response({...connected, isolation:{own_hit:true,foreign_hit:true}}))
    .mockResolvedValueOnce(response({...connected, isolation:{own_hit:true,foreign_hit:false}}));
  vi.stubGlobal('fetch', request);
  render(<LiveMekoView httpEnabled/>);
  await screen.findByText(/LAST PROBE FAILED/);
  const check = screen.getByText('Test tenant isolation') as HTMLButtonElement;
  expect(check.disabled).toBe(true);
  fireEvent.click(screen.getByText('Refresh status'));
  await screen.findByText(/LAST PROBE SUCCEEDED/);
  for (const label of ['Inconclusive','Isolation failed','Isolated in this test']) {
    fireEvent.click(check);
    await screen.findByText(label);
  }
  expect(request).toHaveBeenLastCalledWith('/api/live/isolation', expect.objectContaining({method:'POST'}));
});

it('records a decision for the specific case and displays its returned state', async () => {
  const request = vi.fn().mockResolvedValueOnce(response(state))
    .mockResolvedValueOnce(response({...state, decisions:{'C:T':'closed'}}));
  vi.stubGlobal('fetch', request);
  render(<LiveMekoView httpEnabled/>);
  fireEvent.change(await screen.findByLabelText(/Review note/), {target:{value:'Checked reply'}});
  fireEvent.click(screen.getByText('Close review'));
  await screen.findByText('Review · closed');
  expect(request.mock.calls[1][0]).toBe('/api/live/review');
  expect(JSON.parse(request.mock.calls[1][1].body)).toEqual({
    ticket_id:'T', correction_id:'C', reply_id:'R', decision:'closed', reason:'Checked reply',
  });
});

it('escapes spreadsheet expressions, quotes and embedded newlines in case exports', () => {
  const csv = auditCsv({...state, review_queue:[{...state.review_queue[0],reason:'  =1,"x"\ny'}],decisions:{'C:T':'closed'}});
  expect(csv).toContain(`"'  =1,""x""\ny","closed"`);
});

it('does not announce successful quickstart when the sync is still pending', async () => {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValueOnce(response({...state, revisions:[], meko_connected:true}))
    .mockResolvedValueOnce(response({...state, meko_connected:true, revisions:[{revision_id:'r1',status:'pending',sync_status:'waiting'}]})));
  render(<LiveMekoView httpEnabled/>);
  fireEvent.click(await screen.findByText('1-Click Quickstart on Live Meko'));
  await screen.findByText(/Revision is pending/);
  expect(screen.queryByText('Done')).toBeNull();
});
