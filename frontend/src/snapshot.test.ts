import {expect,it} from 'vitest';
import snapshot from './snapshot.json';
import {mapSnapshot} from './api';
import {classify} from './impact';
it('maps the FastAPI replay and distinguishes historical exposure',()=>{
 const data=mapSnapshot(snapshot);
 expect(data.tickets.map(t=>classify(t,data.correction!).group)).toEqual(['confirmed','excluded','excluded','verify','after','after','after','after']);
});
