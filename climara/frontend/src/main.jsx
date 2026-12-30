import React,{useEffect,useMemo,useRef,useState} from 'react';
import {createRoot} from 'react-dom/client';
import './styles.css';
import {ROOM_IMAGES} from './rooms.js';
import {DIAL,clampTemp,angleOf,pointOnArc,tempFromPoint,arcDash,trackDash} from './dial.js';
import {parseCachedState,pollDue,guardRooms,pruneLocalTargets} from './logic.js';
// Own Card/ToggleButton (0.6.0): Astryx shipped ~403 kB of the 424 kB
// CSS bundle plus a 65 kB tooltip chunk for these two components and
// the theme wrapper, while styles.css already overrode their look
// (24 px radius, glass toggles). These render the identical DOM the
// CSS expects; see DESIGN.md for the measured rationale.
const Card=({padding,children,...props})=><div {...props}>{children}</div>;
const ToggleButton=({label,icon,isPressed,onPressedChange})=>
 <button type="button" aria-pressed={isPressed} aria-label={label}
  onClick={()=>onPressedChange(!isPressed)}>{icon}</button>;

const fmt=v=>v==null?'–':Number(v).toFixed(1).replace('.',',');
const fmtSlot=t=>String(t).replace(/(\d{1,2}:\d{2}):\d{2}/g,'$1');
const fmtHum=v=>v==null?'–':Math.round(Number(v));
const fmtCountdown=until=>{const sec=Math.max(0,Math.ceil(until-Date.now()/1000));return `${String(Math.floor(sec/60)).padStart(2,'0')}:${String(sec%60).padStart(2,'0')}`};
const greeting=()=>{const h=new Date().getHours();return h<5?'Gute Nacht':h<11?'Guten Morgen':h<18?'Guten Tag':'Guten Abend'};
const clamp=clampTemp;
function palette(r){const heat=r.state==='heat';const diff=(r.target??21)-(r.current??21);
 if(heat&&diff>0.2)return{name:'heating',bg:'linear-gradient(145deg,#5b3205,#3a2003 60%,#2a1702)',fg:'#f5a623',soft:'rgba(245,166,35,.16)'};
 if((r.current??21)<19)return{name:'cool',bg:'linear-gradient(145deg,#0b3552,#07263c 60%,#051b2b)',fg:'#38bdf8',soft:'rgba(56,189,248,.16)'};
 return{name:'satisfied',bg:'linear-gradient(145deg,#0b4636,#073528 60%,#05271d)',fg:'#2ee6a8',soft:'rgba(46,230,168,.16)'};}
// Heating semantics with a ±0.3° deadband around the target:
// clearly below -> heating, within the band -> target reached,
// clearly above -> warmer than target, heating paused.
const tempState=(current,target)=>current==null||target==null?'unknown':current>target+0.3?'warmer':current<target-0.3?'heating':'reached';
const reached=r=>tempState(r.current,r.target)==='reached';
const warmer=r=>tempState(r.current,r.target)==='warmer';
const heatingActive=r=>r.state==='heat'&&tempState(r.current,r.target)==='heating';
async function api(path,opts){const r=await fetch(path,{headers:{'Content-Type':'application/json'},...opts});if(!r.ok)throw new Error(await r.text());return r.json()}

const Icon=({d,label})=><svg className="icon" viewBox="0 0 24 24" role="img" aria-label={label}><path d={d}/></svg>;
const DropIcon=()=><Icon label="Luftfeuchtigkeit" d="M12 3c3.5 4.2 6 7.6 6 11a6 6 0 1 1-12 0c0-3.4 2.5-6.8 6-11z"/>;
const FlameIcon=()=><Icon label="Heizt" d="M12 2c1 4-4 6-4 10a4.5 4.5 0 0 0 9 0c0-2-1-3.5-2-5-.3 1.2-1 2-2 2.5C13.5 6.5 13 4 12 2z"/>;
const CalendarIcon=()=><svg className="calIcon" viewBox="0 0 24 24" aria-hidden="true"><path d="M5 5h14a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V7a2 2 0 0 1 2-2zM3 10h18M8 3v4M16 3v4" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round"/></svg>;
const RetryIcon=()=><svg className="retryIcon" viewBox="0 0 24 24" aria-hidden="true"><path d="M20 12a8 8 0 1 1-2.34-5.66M20 4v5h-5" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"/></svg>;
const CloseIcon=()=><svg className="closeIcon" viewBox="0 0 24 24" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round"/></svg>;
const ChartIcon=()=><svg className="chartIcon" viewBox="0 0 24 24" aria-hidden="true"><path d="M4 4v16h16M7 15l4-5 3 3 5-7" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round"/></svg>;
const HeatIcon=()=><svg className="togIcon" viewBox="0 0 24 24" aria-hidden="true"><path d="M7 4c-1.6 2.4 1.6 3.6 0 6s1.6 3.6 0 6M12 4c-1.6 2.4 1.6 3.6 0 6s1.6 3.6 0 6M17 4c-1.6 2.4 1.6 3.6 0 6s1.6 3.6 0 6" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round"/></svg>;
const ChevronLeft=()=><svg className="chevIcon" viewBox="0 0 24 24" aria-hidden="true"><path d="M14.5 5L8 12l6.5 7" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round"/></svg>;
const ChevronRight=()=><svg className="chevIcon" viewBox="0 0 24 24" aria-hidden="true"><path d="M9.5 5L16 12l-6.5 7" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round"/></svg>;
const BackIcon=()=><svg className="backIcon" viewBox="0 0 24 24" aria-hidden="true"><path d="M20 12H5M11 5l-7 7 7 7" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round"/></svg>;
const ActionIcon=({action})=>{
 const paths={resume:'M5 5h14a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V7a2 2 0 0 1 2-2zM3 10h18M8 3v4M16 3v4M9 16l2 2 4-4',away:'M20 13A8.5 8.5 0 1 1 11 4a7 7 0 0 0 9 9z',boost:'M13 2 5 13h5l-1 9 8-11h-5z'};
 return <svg className="actionIcon" viewBox="0 0 24 24" aria-hidden="true"><path d={paths[action]} fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinejoin="round" strokeLinecap="round"/></svg>};


function IsoRoom({type,heating,humidity}){
 const key=String(type||'').toLowerCase();
 const img=key.includes('wohn')||key.includes('living')?ROOM_IMAGES.living_room:key.includes('schlaf')||key.includes('bed')?ROOM_IMAGES.bedroom:ROOM_IMAGES.bathroom;
 const drops=Array.from({length:Math.min(10,Math.max(2,Math.round((humidity||40)/8)))});
 return <div className={heating?'roomHero heating':'roomHero'} role="img" aria-label="Isometrischer Raum">
  <img src={img} alt="" draggable="false"/>
  <div className="heatGlow" aria-hidden="true"/>
  <div className="humidityParticles" aria-hidden="true">{drops.map((_,i)=><i key={i} style={{left:`${12+i*8}%`,top:`${18+(i%4)*13}%`,animationDelay:`${i*.35}s`}}/>)}</div>
 </div>
}

