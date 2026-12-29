// Pure helpers, unit-tested in test/logic.test.mjs.

// Session-storage SWR hydration: paint last known rooms instantly on
// repeat open, then revalidate immediately. Age-capped so a stale
// snapshot never masquerades as current for long.
export function parseCachedState(raw,now=Date.now(),maxAgeMs=600000){
 try{const d=JSON.parse(raw);
  if(!d||!Array.isArray(d.rooms)||typeof d.at!=='number')return null;
  if(now-d.at<0||now-d.at>maxAgeMs)return null;
  return d}catch{return null}
}
// Polling is only the fallback: SSE healthy + HA websocket live means
// a 60 s safety revalidation, anything else polls every 5 s.
export function pollDue({hidden,sseHealthy,live,now,lastPollAt}){
 if(hidden)return false;
 const interval=sseHealthy&&live!==false?60000:5000;
 return now-lastPollAt>=interval;
}
// Optimistic guard: a pushed/fetched payload must not paint over a
// target the user just set locally (dial drag, global action) while
// HA truth is still catching up. Recent local targets win for a few
// seconds; once HA confirms the same value the guard entry is done.
export function guardRooms(rooms,localTargets,now=Date.now(),ttlMs=4000){
 if(!localTargets)return rooms;
 return rooms.map(room=>{
  const local=localTargets[room.id];
  if(!local||now-local.at>ttlMs)return room;
  if(room.target!=null&&Math.abs(room.target-local.target)<0.01)return room;
  return {...room,target:local.target};
 });
}
export function pruneLocalTargets(localTargets,rooms,now=Date.now(),ttlMs=4000){
 const out={};
 for(const [id,local] of Object.entries(localTargets||{})){
  if(now-local.at>ttlMs)continue;
  const room=(rooms||[]).find(r=>r.id===id);
  if(room&&room.target!=null&&Math.abs(room.target-local.target)<0.01)continue;
  out[id]=local;
 }
 return out;
}
