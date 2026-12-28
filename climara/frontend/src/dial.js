// Pure dial geometry. Angles are screen-space degrees (0 = 3 o'clock,
// increasing clockwise because SVG y grows downwards).
// Arc: 240 degrees, starting bottom-left (150) through top (270)
// to bottom-right (390 = 30). The 120-degree gap sits at the bottom.
export const DIAL = {min: 16, max: 26, start: 150, sweep: 240};

export const clampTemp = v =>
  Math.min(DIAL.max, Math.max(DIAL.min, Math.round(v * 2) / 2));

export const fracOf = v =>
  (Math.min(DIAL.max, Math.max(DIAL.min, v)) - DIAL.min) / (DIAL.max - DIAL.min);

export const angleOf = v => DIAL.start + fracOf(v) * DIAL.sweep;

export const pointOnArc = (v, cx, cy, r) => {
  const a = angleOf(v) * Math.PI / 180;
  return {x: cx + r * Math.cos(a), y: cy + r * Math.sin(a)};
};

// Inverse of angleOf for pointer drags. Pointer angle is normalized into
// [150, 510); angles inside the bottom gap (390..510, i.e. 30..150)
// snap to the nearer arc end.
export function tempFromPoint(x, y, cx, cy) {
  let a = Math.atan2(y - cy, x - cx) * 180 / Math.PI; // -180..180
  if (a < 0) a += 360; // 0..360
  if (a < DIAL.start) a += 360; // bottom gap + right end -> 360..510
  const end = DIAL.start + DIAL.sweep; // 390
  if (a > end) a = (a - end) < (DIAL.start + 360 - a) ? end : DIAL.start;
  const clamped = Math.min(end, Math.max(DIAL.start, a));
  return clampTemp(DIAL.min + ((clamped - DIAL.start) / DIAL.sweep) * (DIAL.max - DIAL.min));
}

export const arcDash = (v, r) => {
  const c = 2 * Math.PI * r;
  return `${(fracOf(v) * DIAL.sweep / 360) * c} ${c}`;
};
export const trackDash = r => {
  const c = 2 * Math.PI * r;
  return `${(DIAL.sweep / 360) * c} ${c}`;
};