function Dial({value,current,onChange}){
 const ref=useRef();const CX=110,CY=110,R=88;
 const handle=pointOnArc(value,CX,CY,R);
 const cur=current==null?null:pointOnArc(current,CX,CY,R-26);
 const ticks=Array.from({length:21},(_,i)=>16+i*.5);
 const setFromEvent=e=>{const r=ref.current.getBoundingClientRect();
  onChange(tempFromPoint((e.clientX-r.left)/r.width*220,(e.clientY-r.top)/r.height*220,CX,CY))};
 return <div className="dialWrap">
  <div ref={ref} className="dial" role="slider" aria-label="Zieltemperatur" aria-valuemin={16} aria-valuemax={26} aria-valuenow={value} tabIndex={0}
   onKeyDown={e=>{if(e.key==='ArrowUp'||e.key==='ArrowRight')onChange(clamp(value+.5));if(e.key==='ArrowDown'||e.key==='ArrowLeft')onChange(clamp(value-.5))}}
   onPointerDown={e=>{e.currentTarget.setPointerCapture(e.pointerId);setFromEvent(e)}}
   onPointerMove={e=>e.buttons&&setFromEvent(e)}>
  <svg viewBox="0 0 220 220" aria-hidden="true">
   <circle cx={CX} cy={CY} r={R} className="dialTrack" strokeDasharray={trackDash(R)} transform={`rotate(${DIAL.start} ${CX} ${CY})`}/>
   <circle cx={CX} cy={CY} r={R} className="dialProg" strokeDasharray={arcDash(value,R)} transform={`rotate(${DIAL.start} ${CX} ${CY})`}/>
   {ticks.map(t=>{const major=Number.isInteger(t);const a=pointOnArc(t,CX,CY,R-14),b=pointOnArc(t,CX,CY,R-(major?22:18));
    return <line key={t} x1={a.x} y1={a.y} x2={b.x} y2={b.y} className={major?'tick major':'tick'}/>})}
   {[16,21,26].map(t=>{const p=pointOnArc(t,CX,CY,R-34);
    return <text key={t} x={p.x} y={p.y} className="tickLabel" textAnchor="middle" dominantBaseline="middle">{t}°</text>})}
   {cur&&<circle cx={cur.x} cy={cur.y} r="5" className="currentMarker"/>}
   <circle cx={handle.x} cy={handle.y} r="13" className="dialHandle"/>
  </svg>
  <div className="dialCenter"><span>Ziel</span><strong>{fmt(value)}°</strong>
   <small>{current==null?'ziehen oder tippen':`Ist ${fmt(current)}°`}</small></div>
  </div>
  <div className="stepRow">
   <button aria-label="Zieltemperatur senken" onClick={()=>onChange(clamp(value-.5))}>−</button>
   <button aria-label="Zieltemperatur erhöhen" onClick={()=>onChange(clamp(value+.5))}>+</button>
  </div>
 </div>
}

function HumPill({r,className='humPill',style}){
 const warn=r.humidity_warning;
 return <span className={`${className}${warn==='alert'?' humAlert':warn==='warn'?' humWarn':''}`} style={warn?undefined:style}><DropIcon/>{fmtHum(r.humidity)} %{warn?' · Lüften':''}</span>}

function RoomCard({r,onOpen}){
 const pal=palette(r);const heating=heatingActive(r);
 return <Card className="card" padding={0} role="button" tabIndex={0} aria-label={`${r.name} öffnen, aktuell ${fmt(r.current)} Grad, Ziel ${fmt(r.target)} Grad`} onClick={onOpen} onKeyDown={e=>{if((e.key==='Enter'||e.key===' ')&&e.target===e.currentTarget){e.preventDefault();onOpen()}}} style={{background:pal.bg,color:pal.fg}}>
  <div className="cardTopRow"><HumPill r={r} style={{background:pal.soft}}/><span className="cardChevron" aria-hidden="true">›</span></div>
  <div className="cardMain"><strong className="bigTemp">{fmt(r.current)}°</strong>
   <h2 title={r.name}>{r.name}</h2>
   <p className="statusLine">{heating?`Heizt auf ${fmt(r.target)}°`:`Eingestellt auf ${fmt(r.target)}°`}</p></div>
 </Card>
}

function ArcDial({value,current,onChange}){
 const ref=useRef();const CX=140,CY=140,R=112;
 const handle=pointOnArc(value,CX,CY,R);
 const cur=current==null?null:pointOnArc(current,CX,CY,R);
 const state=tempState(current,value);const done=state==='reached';const warm=state==='warmer';const heating=state==='heating';
 const lastSnap=useRef(value);
 const set=e=>{const r=ref.current.getBoundingClientRect();const v=tempFromPoint((e.clientX-r.left)/r.width*280,(e.clientY-r.top)/r.height*280,CX,CY);
  // 0.5° snap (clampTemp) with haptic tick on each snap change, Apple-Home style
  if(v!==lastSnap.current){lastSnap.current=v;try{navigator.vibrate?.(10)}catch{}}
  onChange(v)};
 // Smooth continuous gradient along the arc (blue low -> teal -> green ->
 // yellow -> orange high), diagonal user-space gradient from arc start
 // (bottom-left) to arc end (top-right). One stroked circle with round caps
 // and dash length exactly start->handle, so caps align with track/handle.
 return <div className="arcWrap">
  <div ref={ref} className="arcDial" role="slider" aria-label={`Zieltemperatur, aktuell ${fmt(current)} Grad${warm?', wärmer als Ziel, Heizung pausiert':done?', Ziel erreicht':heating?', heizt auf Ziel':''}`} aria-valuemin={16} aria-valuemax={26} aria-valuenow={value} tabIndex={0}
   onKeyDown={e=>{if(e.key==='ArrowUp'||e.key==='ArrowRight')onChange(clamp(value+.5));if(e.key==='ArrowDown'||e.key==='ArrowLeft')onChange(clamp(value-.5))}}
   onPointerDown={e=>{e.currentTarget.setPointerCapture(e.pointerId);set(e)}} onPointerMove={e=>e.buttons&&set(e)}>
  <svg viewBox="0 0 280 280" aria-hidden="true">
   <defs>
    <linearGradient id="arcGradient" gradientUnits="userSpaceOnUse" x1="34" y1="226" x2="246" y2="54" gradientTransform={`rotate(${-DIAL.start} 140 140)`}>
     <stop offset="0" stopColor="#2563eb"/>
     <stop offset="0.32" stopColor="#14b8a6"/>
     <stop offset="0.55" stopColor="#22c55e"/>
     <stop offset="0.78" stopColor="#eab308"/>
     <stop offset="1" stopColor="#f97316"/>
    </linearGradient>
   </defs>
   <circle cx={CX} cy={CY} r={R} className="arcTrack" strokeDasharray={trackDash(R)} transform={`rotate(${DIAL.start} ${CX} ${CY})`}/>
   <circle cx={CX} cy={CY} r={R} className="arcProg" stroke="url(#arcGradient)" strokeDasharray={arcDash(value,R)} transform={`rotate(${DIAL.start} ${CX} ${CY})`}/>
   {cur&&<circle cx={cur.x} cy={cur.y} r="6" className="arcCurrent"/>}
   <circle cx={handle.x} cy={handle.y} r="17" className="arcHandle"/>
  </svg>
  <div className="arcCenter"><span>{heating?'HEIZEN AUF':'EINGESTELLT AUF'}</span><strong>{fmt(value)}°</strong></div>
  </div>
  {current!=null&&<p className="detailStatus">{warm?'Wärmer als Ziel · Heizung pausiert':done?'Ziel erreicht':'Heizung läuft'}</p>}
 </div>
}

