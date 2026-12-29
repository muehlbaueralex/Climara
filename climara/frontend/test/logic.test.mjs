import test from 'node:test';
import assert from 'node:assert/strict';
import {parseCachedState, pollDue, guardRooms, pruneLocalTargets} from '../src/logic.js';

test('cached state: fresh snapshot paints, stale/garbage does not', () => {
  const raw = JSON.stringify({at: 1000, rooms: [{id: 'a'}]});
  assert.equal(parseCachedState(raw, 2000).rooms[0].id, 'a');
  assert.equal(parseCachedState(raw, 1000 + 600001), null);
  assert.equal(parseCachedState('nope', 2000), null);
  assert.equal(parseCachedState(JSON.stringify({at: 1000}), 2000), null);
});

test('poll fallback: 60 s when SSE+live healthy, 5 s otherwise, never hidden', () => {
  const base = {hidden: false, sseHealthy: true, live: true, now: 100000, lastPollAt: 0};
  assert.equal(pollDue({...base, now: 59999}), false);
  assert.equal(pollDue({...base, now: 60000}), true);
  assert.equal(pollDue({...base, sseHealthy: false, now: 5000}), true);
  assert.equal(pollDue({...base, live: false, now: 4999}), false);
  assert.equal(pollDue({...base, hidden: true, now: 999999}), false);
});

test('optimistic guard: recent local target wins, confirmed/expired does not', () => {
  const rooms = [{id: 'a', target: 20}, {id: 'b', target: 21}];
  const local = {a: {target: 23, at: 1000}};
  assert.equal(guardRooms(rooms, local, 2000)[0].target, 23);
  assert.equal(guardRooms(rooms, local, 2000)[1].target, 21);
  assert.equal(guardRooms(rooms, local, 1000 + 4001)[0].target, 20);
  const confirmed = [{id: 'a', target: 23}];
  assert.equal(guardRooms(confirmed, local, 2000)[0].target, 23);
  assert.deepEqual(pruneLocalTargets(local, confirmed, 2000), {});
  assert.deepEqual(pruneLocalTargets(local, rooms, 1000 + 4001), {});
  assert.deepEqual(pruneLocalTargets(local, rooms, 2000), local);
});
