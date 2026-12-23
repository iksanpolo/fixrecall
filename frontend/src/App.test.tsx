// @vitest-environment jsdom
import { afterEach, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import { App } from './App';
import { demo } from './fixtures';

afterEach(cleanup);
const show = () => render(<App client={{load: async () => demo}} />);

it('opens the selected ticket trace and distinguishes viewed from used', async () => {
  show();
  fireEvent.click(await screen.findByRole('button', {name:/FR-1049/}));
  expect(screen.getByRole('heading',{name:'Decision Trace'})).toBeTruthy();
  expect(screen.getByText('Viewed only')).toBeTruthy();
  expect(screen.getByText('Rejected')).toBeTruthy();
  expect(screen.getByText('0.101')).toBeTruthy();
});
it('shows missing evidence instead of a successful empty timeline', async () => {
  show();
  fireEvent.click(await screen.findByRole('button',{name:/FR-1047/}));
  expect(screen.getByText('Trace unavailable')).toBeTruthy();
  expect(screen.getByText('Flagged at replay')).toBeTruthy();
});
it('compares revisions and separates confirmed exposure, verification, controls and after-correction examples', async () => {
  show();
  fireEvent.click(await screen.findByRole('button',{name:'Correction Review'}));
  expect(await screen.findByText(demo.correction!.replacement)).toBeTruthy();
  fireEvent.click(screen.getByRole('button',{name:'Open impact map'}));
  for (const [name, id] of [['Confirmed affected','FR-1042'],['Needs verification','FR-1047'],['Excluded','FR-1038'],['After correction','FR-1056']]) {
    expect(within(screen.getByRole('region',{name})).getByRole('button',{name:new RegExp(id)})).toBeTruthy();
  }
});
it('shows loading, retries after a safe error, and handles an empty workspace', async () => {
  const load = vi.fn().mockRejectedValueOnce(new Error('private diagnostic')).mockResolvedValueOnce({...demo,tickets:[],correction:null});
  render(<App client={{load}} />);
  expect(screen.getByRole('status').textContent).toContain('Loading workspace');
  expect((await screen.findByRole('alert')).textContent).not.toContain('private diagnostic');
  fireEvent.click(screen.getByRole('button',{name:'Retry'}));
  expect(await screen.findByText('No tickets yet')).toBeTruthy();
  expect(load).toHaveBeenCalledTimes(2);
});

it('does not present a pending correction as active', async () => {
  const correction = {...demo.correction!, state:'pending' as const};
  render(<App client={{load: async () => ({...demo, correction})}} />);
  expect(await screen.findByText('Pending review')).toBeTruthy();
  fireEvent.click(screen.getByRole('button',{name:/Explore correction impact/}));
  expect(screen.getByText('Correction is not active')).toBeTruthy();
  expect(screen.queryByRole('region',{name:'Confirmed affected'})).toBeNull();
});

it('renders the animated How It Works & Math guide and updates the expected-loss gate interactively', async () => {
  show();
  fireEvent.click(await screen.findByRole('button', {name: 'How It Works & Math'}));
  expect(screen.getByRole('heading', {name: 'How It Works & Math'})).toBeTruthy();
  expect(screen.getByText('AUTO-ACCEPT')).toBeTruthy();
  const sliders = screen.getAllByRole('slider');
  fireEvent.change(sliders[0], {target: {value: '0.70'}});
  fireEvent.change(sliders[1], {target: {value: '5'}});
  fireEvent.change(sliders[2], {target: {value: '1.5'}});
  expect(screen.getByText('AUTO-ACCEPT')).toBeTruthy();
  fireEvent.change(sliders[0], {target: {value: '0.60'}});
  expect(screen.getByText('HOLD FOR HUMAN REVIEW')).toBeTruthy();
});

it('shows static preview notice on Live Meko Hook when not in http mode', async () => {
  show();
  fireEvent.click(await screen.findByRole('button', {name: 'Live Meko Hook'}));
  expect(screen.getByText('Static preview mode')).toBeTruthy();
});