function NextChange({room,onOpen,onResume}){
 const sc=room.schedule;
 const when=sc?.next_trigger?new Date(sc.next_trigger):null;
 const fallback=(()=>{const m=/^(\d{1,2}):(\d{2})/.exec(sc?.next_time||'');if(!m)return null;
  const d=new Date();d.setHours(Number(m[1]),Number(m[2]),0,0);if(d<=new Date())d.setDate(d.getDate()+1);return d})();
 const whenDate=when&&!isNaN(when)?when:fallback;
 const whenText=whenDate?`${whenDate.toLocaleDateString('de-DE',{weekday:'short'}).replace(/\.$/,'')}. ${whenDate.toLocaleTimeString('de-DE',{hour:'2-digit',minute:'2-digit'})}`:sc?.next_time;
 const value=!sc?'Kein Zeitplan gefunden'
  :!sc.enabled?'Zeitplan ist aus'
  :whenText?`${whenText} Uhr${sc.next_target!=null?` → ${fmt(sc.next_target)}°`:''}`
  :'Plan läuft';
 // Manual override merged into this card (no separate banner): target
 // differs from current slot, holds until next slot, resume resets it.
 const manual=!!(sc?.enabled&&sc.current_target!=null&&room.target!=null&&Math.abs(room.target-sc.current_target)>=0.05);
 const until=sc?.next_time||sc?.current_until;
 const then=sc?.next_target??sc?.current_target;
 const manualText=until?`Manuell bis ${until} · dann Zeitplan ${fmt(then)}°`:`Manuell · Zeitplan ${fmt(sc?.current_target)}°`;
 return <section className={`nextChange${manual?' manual':''}`} aria-label={manual?`Als Nächstes: ${value}. ${manualText}`:`Als Nächstes: ${value}`}>
  <button type="button" className="nextChangeMain" onClick={onOpen} aria-label={`Zeitplan öffnen. Als Nächstes: ${value}`}>
   <span className="nextChangeText"><small>Als Nächstes{manual?' · Manuell':''}</small><strong>{value}</strong></span>
   {sc&&<span className={sc.enabled?'zeitplanState on':'zeitplanState'}>{sc.enabled?'Aktiv':'Aus'}</span>}
   <span className="cardChevron" aria-hidden="true">›</span>
  </button>
  {manual&&<div className="nextChangeManual" role="status">
   <span>{manualText}</span>
   <button type="button" onClick={()=>onResume(sc.current_target)}>Zeitplan fortsetzen</button>
  </div>}
 </section>
}

const DAYS=[['mon','Montag'],['tue','Dienstag'],['wed','Mittwoch'],['thu','Donnerstag'],['fri','Freitag'],['sat','Samstag'],['sun','Sonntag']];
const toMin=t=>{const m=/^(\d{1,2}):(\d{2})/.exec(t||'');return m?Number(m[1])*60+Number(m[2]):null};
const blockColor=t=>t==null?'#3f3f46':t<=19?'#155e63':t<=21?'#92600a':t<=22.5?'#a16207':'#9a4a08';
const blockFg=t=>t==null?'#d4d4d8':t<=19?'#5eead4':'#fde68a';
// Timeline segments for one day from all plans covering it. A slot runs
// start->stop (wrapping past midnight splits in two); without a stop it
// runs until the next slot starts. Gaps stay empty (honest), tado fills
// the whole day because its blocks always tile 0-24.
function daySegments(plans,day){
 const segs=[];
 for(const plan of plans){
  const wd=plan.weekdays?.length?plan.weekdays:['daily'];
  if(!wd.includes('daily')&&!wd.includes(day))continue;
  const slots=(plan.slots||[]).filter(s=>toMin(s.start)!=null);
  slots.forEach((slot,i)=>{
   const start=toMin(slot.start);
   let stop=toMin(slot.stop);
   if(stop==null){const next=slots.map(x=>toMin(x.start)).filter(x=>x>start).sort((a,b)=>a-b)[0];stop=next??1440}
   if(stop===0)stop=1440;
   const base={plan,slot,target:slot.target};
   if(stop>start)segs.push({...base,from:start,to:stop});
   else{segs.push({...base,from:start,to:1440});if(stop>0)segs.push({...base,from:0,to:stop})}
  });
 }
 return segs.sort((a,b)=>a.from-b.from);
}

const DAY_SHORT={mon:'Mo',tue:'Di',wed:'Mi',thu:'Do',fri:'Fr',sat:'Sa',sun:'So'};
const expandDays=plan=>{const wd=plan.weekdays?.length?plan.weekdays:['daily'];const out=new Set();
 for(const d of wd){if(d==='daily')DAYS.forEach(([k])=>out.add(k));
  else if(d==='workday')DAYS.slice(0,5).forEach(([k])=>out.add(k));
  else if(d==='weekend')DAYS.slice(5).forEach(([k])=>out.add(k));
  else out.add(d)}
 return DAYS.map(([k])=>k).filter(k=>out.has(k))};
const dayLabel=days=>{if(days.length===7)return 'Täglich';
 const idx=days.map(d=>DAYS.findIndex(([k])=>k===d));
 if(days.length>=2&&idx.every((v,i)=>i===0||v===idx[i-1]+1))
  return `${DAY_SHORT[days[0]]}–${DAY_SHORT[days[days.length-1]]}`;
 return days.map(d=>DAY_SHORT[d]).join(', ')};
// One group = plans with identical blocks; days are the union, so a
// weekday plan plus an identical weekend plan shows as one Täglich
// group. Editing a block applies to every plan in the group.
function groupPlans(plans){
 const groups=new Map();
 for(const plan of plans){
  const key=JSON.stringify([plan.enabled,(plan.slots||[]).map(s=>[s.start,s.stop,s.target])]);
  if(!groups.has(key))groups.set(key,{key,plans:[],slots:plan.slots||[],days:new Set(),names:[]});
  const g=groups.get(key);g.plans.push(plan);g.names.push(plan.name);
  expandDays(plan).forEach(d=>g.days.add(d));
 }
 return [...groups.values()].map(g=>({...g,days:DAYS.map(([k])=>k).filter(k=>g.days.has(k))}))
  .sort((a,b)=>DAYS.findIndex(([k])=>k===a.days[0])-DAYS.findIndex(([k])=>k===b.days[0]));
}
const DEFAULT_SLOTS=[{start:'00:00',stop:'09:00',target:20},{start:'09:00',stop:'22:00',target:22},{start:'22:00',stop:'00:00',target:20}];

