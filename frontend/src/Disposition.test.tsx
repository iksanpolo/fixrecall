// @vitest-environment jsdom
import {afterEach,expect,it,vi} from 'vitest';
import {cleanup,fireEvent,render,screen} from '@testing-library/react';
import {Disposition} from './Disposition';
import {demo} from './fixtures';
afterEach(()=>{ cleanup(); vi.unstubAllGlobals(); });
it('saves a local escalation bound to the displayed revision',async()=>{
 const request=vi.fn().mockResolvedValueOnce({json:async()=>({})}).mockResolvedValueOnce({ok:true});
 vi.stubGlobal('fetch',request);
 render(<Disposition ticket={demo.tickets[0]}/>);
 fireEvent.change(await screen.findByLabelText('Reason'),{target:{value:'Check missing evidence'}});
 fireEvent.click(screen.getByText('Save decision'));
 expect(await screen.findByText('Escalated')).toBeTruthy();
 expect(request.mock.calls[1][0]).toBe('/api/reviews/FR-1042');
 expect(JSON.parse(request.mock.calls[1][1].body)).toEqual({revision:'rev-02',outcome:'escalate',reason:'Check missing evidence'});
});
it('reopens the saved reason without allowing a second submission',async()=>{
 const t=demo.tickets[0];
 vi.stubGlobal('fetch',vi.fn().mockResolvedValue({json:async()=>({[t.id]:{outcome:'close',reason:'No affected reply found'}})}));
 render(<Disposition ticket={t}/>);
 expect(await screen.findByText('Closed')).toBeTruthy();
 expect(screen.getByText(/No affected reply found/)).toBeTruthy();
 expect(screen.queryByText('Save decision')).toBeNull();
});
