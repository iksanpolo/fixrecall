import { expect, it } from 'vitest';
import { classify } from './impact';
import { demo } from './fixtures';

const [used, missing, onPrem, viewed, after] = demo.tickets;
const correction = demo.correction!;
it('requires matching reply context, use, revision and complete trace for confirmed exposure', () => {
  expect([used, missing, onPrem, viewed, after].map(t => classify(t,correction).group)).toEqual(['confirmed','verify','excluded','excluded','after']);
  expect(classify({...used,trace:null},correction).group).toBe('verify');
  expect(classify({...used,environment:'on-prem',trace:null},correction).group).toBe('excluded');
  expect(classify({...used,revision:'rev-other'},correction).group).toBe('excluded');
  expect(classify({...used,revision:null},correction).group).toBe('verify');
});