function SchedulePage({room,awayTemp,onAwayTemp,onBack,onChanged}){
 const [plans,setPlans]=useState(null),[error,setError]=useState(''),[editor,setEditor]=useState(null),[override,setOverride]=useState(null),[busy,setBusy]=useState(false),[toast,setToast]=useState('');
 const toastTimer=useRef(null);
 const showToast=msg=>{setToast(msg);clearTimeout(toastTimer.current);
  toastTimer.current=setTimeout(()=>setToast(''),3000)};
 useEffect(()=>()=>clearTimeout(toastTimer.current),[]);
 const loadPlans=async()=>{try{const d=await api(`api/rooms/${room.id}/schedule`);setPlans(d.plans||[]);setError('')}catch{setPlans([]);setError('Zeitplan konnte nicht geladen werden')}};
 useEffect(()=>{loadPlans()},[room.id]);
 const groups=plans?groupPlans(plans):[];
 const today=DAYS[(new Date().getDay()+6)%7][0];
 const fail=e=>{let msg='Speichern fehlgeschlagen';try{const d=JSON.parse(e.message);if(d.detail)msg=`Nicht gespeichert: ${typeof d.detail==='string'?d.detail:JSON.stringify(d.detail)}`}catch{}return msg};
 const refresh=async()=>{await loadPlans();onChanged()};
 // Day chips are fully adjustable Mo-So: tapping a day moves it into
 // this group, tapping an active day removes it. The backend splits /
 // merges the underlying Scheduler-Card plans.
 const toggleDay=async(group,day)=>{
  if(busy)return;
  const days=group.days.includes(day)?group.days.filter(d=>d!==day):DAYS.map(([k])=>k).filter(k=>k===day||group.days.includes(k));
  if(!days.length)return;
  setBusy(true);setError('');
  try{await api(`api/rooms/${room.id}/schedule/group`,{method:'POST',body:JSON.stringify({
    days,slots:group.slots.map(s=>({start:s.start,stop:s.stop||null,target:s.target})),
    schedule_ids:group.plans.map(pl=>pl.schedule_id)})});
   await refresh();
   showToast(`${DAY_SHORT[day]} ${group.days.includes(day)?'entfernt':'verschoben'}`)}
  catch(e){setError(fail(e));await loadPlans()}
  finally{setBusy(false)}};
 const openEdit=(group,slot)=>setEditor({group,slot,start:slot.start,stop:slot.stop||'',target:slot.target??21,isNew:false,error:''});
 const openAdd=group=>setEditor({group,slot:null,start:'12:00',stop:'18:00',target:22,isNew:true,error:''});
 const save=async()=>{if(!editor||busy)return;setBusy(true);
  try{for(const plan of editor.group.plans){
    if(editor.isNew)await api(`api/rooms/${room.id}/schedule/block`,{method:'POST',body:JSON.stringify({schedule_id:plan.schedule_id,start:editor.start,stop:editor.stop||null,target:editor.target})});
    else await api(`api/rooms/${room.id}/schedule/slot`,{method:'POST',body:JSON.stringify({schedule_id:plan.schedule_id,index:editor.slot.index,start:editor.start,stop:editor.stop||null,target:editor.target})});
   }
   setEditor(null);await refresh()}
  catch(e){setEditor(ed=>({...ed,error:fail(e)}))}
  finally{setBusy(false)}};
 const remove=async()=>{if(!editor||editor.isNew||busy)return;setBusy(true);
  try{for(const plan of editor.group.plans)
    await api(`api/rooms/${room.id}/schedule/block?index=${editor.slot.index}&schedule_id=${encodeURIComponent(plan.schedule_id)}`,{method:'DELETE'});
   setEditor(null);await refresh()}
  catch(e){setEditor(ed=>({...ed,error:fail(e)}))}
  finally{setBusy(false)}};
 const saveOverride=async()=>{if(!override||busy||!override.days.length)return;setBusy(true);
  try{await api(`api/rooms/${room.id}/schedule/group`,{method:'POST',body:JSON.stringify({
    days:override.days,slots:override.slots.map(s=>({start:s.start,stop:s.stop||null,target:s.target}))})});
   setOverride(null);await refresh()}
  catch(e){setOverride(o=>({...o,error:fail(e)}))}
  finally{setBusy(false)}};
 const dayChips=(selected,onTap,disabled)=>(
  <div className="dayChips" role="group" aria-label="Wochentage">
   {DAYS.map(([day])=>{const on=selected.includes(day);
    return <button key={day} type="button" className={`dayChip${on?' on':''}${day===today?' today':''}`}
     aria-pressed={on} aria-label={`${DAYS.find(([k])=>k===day)[1]}${on?' aktiv':''}`}
     disabled={disabled} onClick={()=>onTap(day)}>{DAY_SHORT[day]}</button>})}
  </div>);
 return <main className="app schedulePage">
  <header className="detailHead"><h1>{room.name}</h1>
   <button type="button" className="closeBtn" aria-label="Zeitplan schließen" onClick={onBack}><CloseIcon/></button></header>
  <p className="scheduleTitle">Zeitplan</p>
  <p className="scheduleHint">Eine Gruppe gilt für die gewählten Tage. Tage antippen, um sie zu verschieben – Blöcke einmal ändern gilt für die ganze Gruppe.</p>
  <section className="awayCard" aria-label="Abwesend-Temperatur">
   <div><strong>Abwesend-Temperatur</strong><small>Zieltemperatur bei Abwesend</small></div>
   <div className="slotStepper awayStepper">
    <button type="button" aria-label="Abwesend-Temperatur senken" onClick={()=>onAwayTemp(clamp(awayTemp-.5))}>−</button>
    <strong>{fmt(awayTemp)}°</strong>
    <button type="button" aria-label="Abwesend-Temperatur erhöhen" onClick={()=>onAwayTemp(clamp(awayTemp+.5))}>+</button>
   </div>
  </section>
  {error&&<p className="error" role="alert">{error}</p>}
  {plans==null&&<p className="loading">Zeitplan wird geladen …</p>}
  {plans!=null&&plans.length===0&&<section className="dayCard">
   <p className="zeitplanEmpty">Noch kein Zeitplan für diesen Raum.</p>
   <button type="button" className="addBlock" onClick={()=>setOverride({days:DAYS.map(([k])=>k),slots:DEFAULT_SLOTS,error:'',create:true})}>Zeitplan anlegen</button>
  </section>}
  {groups.map(group=>{
   const segs=daySegments([{weekdays:['daily'],slots:group.slots}],'mon');
   return <section key={group.key} className="dayCard" aria-label={`Zeitplan ${dayLabel(group.days)}`}>
    <div className="dayHead"><h2>{dayLabel(group.days)}</h2>
     {group.days.includes(today)&&<span className="todayBadge">Heute</span>}</div>
    {dayChips(group.days,day=>toggleDay(group,day),busy)}
    {segs.length>0
     ?<><div className="timeline" role="group" aria-label={`Zeitblöcke ${dayLabel(group.days)}`}>
       {segs.map((seg,i)=>{const w=(seg.to-seg.from)/1440*100;
        return <button key={i} type="button" className="timeBlock" style={{left:`${seg.from/1440*100}%`,width:`calc(${w}% - 3px)`,background:blockColor(seg.target),color:blockFg(seg.target)}}
         aria-label={`Zeitblock ${seg.slot.start} bis ${seg.slot.stop||''}, ${fmt(seg.target)} Grad, bearbeiten`}
         onClick={()=>openEdit(group,seg.slot)}>{w>11&&<span>{fmt(seg.target)}°</span>}</button>})}
      </div>
      <div className="timelineScale" aria-hidden="true"><span>0:00</span><span>8:00</span><span>16:00</span><span>24:00</span></div></>
     :<p className="zeitplanEmpty">Keine Blöcke in dieser Gruppe.</p>}
    <button type="button" className="addBlock" onClick={()=>openAdd(group)}>Zeitblock hinzufügen</button>
   </section>})}
  {plans!=null&&plans.length>0&&<button type="button" className="overrideBtn"
   onClick={()=>setOverride({days:[],slots:(groups[0]?.slots?.length?groups[0].slots:DEFAULT_SLOTS),error:''})}>
   Abweichende Tage hinzufügen</button>}
  {override&&<div className="editorBackdrop" role="presentation" onClick={e=>e.target===e.currentTarget&&!busy&&setOverride(null)}>
   <div className="editorSheet" role="dialog" aria-modal="true" aria-label={override.create?'Zeitplan anlegen':'Abweichende Tage'}>
    <div className="editorHead"><h2>{override.create?'Zeitplan anlegen':'Abweichende Tage'}</h2>
     <button type="button" className="closeBtn" aria-label="Schließen" disabled={busy} onClick={()=>setOverride(null)}><CloseIcon/></button></div>
    <p className="editorMeta">{override.create
      ?'Tage wählen – die Blöcke kannst du danach anpassen.'
      :'Tage wählen. Die neue Gruppe startet als Kopie der ersten Gruppe, danach Blöcke anpassen.'}</p>
    {dayChips(override.days,day=>setOverride(o=>({...o,
      days:o.days.includes(day)?o.days.filter(d=>d!==day):DAYS.map(([k])=>k).filter(k=>k===day||o.days.includes(k))})),busy)}
    {override.error&&<p className="slotError" role="alert">{override.error}</p>}
    <div className="editorActions">
     <button type="button" className="slotCancel" disabled={busy} onClick={()=>setOverride(null)}>Abbrechen</button>
     <button type="button" className="slotSave" disabled={busy||!override.days.length} onClick={saveOverride}>{busy?'Speichert …':'Anlegen'}</button>
    </div>
   </div>
  </div>}
  {editor&&<div className="editorBackdrop" role="presentation" onClick={e=>e.target===e.currentTarget&&!busy&&setEditor(null)}>
   <div className="editorSheet" role="dialog" aria-modal="true" aria-label={editor.isNew?'Zeitblock hinzufügen':'Zeitblock bearbeiten'}>
    <div className="editorHead"><h2>{editor.isNew?'Zeitblock hinzufügen':'Zeitblock bearbeiten'}</h2>
     <button type="button" className="closeBtn" aria-label="Schließen" disabled={busy} onClick={()=>setEditor(null)}><CloseIcon/></button></div>
    <p className="editorMeta">{dayLabel(editor.group.days)} · gilt für die ganze Gruppe</p>
    <div className="editorRow"><label>Von<input type="time" lang="de-DE" className="slotTime" value={editor.start} disabled={busy}
      onChange={e=>setEditor(ed=>({...ed,start:e.target.value}))}/></label>
     <label>Bis<input type="time" lang="de-DE" className="slotTime" value={editor.stop} disabled={busy}
      onChange={e=>setEditor(ed=>({...ed,stop:e.target.value}))}/></label></div>
    <div className="editorRow"><span className="editorLabel">Temperatur</span>
     <div className="slotStepper">
      <button type="button" aria-label="Temperatur senken" disabled={busy} onClick={()=>setEditor(ed=>({...ed,target:clamp(ed.target-.5)}))}>−</button>
      <strong>{fmt(editor.target)}°</strong>
      <button type="button" aria-label="Temperatur erhöhen" disabled={busy} onClick={()=>setEditor(ed=>({...ed,target:clamp(ed.target+.5)}))}>+</button>
     </div></div>
    {editor.error&&<p className="slotError" role="alert">{editor.error}</p>}
    <div className="editorActions">
     {!editor.isNew&&<button type="button" className="slotDelete" disabled={busy} onClick={remove}>Löschen</button>}
     <button type="button" className="slotCancel" disabled={busy} onClick={()=>setEditor(null)}>Abbrechen</button>
     <button type="button" className="slotSave" disabled={busy||!/^\d{2}:\d{2}$/.test(editor.start)} onClick={save}>{busy?'Speichert …':'Speichern'}</button>
    </div>
   </div>
  </div>}
  {toast&&<div className="toast" role="status" aria-live="polite">{toast}</div>}
 </main>
}

