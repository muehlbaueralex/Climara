import React,{useEffect,useMemo,useRef,useState} from 'react';
import {createRoot} from 'react-dom/client';
import './styles.css';
import {ROOM_IMAGES} from './rooms.js';
import {DIAL,clampTemp,angleOf,pointOnArc,tempFromPoint,arcDash,trackDash} from './dial.js';
import {Theme,defineTheme} from '@astryxdesign/core/theme';
import {Card} from '@astryxdesign/core/Card';
import {Button} from '@astryxdesign/core/Button';
const climaraTheme=defineTheme({name:'climara',tokens:{'--color-accent':['#c2410c','#fb923c'],'--radius-container':'24px'}});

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
const reached=r=>r.current!=null&&r.target!=null&&r.current>=r.target;
const heatingActive=r=>r.state==='heat'&&!reached(r);
async function api(path,opts){const r=await fetch(path,{headers:{'Content-Type':'application/json'},...opts});if(!r.ok)throw new Error(await r.text());return r.json()}

const Icon=({d,label})=><svg className="icon" viewBox="0 0 24 24" role="img" aria-label={label}><path d={d}/></svg>;
const DropIcon=()=><Icon label="Luftfeuchtigkeit" d="M12 3c3.5 4.2 6 7.6 6 11a6 6 0 1 1-12 0c0-3.4 2.5-6.8 6-11z"/>;
const FlameIcon=()=><Icon label="Heizt" d="M12 2c1 4-4 6-4 10a4.5 4.5 0 0 0 9 0c0-2-1-3.5-2-5-.3 1.2-1 2-2 2.5C13.5 6.5 13 4 12 2z"/>;
const CalendarIcon=()=><svg className="calIcon" viewBox="0 0 24 24" aria-hidden="true"><path d="M5 5h14a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V7a2 2 0 0 1 2-2zM3 10h18M8 3v4M16 3v4" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round"/></svg>;
const ModeIcon=({mode})=>{
 const paths={home:'M4 11 12 4l8 7v9h-5v-6H9v6H4z',away:'M20 13A8.5 8.5 0 1 1 11 4a7 7 0 0 0 9 9z',boost:'M13 2 5 13h5l-1 9 8-11h-5z'};
 return <svg className="modeIcon" viewBox="0 0 24 24" aria-hidden="true"><path d={paths[mode]} fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinejoin="round" strokeLinecap="round"/></svg>};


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

function RoomCard({r,onOpen}){
 const pal=palette(r);const heating=heatingActive(r);const done=reached(r);
 return <Card className="card" padding={0} role="button" tabIndex={0} aria-label={`${r.name} öffnen, aktuell ${fmt(r.current)} Grad, Ziel ${fmt(r.target)} Grad`} onClick={onOpen} onKeyDown={e=>{if((e.key==='Enter'||e.key===' ')&&e.target===e.currentTarget){e.preventDefault();onOpen()}}} style={{background:pal.bg,color:pal.fg}}>
  <div className="cardTopRow"><span className="humPill" style={{background:pal.soft}}><DropIcon/>{fmtHum(r.humidity)}%</span><span className="cardChevron" aria-hidden="true">›</span></div>
  <div className="cardMain"><strong className="bigTemp">{fmt(r.current)}°</strong>
   <h2 title={r.name}>{r.name}</h2>
   <p className="statusLine">{done?`Ziel ${fmt(r.target)}° erreicht`:heating?`Heizt auf ${fmt(r.target)}°`:`Eingestellt auf ${fmt(r.target)}°`}</p></div>
 </Card>
}

function ArcDial({value,current,onChange}){
 const ref=useRef();const CX=140,CY=140,R=112;
 const handle=pointOnArc(value,CX,CY,R);
 const cur=current==null?null:pointOnArc(current,CX,CY,R);
 const done=current!=null&&current>=value;
 const set=e=>{const r=ref.current.getBoundingClientRect();onChange(tempFromPoint((e.clientX-r.left)/r.width*280,(e.clientY-r.top)/r.height*280,CX,CY))};
 // Smooth continuous gradient along the arc (blue low -> teal -> green ->
 // yellow -> orange high), diagonal user-space gradient from arc start
 // (bottom-left) to arc end (top-right). One stroked circle with round caps
 // and dash length exactly start->handle, so caps align with track/handle.
 return <div className="arcWrap">
  <div ref={ref} className="arcDial" role="slider" aria-label={`Zieltemperatur, aktuell ${fmt(current)} Grad${done?', Ziel erreicht':''}`} aria-valuemin={16} aria-valuemax={26} aria-valuenow={value} tabIndex={0}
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
  <div className="arcCenter"><span>{done?'EINGESTELLT AUF':'HEIZEN AUF'}</span><strong>{fmt(value)}°</strong></div>
  </div>
  <p className="arcStatus">{current==null?'':done?`Aktuell ${fmt(current)}° · Ziel erreicht`:`Aktuell ${fmt(current)}°`}</p>
 </div>
}

