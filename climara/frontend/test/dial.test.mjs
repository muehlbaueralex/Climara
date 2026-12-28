import test from 'node:test';
import assert from 'node:assert/strict';
import {angleOf, pointOnArc, tempFromPoint, arcDash} from '../src/dial.js';

const CX = 110, CY = 110, R = 88;
const near = (a, b, eps = 1e-6) => Math.abs(a - b) < eps;

test('arc endpoints and top', () => {
  assert.equal(angleOf(16), 150);
  assert.equal(angleOf(21), 270); // top
  assert.equal(angleOf(26), 390);
  const p16 = pointOnArc(16, CX, CY, R);
  assert.ok(p16.x < CX && p16.y > CY, '16 bottom-left');
  const p21 = pointOnArc(21, CX, CY, R);
  assert.ok(near(p21.x, CX, 1e-9) && near(p21.y, CY - R, 1e-9), '21 top center');
  const p26 = pointOnArc(26, CX, CY, R);
  assert.ok(p26.x > CX && p26.y > CY, '26 bottom-right');
  assert.ok(near(p16.y, p26.y), 'endpoints symmetric');
});

test('handle lies exactly on radius for all half-degree steps', () => {
  for (let v = 16; v <= 26; v += 0.5) {
    const p = pointOnArc(v, CX, CY, R);
    assert.ok(near(Math.hypot(p.x - CX, p.y - CY), R, 1e-9), `r at ${v}`);
  }
});

test('drag inverse round-trips every half-degree step', () => {
  for (let v = 16; v <= 26; v += 0.5) {
    const p = pointOnArc(v, CX, CY, R);
    assert.equal(tempFromPoint(p.x, p.y, CX, CY), v, `round-trip ${v}`);
  }
});

test('bottom gap snaps to nearer end', () => {
  const pt = deg => ({x: CX + R * Math.cos(deg * Math.PI / 180), y: CY + R * Math.sin(deg * Math.PI / 180)});
  let p = pt(120); assert.equal(tempFromPoint(p.x, p.y, CX, CY), 16); // gap left
  p = pt(60); assert.equal(tempFromPoint(p.x, p.y, CX, CY), 26); // gap right
});

test('progress dash length is frac of 240-degree arc', () => {
  const c = 2 * Math.PI * R;
  assert.ok(near(parseFloat(arcDash(26, R)), (240 / 360) * c));
  assert.ok(near(parseFloat(arcDash(21, R)), 0.5 * (240 / 360) * c));
  assert.equal(parseFloat(arcDash(16, R)), 0);
});