const isoDay=d=>`${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,'0')}-${String(d.getDate()).padStart(2,'0')}`;
const addDays=(iso,n)=>{const d=new Date(`${iso}T12:00:00`);d.setDate(d.getDate()+n);return isoDay(d)};
const fmtDay=iso=>new Date(`${iso}T12:00:00`).toLocaleDateString('de-DE',{day:'2-digit',month:'2-digit',year:'numeric'});
const fmtHeatMin=m=>m==null?'–':m>=60?`${Math.floor(m/60)}:${String(m%60).padStart(2,'0')} Std.`:`${m} Min.`;

function HistoryChart({data,showHum,showHeat}){
 const [scrub,setScrub]=useState(null);const svgRef=useRef(null);
 const pts=(data.points||[]).filter(p=>p.current!=null);
 if(pts.length<2)return null;
 // Extra headroom above the plot (T) is reserved for the scrub time +
 // tooltip card, so hovering never covers the curves (tado-style).
 const W=360,H=492,L=36,R=352,T=92,B=438;
 const x=t=>L+(R-L)*t/1440;
 // Scales: half-degree bounds with small padding and a minimum span,
 // so a 22-23.5° day is not compressed into a 19-25° axis. Brief
 // outliers (a 1-minute Boost target) do not stretch the axis either:
 // bounds come from the 2nd/98th percentile, lines clamp to the plot.
 const temps=pts.flatMap(p=>[p.current,p.target]).filter(v=>v!=null).sort((a,b)=>a-b);
 const pct=q=>temps[Math.min(temps.length-1,Math.max(0,Math.floor(q*temps.length)))];
 let lo=Math.floor((pct(.02)-.3)*2)/2,hi=Math.ceil((pct(.98)+.3)*2)/2;
 if(hi-lo<3.5){const c=(lo+hi)/2;lo=Math.floor((c-1.75)*2)/2;hi=lo+3.5}
 const clampY=v=>Math.max(T,Math.min(B,v));
 const y=v=>clampY(B-(B-T)*(v-lo)/(hi-lo));
 const hums=pts.map(p=>p.humidity).filter(v=>v!=null);
 // Humidity gets a minimum 20-point span: 42-51% must not fill the
 // whole plot height and dwarf the temperature curve.
 let hLo=0,hHi=100;
 if(hums.length){const mn=Math.min(...hums),mx=Math.max(...hums);
  const span=Math.max(20,mx-mn+6),c=(mn+mx)/2;
  hLo=Math.max(0,Math.min(100-span,Math.floor(c-span/2)));hHi=hLo+span}
 const yh=v=>clampY(B-(B-T)*(v-hLo)/Math.max(1,hHi-hLo));
 // Path with breaks across data gaps (>90 min without a point) and
 // null values, instead of straight lines inventing values.
 const seriesPath=(key,yf)=>{const segs=[];let seg=[];
  for(const p of pts){if(p[key]==null||(seg.length&&p.t-seg[seg.length-1].t>90)){
    if(seg.length)segs.push(seg);seg=[]}
   if(p[key]!=null)seg.push(p)}
  if(seg.length)segs.push(seg);
  return segs.map(sg=>{const xy=sg.map(p=>[x(p.t),yf(p[key])]);
   if(xy.length<3)return 'M'+xy.map(q=>q.map(v=>v.toFixed(1)).join(',')).join(' L');
   let d=`M${xy[0][0].toFixed(1)},${xy[0][1].toFixed(1)}`;
   for(let i=0;i<xy.length-1;i++){const p0=xy[i-1]||xy[i],p1=xy[i],p2=xy[i+1],p3=xy[i+2]||p2;
    const c1=[p1[0]+(p2[0]-p0[0])/6,clampY(p1[1]+(p2[1]-p0[1])/6)];
    const c2=[p2[0]-(p3[0]-p1[0])/6,clampY(p2[1]-(p3[1]-p1[1])/6)];
    d+=` C${c1[0].toFixed(1)},${c1[1].toFixed(1)} ${c2[0].toFixed(1)},${c2[1].toFixed(1)} ${p2[0].toFixed(1)},${p2[1].toFixed(1)}`}
   return d}).join(' ')};
 const line=seriesPath('current',y);
 // Target as step line over target runs; runs shorter than 3 minutes
 // between equal neighbours (brief Boost/resume blips) are skipped so
 // they do not draw a weird vertical spike. Tooltip still shows the
 // real target at that time.
 const runs=[];pts.forEach((p,i)=>{if(p.target==null)return;
  const end=i+1<pts.length?pts[i+1].t:Math.min(1440,p.t+60);
  const last=runs[runs.length-1];
  if(last&&last.target===p.target&&last.to>=p.t)last.to=Math.max(last.to,end);
  else runs.push({from:p.t,to:end,target:p.target})});
 let step='';runs.forEach((r,i)=>{const prev=runs[i-1],next=runs[i+1];
  if(r.to-r.from<10&&prev&&next&&prev.target===next.target)return;
  step+=`${step?'L':'M'}${x(r.from).toFixed(1)},${y(r.target).toFixed(1)} L${x(r.to).toFixed(1)},${y(r.target).toFixed(1)} `});
 const humLine=seriesPath('humidity',yh);
 const mid=Math.round((lo+hi)/2*2)/2;
 // Scrub: hold/drag on the chart shows a crosshair with the values at
 // that time; releasing hides it again.
 const scrubTo=e=>{const r=svgRef.current?.getBoundingClientRect();if(!r)return;
  const scale=Math.min(r.width/W,r.height/H),ox=(r.width-W*scale)/2;
  const vx=(e.clientX-r.left-ox)/scale;
  const t=Math.max(0,Math.min(1440,(vx-L)/(R-L)*1440));
  let best=pts[0];for(const p of pts)if(Math.abs(p.t-t)<Math.abs(best.t-t))best=p;
  setScrub(best)};
 const carry=(key,t)=>{let v=null;for(const p of pts){if(p.t>t)break;if(p[key]!=null)v=p[key]}
  if(v==null){const n=pts.find(p=>p[key]!=null);v=n?n[key]:null}return v};
 const sp=scrub&&pts.includes(scrub)?scrub:null;
 const sTarget=sp?carry('target',sp.t):null,sHum=sp?carry('humidity',sp.t):null;
 const sHeat=sp?(data.heating||[]).some(h=>sp.t>=h.from&&sp.t<h.to):false;
 const sTime=sp?`${String(Math.floor(sp.t/60)).padStart(2,'0')}:${String(Math.round(sp.t%60)).padStart(2,'0')}`:'';
 const tipW=142,tipH=66,tipY=24;
 const tipX=sp?Math.max(L,Math.min(R-tipW,x(sp.t)-tipW/2)):0;
 return <svg ref={svgRef} className="histChart" viewBox={`0 0 ${W} ${H}`} role="img"
   onPointerDown={e=>{e.currentTarget.setPointerCapture?.(e.pointerId);scrubTo(e)}}
   onPointerMove={e=>{if(e.buttons>0)scrubTo(e)}}
   onPointerUp={()=>setScrub(null)} onPointerCancel={()=>setScrub(null)}
   aria-label={`Temperaturverlauf ${fmtDay(data.date)}: Durchschnitt ${fmt(data.stats?.avg_current)} Grad, Heizzeit ${fmtHeatMin(data.stats?.heating_minutes)}`}>
  {showHeat&&(data.heating||[]).map((h,i)=><rect key={i} x={x(h.from)} y={T} width={Math.max(1,x(h.to)-x(h.from))} height={B-T} className="heatShade"/>)}
  {[lo,mid,hi].map(v=><g key={v}><line x1={L} x2={R} y1={y(v)} y2={y(v)} className="histGrid"/>
   <text x={L-5} y={y(v)+4} className="histAxis" textAnchor="end">{fmt(v)}°</text></g>)}
  {showHum&&hums.length>1&&<><text x={L-5} y={yh(hHi)+22} className="histAxis hum" textAnchor="end">{hHi}%</text>
   <text x={L-5} y={yh(hLo)-8} className="histAxis hum" textAnchor="end">{hLo}%</text></>}
  {step&&<path d={step} className="histTarget"/>}
  <path d={line} className="histTemp"/>
  {showHum&&humLine&&<path d={humLine} className="histHum"/>}
  {[0,240,480,720,960,1200,1440].map(t=><text key={t} x={x(t)} y={B+20} className="histAxis"
    textAnchor={t===0?'start':t===1440?'end':'middle'}>{String(t/60).padStart(2,'0')}:00</text>)}
  {(data.schedule||[]).map((seg,i)=><g key={i}>
   <rect x={x(seg.from)} y={B+30} width={Math.max(1,x(seg.to)-x(seg.from)-2)} height={16} rx={8}
     fill={blockColor(seg.target)}/>
   {seg.to-seg.from>=150&&seg.target!=null&&<text x={(x(seg.from)+x(seg.to))/2} y={B+42}
     className="histSegLabel" textAnchor="middle" fill={blockFg(seg.target)}>{fmt(seg.target)}°</text>}
  </g>)}
  {sp&&<g className="scrub" aria-hidden="true">
   <line x1={x(sp.t)} x2={x(sp.t)} y1={tipY+tipH} y2={B} className="scrubLine"/>
   <circle cx={x(sp.t)} cy={y(sp.current)} r={5} className="scrubDot temp"/>
   {showHum&&sHum!=null&&<circle cx={x(sp.t)} cy={yh(sHum)} r={4.5} className="scrubDot hum"/>}
   <text x={x(sp.t)} y={16} className="scrubTime" textAnchor="middle">{sTime}</text>
   <g transform={`translate(${tipX},${tipY})`}>
    <rect width={tipW} height={tipH} rx={24} className="scrubTip"/>
    <text x={16} y={34} className="scrubBig">{fmt(sp.current)}°</text>
    <g className={sHeat?'scrubHeatIcon on':'scrubHeatIcon'} transform={`translate(${tipW-37},13) scale(.82)`}>
     <path d="M3 2c-3 4 3 6 0 10s3 6 0 10"/><path d="M11 2c-3 4 3 6 0 10s3 6 0 10"/><path d="M19 2c-3 4 3 6 0 10s3 6 0 10"/>
    </g>
    {showHum&&sHum!=null&&<><path className="scrubIcon" transform="translate(16,42) scale(.72)"
      d="M6 0c3.2 4.6 6 8.2 6 11.4A6 6 0 1 1 0 11.4C0 8.2 2.8 4.6 6 0Z"/>
     <text x={29} y={54} className="scrubRow">{fmtHum(sHum)}%</text></>}
    {sTarget!=null&&<g transform={`translate(${showHum&&sHum!=null?76:16},41)`}>
     <g transform="scale(.72)">
      <path className="scrubIconStroke" d="M5 1v9.2a4.6 4.6 0 1 0 4 0V1a2 2 0 1 0-4 0Z"/>
      <circle cx={7} cy={14.5} r={2.4} className="scrubIcon"/>
     </g>
     <text x={15} y={13} className="scrubRow">{fmt(sTarget)}°</text>
    </g>}
   </g>
  </g>}
 </svg>
}