function Zeitplan({room,onSaved}){
 const sc=room.schedule;
 const [editing,setEditing]=useState(null),[draftStart,setDraftStart]=useState(''),[draftTarget,setDraftTarget]=useState(21),[busy,setBusy]=useState(false),[slotError,setSlotError]=useState('');
 if(!sc)return <section className="zeitplan empty" aria-label="Zeitplan">
   <p className="modeLabel">Zeitplan</p>
   <p className="zeitplanEmpty">Kein Zeitplan für diesen Raum gefunden. Scheduler-Card-Pläne erscheinen hier automatisch, sobald sie dieses Thermostat steuern.</p>
  </section>;
 const when=sc.next_trigger?new Date(sc.next_trigger):null;
 const whenText=when&&!isNaN(when)?when.toLocaleString('de-DE',{weekday:'short',hour:'2-digit',minute:'2-digit'}):sc.next_time;
 const slots=sc.slots?.length?sc.slots:null;
 const editable=s=>!!sc.schedule_id&&s.target!=null&&/^\d{2}:\d{2}$/.test(s.start||'');
 const openEditor=s=>{setEditing(s.index);setDraftStart(s.start);setDraftTarget(s.target);setSlotError('')};
 const save=async()=>{if(busy||editing==null)return;setBusy(true);setSlotError('');
  try{await api(`api/rooms/${room.id}/schedule/slot`,{method:'POST',body:JSON.stringify({index:editing,start:draftStart,target:draftTarget})});
   setEditing(null);await onSaved()}
  catch(e){let msg='Zeitplan konnte nicht gespeichert werden';
   try{const d=JSON.parse(e.message);if(d.detail)msg=`Nicht gespeichert: ${typeof d.detail==='string'?d.detail:JSON.stringify(d.detail)}`}catch{}
   setSlotError(msg)}
  finally{setBusy(false)}};
 const chipClass=i=>i===sc.current_slot?'slotChip current':i===sc.next_slot?'slotChip next':'slotChip';
 return <section className="zeitplan" aria-label="Zeitplan">
  <div className="zeitplanHead"><p className="modeLabel">Zeitplan</p>
   <span className={sc.enabled?'zeitplanState on':'zeitplanState'}>{sc.enabled?'Aktiv':'Aus'}</span></div>
  <p className="zeitplanNext">{sc.enabled&&whenText
    ?<>Nächste Änderung <strong>{whenText} Uhr</strong>{sc.next_target!=null&&<> → <strong>{fmt(sc.next_target)}°</strong></>}</>
    :sc.enabled?<>Plan läuft</>:<>Plan ist deaktiviert</>}</p>
  <p className="zeitplanName">{sc.name}</p>
  {slots
   ?<div className="slotChips">{slots.map(s=>{const label=`${s.start}${s.stop?`–${s.stop}`:''}${s.target!=null?` · ${fmt(s.target)}°`:''}`;
     return editable(s)
      ?<button key={s.index} type="button" className={`${chipClass(s.index)} editable${editing===s.index?' selected':''}`}
        aria-label={`Zeitfenster ${label} bearbeiten`} aria-expanded={editing===s.index} onClick={()=>editing===s.index?setEditing(null):openEditor(s)}>{label}</button>
      :<span key={s.index} className={chipClass(s.index)}>{label}</span>})}</div>
   :sc.timeslots?.length>0&&<div className="slotChips">{sc.timeslots.map((t,i)=>
     <span key={i} className={chipClass(i)}>{fmtSlot(t)}</span>)}</div>}
  {slots?.some(editable)&&editing==null&&<p className="slotHint">Zeitfenster antippen zum Bearbeiten</p>}
  {editing!=null&&<div className="slotEditor" role="group" aria-label="Zeitfenster bearbeiten">
   <input type="time" lang="de-DE" className="slotTime" aria-label="Startzeit" value={draftStart} disabled={busy}
    onChange={e=>setDraftStart(e.target.value)}/>
   <div className="slotStepper">
    <button type="button" aria-label="Zieltemperatur senken" disabled={busy} onClick={()=>setDraftTarget(clamp(draftTarget-.5))}>−</button>
    <strong>{fmt(draftTarget)}°</strong>
    <button type="button" aria-label="Zieltemperatur erhöhen" disabled={busy} onClick={()=>setDraftTarget(clamp(draftTarget+.5))}>+</button>
   </div>
   <button type="button" className="slotSave" disabled={busy||!/^\d{2}:\d{2}$/.test(draftStart)} onClick={save}>{busy?'Speichert …':'Speichern'}</button>
   <button type="button" className="slotCancel" disabled={busy} onClick={()=>{setEditing(null);setSlotError('')}}>Abbrechen</button>
  </div>}
  {slotError&&<p className="slotError" role="alert">{slotError}</p>}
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

function SchedulePage({room,awayTemp,onAwayTemp,onBack,onChanged}){
 const [plans,setPlans]=useState(null),[error,setError]=useState(''),[editor,setEditor]=useState(null),[busy,setBusy]=useState(false);
 const loadPlans=async()=>{try{const d=await api(`api/rooms/${room.id}/schedule`);setPlans(d.plans||[]);setError('')}catch{setPlans([]);setError('Zeitplan konnte nicht geladen werden')}};
 useEffect(()=>{loadPlans()},[room.id]);
 const today=DAYS[(new Date().getDay()+6)%7][0];
 const openEdit=(plan,slot,dayLabel)=>setEditor({plan,slot,dayLabel,start:slot.start,stop:slot.stop||'',target:slot.target??21,isNew:false,error:''});
 const openAdd=(plan,dayLabel)=>setEditor({plan,slot:null,dayLabel,start:'12:00',stop:'18:00',target:22,isNew:true,error:''});
 const fail=e=>{let msg='Speichern fehlgeschlagen';try{const d=JSON.parse(e.message);if(d.detail)msg=`Nicht gespeichert: ${typeof d.detail==='string'?d.detail:JSON.stringify(d.detail)}`}catch{}return msg};
 const save=async()=>{if(!editor||busy)return;setBusy(true);
  try{
   if(editor.isNew)await api(`api/rooms/${room.id}/schedule/block`,{method:'POST',body:JSON.stringify({schedule_id:editor.plan.schedule_id,start:editor.start,stop:editor.stop||null,target:editor.target})});
   else await api(`api/rooms/${room.id}/schedule/slot`,{method:'POST',body:JSON.stringify({schedule_id:editor.plan.schedule_id,index:editor.slot.index,start:editor.start,stop:editor.stop||null,target:editor.target})});
   setEditor(null);await loadPlans();onChanged()}
  catch(e){setEditor(ed=>({...ed,error:fail(e)}))}
  finally{setBusy(false)}};
 const remove=async()=>{if(!editor||editor.isNew||busy)return;setBusy(true);
  try{await api(`api/rooms/${room.id}/schedule/block?index=${editor.slot.index}&schedule_id=${encodeURIComponent(editor.plan.schedule_id)}`,{method:'DELETE'});
   setEditor(null);await loadPlans();onChanged()}
  catch(e){setEditor(ed=>({...ed,error:fail(e)}))}
  finally{setBusy(false)}};
 return <main className="app schedulePage">
  <header className="detailHead"><button className="closeBtn" aria-label="Zurück zum Raum" onClick={onBack}>‹</button>
   <h1>{room.name}</h1><span aria-hidden="true"/></header>
  <p className="scheduleTitle">Zeitplan</p>
  <section className="awayCard" aria-label="Abwesend-Temperatur">
   <div><strong>Abwesend-Temperatur</strong><small>Zieltemperatur im Modus Abwesend</small></div>
   <div className="slotStepper awayStepper">
    <button type="button" aria-label="Abwesend-Temperatur senken" onClick={()=>onAwayTemp(clamp(awayTemp-.5))}>−</button>
    <strong>{fmt(awayTemp)}°</strong>
    <button type="button" aria-label="Abwesend-Temperatur erhöhen" onClick={()=>onAwayTemp(clamp(awayTemp+.5))}>+</button>
   </div>
  </section>
  {error&&<p className="error" role="alert">{error}</p>}
  {plans==null&&<p className="loading">Zeitplan wird geladen …</p>}
  {plans!=null&&plans.length===0&&<section className="dayCard"><p className="zeitplanEmpty">Kein Zeitplan für diesen Raum gefunden. Scheduler-Card-Pläne erscheinen hier automatisch, sobald sie dieses Thermostat steuern.</p></section>}
  {plans!=null&&plans.length>0&&DAYS.map(([day,label])=>{
   const segs=daySegments(plans,day);
   const dayPlans=plans.filter(pl=>{const wd=pl.weekdays?.length?pl.weekdays:['daily'];return wd.includes('daily')||wd.includes(day)});
   return <section key={day} className={`dayCard${day===today?' today':''}`} aria-label={`Zeitplan ${label}`}>
    <div className="dayHead"><h2>{label}</h2>{day===today&&<span className="todayBadge">Heute</span>}</div>
    {segs.length>0
     ?<><div className="timeline" role="group" aria-label={`Zeitblöcke ${label}`}>
       {segs.map((seg,i)=>{const w=(seg.to-seg.from)/1440*100;
        return <button key={i} type="button" className="timeBlock" style={{left:`${seg.from/1440*100}%`,width:`calc(${w}% - 3px)`,background:blockColor(seg.target),color:blockFg(seg.target)}}
         aria-label={`Zeitblock ${seg.slot.start} bis ${seg.slot.stop||''}, ${fmt(seg.target)} Grad, bearbeiten`}
         onClick={()=>openEdit(seg.plan,seg.slot,label)}>{w>11&&<span>{fmt(seg.target)}°</span>}</button>})}
      </div>
      <div className="timelineScale" aria-hidden="true"><span>0:00</span><span>8:00</span><span>16:00</span><span>24:00</span></div></>
     :<p className="zeitplanEmpty">Kein Plan für diesen Tag.</p>}
    {dayPlans.length>0
     ?<button type="button" className="addBlock" onClick={()=>openAdd(dayPlans[0],label)}>Zeitblock hinzufügen</button>
     :<p className="slotHint">Neuen Plan zuerst in der Scheduler Card anlegen, dann hier Blöcke bearbeiten.</p>}
   </section>})}
  {editor&&<div className="editorBackdrop" role="presentation" onClick={e=>e.target===e.currentTarget&&!busy&&setEditor(null)}>
   <div className="editorSheet" role="dialog" aria-modal="true" aria-label={editor.isNew?'Zeitblock hinzufügen':'Zeitblock bearbeiten'}>
    <h2>{editor.isNew?'Zeitblock hinzufügen':'Zeitblock bearbeiten'}</h2>
    <p className="editorMeta">{editor.dayLabel} · {editor.plan.name}</p>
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
 </main>
}

function App(){
 const [rooms,setRooms]=useState([]),[mode,setMode]=useState('home'),[boostUntil,setBoostUntil]=useState(null),[nowTick,setNowTick]=useState(Date.now()),[selected,setSelected]=useState(null),[scheduleOpen,setScheduleOpen]=useState(false),[awayTemp,setAwayTemp]=useState(20),[error,setError]=useState(''),[busy,setBusy]=useState(false),[loaded,setLoaded]=useState(false);const tempTimers=useRef({});
 const load=async()=>{try{const d=await api('api/rooms');setRooms(d.rooms);setMode(d.mode);setBoostUntil(d.boost_until??null);if(d.away_temperature!=null)setAwayTemp(d.away_temperature);setError('')}catch(e){setError('Verbindung zur Heizung fehlgeschlagen')}finally{setLoaded(true)}};
 useEffect(()=>{load();const t=setInterval(load,15000);return()=>clearInterval(t)},[]);
 useEffect(()=>{if(mode!=='boost'||!boostUntil)return;setNowTick(Date.now());const t=setInterval(()=>setNowTick(Date.now()),1000);const done=setTimeout(load,Math.max(0,boostUntil*1000-Date.now())+600);return()=>{clearInterval(t);clearTimeout(done)}},[mode,boostUntil]);
 const room=useMemo(()=>rooms.find(r=>r.id===selected),[rooms,selected]);
 const setTemp=(r,v)=>{v=clamp(v);setRooms(rs=>rs.map(x=>x.id===r.id?{...x,target:v}:x));clearTimeout(tempTimers.current[r.id]);tempTimers.current[r.id]=setTimeout(async()=>{try{await api(`api/rooms/${r.id}/temperature`,{method:'POST',body:JSON.stringify({temperature:v})})}catch{setError('Temperatur konnte nicht gesetzt werden');load()}},350)};
 const setModeApi=async(m)=>{if(!['home','away','boost'].includes(m)||busy)return;const prev=mode,prevUntil=boostUntil;setMode(m);setBoostUntil(m==='boost'?Date.now()/1000+3600:null);setNowTick(Date.now());setBusy(true);setError('');
  try{const d=await api('api/mode',{method:'POST',body:JSON.stringify({mode:m})});setMode(d.mode||m);setBoostUntil(d.boost_until??null);await load()}
  catch{setMode(prev);setBoostUntil(prevUntil);setError('Modus konnte nicht gesetzt werden')}finally{setBusy(false)}};
 const modes=()=>{
  const boostLabel=mode==='boost'&&boostUntil?`Boost ${fmtCountdown(boostUntil)}`:'Boost';const opts=[['home','Zuhause','Zeitplan läuft'],['away','Abwesend',`Auf ${fmt(awayTemp)}° absenken`],['boost',boostLabel,mode==='boost'?'Danach Zuhause':'1 Std. aufheizen']];
  return <section className="modeSection" aria-label="Modus">
   <p className="modeLabel" id="mode-label">Modus</p>
   <div className="modeActions" role="group" aria-labelledby="mode-label">
   {opts.map(([m,l,d])=>{const active=mode===m;return <button key={m} type="button" className={active?'modeAction selected':'modeAction'} aria-pressed={active} disabled={busy||active} onClick={()=>setModeApi(m)}>
     <ModeIcon mode={m}/><span className="modeText"><strong>{l}</strong><small>{d}</small>
     {active&&<span className="modeActive">Aktiv</span>}</span></button>})}
   </div>
  </section>};
 const saveAwayTemp=async v=>{v=clamp(v);setAwayTemp(v);try{const d=await api('api/settings/away-temperature',{method:'POST',body:JSON.stringify({temperature:v})});if(d.away_temperature!=null)setAwayTemp(d.away_temperature);load()}catch{setError('Abwesend-Temperatur konnte nicht gespeichert werden');load()}};
 if(room&&scheduleOpen)return <SchedulePage room={room} awayTemp={awayTemp} onAwayTemp={saveAwayTemp} onBack={()=>setScheduleOpen(false)} onChanged={load}/>;
 if(room){const pal=palette(room);return <main className="app detail" style={{background:pal.bg,color:'#fff'}}>
  <header className="detailHead"><button className="closeBtn" aria-label="Zurück" onClick={()=>setSelected(null)}>×</button>
   <h1>{room.name}</h1><button className="calBtn" aria-label="Zeitplan öffnen" onClick={()=>setScheduleOpen(true)}><CalendarIcon/></button></header>
  <div className="pills"><span className="pill">Ist {fmt(room.current)}°</span><span className="pill"><DropIcon/>{fmtHum(room.humidity)}%</span></div>
  <ArcDial value={room.target??21} current={room.current} onChange={v=>setTemp(room,v)}/>
  <Zeitplan room={room} onSaved={load}/>
  {modes()}
  {error&&<p className="error">{error}</p>}
 </main>}
 return <main className="app">
  <header className="top"><h1>{greeting()}</h1></header>
  {modes()}
  {error&&<p className="error" role="alert">{error} <button type="button" className="retryBtn" onClick={load}>Erneut versuchen</button></p>}
  <section className="grid">{rooms.map(r=><RoomCard key={r.id} r={r} onOpen={()=>setSelected(r.id)}/>)}</section>
  {!loaded&&<p className="loading">Räume werden geladen …</p>}{loaded&&!rooms.length&&!error&&<p className="loading">Keine Thermostate gefunden. Prüfe, ob climate-Entitäten in Home Assistant vorhanden sind.</p>}
 </main>
}
createRoot(document.getElementById('root')).render(<Theme theme={climaraTheme} mode="dark"><App/></Theme>);