function HistoryPage({room,onBack}){
 const today=isoDay(new Date());
 const [date,setDate]=useState(today),[data,setData]=useState(null),
  [error,setError]=useState(''),[loading,setLoading]=useState(true),
  [showHum,setShowHum]=useState(true),
  [showHeat,setShowHeat]=useState(true);
 // HA Recorder keeps ~10 days: step day by day, no calendar needed.
 const minDate=addDays(today,-10);
 const load=async d=>{setLoading(true);setError('');
  try{const tz=Intl.DateTimeFormat().resolvedOptions().timeZone||'Europe/Berlin';
   setData(await api(`api/rooms/${room.id}/history?date=${d}&tz=${encodeURIComponent(tz)}`))}
  catch{setData(null);setError('Verlauf konnte nicht geladen werden')}
  finally{setLoading(false)}};
 useEffect(()=>{load(date)},[room.id,date]);
 const hasData=data?.points?.some(p=>p.current!=null);
 return <main className="app historyPage">
  <header className="histHead">
   <h1>{room.name}</h1>
   <button type="button" className="closeBtn" aria-label="Verlauf schließen" onClick={onBack}><CloseIcon/></button>
  </header>
  <nav className="dateNav" aria-label="Tag wählen">
   <button type="button" className="dateNavBtn" aria-label="Vorheriger Tag"
     disabled={date<=minDate} onClick={()=>setDate(d=>addDays(d,-1))}><ChevronLeft/></button>
   <span className="dateLabel" aria-live="polite">{fmtDay(date)}</span>
   <button type="button" className="dateNavBtn" aria-label="Nächster Tag"
     disabled={date>=today} onClick={()=>setDate(d=>addDays(d,1))}><ChevronRight/></button>
  </nav>
  {error&&<p className="error" role="alert"><span>{error}</span>
   <button type="button" className="retryBtn" aria-label="Erneut versuchen" onClick={()=>load(date)}><RetryIcon/></button></p>}
  <section className="histStats" aria-label="Tageswerte">
   <div className="histStat"><small>Ø Temp.</small><strong>{fmt(data?.stats?.avg_current)}°</strong></div>
   <div className="histStat"><small>Ø Feuchte</small><strong>{data?.stats?.avg_humidity??'–'}%</strong></div>
   <div className="histStat"><small>Heizzeit</small><strong>{fmtHeatMin(data?.stats?.heating_minutes)}</strong></div>
  </section>
  <section className="histCard" aria-label="Verlaufsgrafik">
   <div className="histToggles">
    <ToggleButton label="Heizphasen anzeigen" icon={<HeatIcon/>} isIconOnly size="sm"
      isPressed={showHeat} onPressedChange={setShowHeat}/>
    <ToggleButton label="Luftfeuchtigkeit anzeigen" icon={<DropIcon/>} isIconOnly size="sm"
      isPressed={showHum} onPressedChange={setShowHum}/>
   </div>
   {loading&&<p className="loading">Verlauf wird geladen …</p>}
   {!loading&&data&&!hasData&&<div className="histEmpty">
     <strong>Keine Daten für diesen Tag</strong>
     <p>Home Assistant speichert den Verlauf etwa 10 Tage. Ältere Tage sind leer.</p></div>}
   {!loading&&hasData&&<HistoryChart data={data} showHum={showHum} showHeat={showHeat}/>}
   <div className="histLegend" aria-hidden="true">
    <span><i className="lgTemp"/>Temperatur</span>
    <span><i className="lgTarget"/>Ziel</span>
    {showHum&&<span><i className="lgHum"/>Luftfeuchte</span>}
    {showHeat&&<span><i className="lgHeat"/>Heizt</span>}
   </div>
  </section>
 </main>
}


const CACHE_KEY='climara-state-v1';
function readCache(){
 try{return parseCachedState(sessionStorage.getItem(CACHE_KEY))}catch{return null}
}
function App(){
 const [cached]=useState(readCache);
 const [rooms,setRooms]=useState(cached?.rooms||[]),[activeAction,setActiveAction]=useState(cached?.active_action??null),[boostUntil,setBoostUntil]=useState(cached?.boost_until??null),[nowTick,setNowTick]=useState(Date.now()),[selected,setSelected]=useState(null),[scheduleOpen,setScheduleOpen]=useState(false),[historyOpen,setHistoryOpen]=useState(false),[awayTemp,setAwayTemp]=useState(cached?.away_temperature??20),[error,setError]=useState(''),[busy,setBusy]=useState(false),[loaded,setLoaded]=useState(!!cached),[toast,setToast]=useState('');const toastTimer=useRef(null);const tempTimers=useRef({});
 const failCount=useRef(0),lastActionRef=useRef(0),localTargetsRef=useRef({}),pendingStateRef=useRef(null),pendingTimerRef=useRef(null);
 const sseHealthyRef=useRef(false),liveRef=useRef(true),lastPollRef=useRef(0);
 // Live push first: the backend streams the rooms payload over SSE
 // (external changes land in ~a debounce). Polling is the fallback --
 // 5 s while SSE or the HA websocket is unhealthy, 60 s safety
 // revalidation when healthy, immediate reload on visibility/focus/
 // online. Transient failures retry silently with backoff; last good
 // data stays on screen and the error banner only appears after 3
 // consecutive failed loads. Repeat opens paint the session-storage
 // snapshot instantly and revalidate behind it.
 const applyState=(d,force=false)=>{
  if(!d||!Array.isArray(d.rooms))return false;
  // A push/fetch landing right after a local tap may predate it:
  // defer it briefly instead of painting over the optimistic state.
  if(!force&&Date.now()-lastActionRef.current<600){
   pendingStateRef.current=d;
   clearTimeout(pendingTimerRef.current);
   pendingTimerRef.current=setTimeout(()=>{const p=pendingStateRef.current;pendingStateRef.current=null;if(p)applyState(p,true)},700);
   return false}
  if(d.live!=null)liveRef.current=d.live!==false;
  localTargetsRef.current=pruneLocalTargets(localTargetsRef.current,d.rooms);
  setRooms(guardRooms(d.rooms,localTargetsRef.current));
  setActiveAction(d.active_action??null);setBoostUntil(d.boost_until??null);
  if(d.away_temperature!=null)setAwayTemp(d.away_temperature);
  failCount.current=0;setError('');setLoaded(true);
  try{sessionStorage.setItem(CACHE_KEY,JSON.stringify({at:Date.now(),rooms:d.rooms,
   active_action:d.active_action??null,boost_until:d.boost_until??null,
   away_temperature:d.away_temperature??null}))}catch{}
  return true};
 const applyStateRef=useRef(applyState);applyStateRef.current=applyState;
 const load=async()=>{lastPollRef.current=Date.now();
  for(let attempt=0;attempt<3;attempt++){try{const d=await api('api/rooms');applyState(d);return}catch(e){if(attempt<2)await new Promise(r=>setTimeout(r,1000*(attempt+1)))}}
  failCount.current+=1;if(failCount.current>=3)setError('Verbindung zur Heizung fehlgeschlagen');setLoaded(true)};
 const loadRef=useRef(load);loadRef.current=load;
 useEffect(()=>{loadRef.current();
  let events=null;
  try{
   events=new EventSource('api/events');
   events.addEventListener('state',e=>{sseHealthyRef.current=true;
    try{applyStateRef.current(JSON.parse(e.data))}catch{}});
   events.addEventListener('health',e=>{
    try{liveRef.current=JSON.parse(e.data).live!==false}catch{}});
   events.onopen=()=>{sseHealthyRef.current=true};
   events.onerror=()=>{sseHealthyRef.current=false};
  }catch{sseHealthyRef.current=false}
  const t=setInterval(()=>{
   if(pollDue({hidden:document.hidden,sseHealthy:sseHealthyRef.current,
     live:liveRef.current,now:Date.now(),lastPollAt:lastPollRef.current}))
    loadRef.current()},1000);
  const wake=()=>{if(!document.hidden)loadRef.current()};
  document.addEventListener('visibilitychange',wake);window.addEventListener('focus',wake);window.addEventListener('online',wake);
  return()=>{clearInterval(t);events?.close();clearTimeout(pendingTimerRef.current);
   document.removeEventListener('visibilitychange',wake);window.removeEventListener('focus',wake);window.removeEventListener('online',wake)}},[]);
 useEffect(()=>{if(activeAction!=='boost'||!boostUntil)return;setNowTick(Date.now());const t=setInterval(()=>setNowTick(Date.now()),1000);const done=setTimeout(()=>loadRef.current(),Math.max(0,boostUntil*1000-Date.now())+600);return()=>{clearInterval(t);clearTimeout(done)}},[activeAction,boostUntil]);
 const room=useMemo(()=>rooms.find(r=>r.id===selected),[rooms,selected]);
 const markLocal=(targets)=>{const at=Date.now();lastActionRef.current=at;
  for(const [id,target] of Object.entries(targets))localTargetsRef.current[id]={target,at}};
 const setTemp=(r,v)=>{v=clamp(v);markLocal({[r.id]:v});
  setRooms(rs=>rs.map(x=>x.id===r.id?{...x,target:v}:x));clearTimeout(tempTimers.current[r.id]);
  tempTimers.current[r.id]=setTimeout(async()=>{try{const d=await api(`api/rooms/${r.id}/temperature`,{method:'POST',body:JSON.stringify({temperature:v})});
   if(d.rooms)applyState(d,true)}
   catch{delete localTargetsRef.current[r.id];setError('Temperatur konnte nicht gesetzt werden');load()}},350)};
 const showToast=msg=>{setToast(msg);clearTimeout(toastTimer.current);toastTimer.current=setTimeout(()=>setToast(''),3000)};
 const runAction=async(a)=>{if(!['resume','away','boost'].includes(a)||busy||activeAction===a)return;
  const prev=activeAction,prevUntil=boostUntil;
  // Optimistic targets for every room, guarded against stale pushes
  // until HA confirms them (see guardRooms).
  const predicted={};
  for(const r of rooms){
   if(a==='away')predicted[r.id]=awayTemp;
   else if(a==='boost')predicted[r.id]=Math.min(26,Math.max(r.target??21,23));
   else if(r.schedule?.enabled&&r.schedule.current_target!=null)predicted[r.id]=r.schedule.current_target;}
  markLocal(predicted);
  setRooms(rs=>rs.map(x=>predicted[x.id]!=null?{...x,target:predicted[x.id]}:x));
  setActiveAction(a==='resume'?null:a);setBoostUntil(a==='boost'?Date.now()/1000+3600:null);setNowTick(Date.now());setBusy(true);setError('');
  try{const d=await api('api/action',{method:'POST',body:JSON.stringify({action:a})});
   if(d.rooms)applyState(d,true);else{setActiveAction(d.active_action??null);setBoostUntil(d.boost_until??null)}
   if(d.failed?.length)setError(`Nicht erreicht: ${d.failed.map(r=>r.name).join(', ')}`);
   else if(a==='resume'){if(d.skipped?.length)setError(`Kein Zeitplan für ${d.skipped.map(r=>r.name).join(', ')} – unverändert`);
    else showToast('Zeitplan fortgesetzt')}}
  catch(e){let d=null;try{d=JSON.parse(e.message)}catch{}
   if(d?.rooms)applyState(d,true);else{setActiveAction(prev);setBoostUntil(prevUntil);load()}
   setError(d?.failed?.length?`Nicht erreicht: ${d.failed.map(r=>r.name).join(', ')}`:'Aktion konnte nicht ausgeführt werden')}
  finally{setBusy(false)}};
 // Actions, not modes, shown contextually (tado-style): resume is
 // only enabled when there is something to resume from — Away/Boost
 // running or a room target differing from its current schedule
 // slot. When everything already follows the schedule it is dimmed
 // and not tappable. Away/Boost are disabled while they run (Aktiv).
 const hasOverride=rooms.some(r=>r.schedule?.enabled&&r.schedule.current_target!=null&&r.target!=null&&Math.abs(r.target-r.schedule.current_target)>=0.05);
 const canResume=!!activeAction||hasOverride;
 const actions=()=>{
  const boostDesc=activeAction==='boost'&&boostUntil?fmtCountdown(boostUntil):'1 Std.';
  const opts=[['resume','Zeitplan','Fortsetzen'],['away','Abwesend',`${fmt(awayTemp)}°`],['boost','Boost',boostDesc]];
  return <section className="actionSection" aria-label="Aktionen">
   <p className="sectionLabel" id="actions-label">Aktionen · Alle Räume</p>
   <div className="actionCards" role="group" aria-labelledby="actions-label">
   {opts.map(([a,l,d])=>{const active=activeAction===a;const dimmed=a==='resume'&&!canResume;return <button key={a} type="button" className={`${active?'actionCard selected':'actionCard'}${dimmed?' dimmed':''}`} aria-label={a==='resume'?'Zeitplan fortsetzen':undefined} aria-pressed={a==='resume'?undefined:active} disabled={busy||active||dimmed} onClick={()=>runAction(a)}>
     <ActionIcon action={a}/><span className="actionText"><strong>{l}</strong><small>{d}</small>
     {active&&<span className="actionActive">Aktiv</span>}</span></button>})}
   </div>
  </section>};
 const saveAwayTemp=async v=>{v=clamp(v);setAwayTemp(v);
  if(activeAction==='away'){markLocal(Object.fromEntries(rooms.map(r=>[r.id,v])));
   setRooms(rs=>rs.map(x=>({...x,target:v})))}
  try{const d=await api('api/settings/away-temperature',{method:'POST',body:JSON.stringify({temperature:v})});
   if(d.rooms)applyState(d,true);else if(d.away_temperature!=null)setAwayTemp(d.away_temperature);
   if(d.failed?.length)setError(`Nicht erreicht: ${d.failed.map(r=>r.name).join(', ')}`)}
  catch{setError('Abwesend-Temperatur konnte nicht gespeichert werden');load()}};
 if(room&&historyOpen)return <HistoryPage room={room} onBack={()=>setHistoryOpen(false)}/>;
 if(room&&scheduleOpen)return <SchedulePage room={room} awayTemp={awayTemp} onAwayTemp={saveAwayTemp} onBack={()=>setScheduleOpen(false)} onChanged={load}/>;
 if(room){const pal=palette(room);return <main className="app detail" style={{background:pal.bg,color:'#fff'}}>
  <header className="detailHead"><div className="headLeft"><button type="button" className="backBtn" aria-label="Zurück zur Übersicht" onClick={()=>setSelected(null)}><BackIcon/></button><h1>{room.name}</h1></div>
   <div className="headActions"><button type="button" className="calBtn" aria-label="Verlauf öffnen" onClick={()=>setHistoryOpen(true)}><ChartIcon/></button><button type="button" className="calBtn" aria-label="Zeitplan öffnen" onClick={()=>setScheduleOpen(true)}><CalendarIcon/></button></div></header>
  <div className="pills"><span className="pill">Ist {fmt(room.current)}°</span><HumPill r={room} className="pill"/></div>
  <ArcDial value={room.target??21} current={room.current} onChange={v=>setTemp(room,v)}/>
  <NextChange room={room} onOpen={()=>setScheduleOpen(true)} onResume={v=>setTemp(room,v)}/>
  {actions()}
  {error&&<p className="error">{error}</p>}
  {toast&&<div className="toast" role="status" aria-live="polite">{toast}</div>}
 </main>}
 return <main className="app">
  <header className="top"><h1>{greeting()}</h1></header>
  {error&&<p className="error" role="alert"><span>{error}</span><button type="button" className="retryBtn" aria-label="Erneut versuchen" onClick={load}><RetryIcon/></button></p>}
  {actions()}
  <section className="roomsSection" aria-label="Räume">
   <p className="sectionLabel" id="rooms-label">Räume</p>
   <div className="grid" role="group" aria-labelledby="rooms-label">{rooms.map(r=><RoomCard key={r.id} r={r} onOpen={()=>{setHistoryOpen(false);setScheduleOpen(false);setSelected(r.id)}}/>)}</div>
  </section>
  {toast&&<div className="toast" role="status" aria-live="polite">{toast}</div>}
  {!loaded&&<p className="loading">Räume werden geladen …</p>}{loaded&&!rooms.length&&!error&&<p className="loading">Keine Thermostate gefunden. Prüfe, ob climate-Entitäten in Home Assistant vorhanden sind.</p>}
 </main>
}
createRoot(document.getElementById('root')).render(<div className="climaraTheme"><App/></div>);
