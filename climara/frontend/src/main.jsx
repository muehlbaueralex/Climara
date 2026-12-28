import React,{useEffect,useMemo,useRef,useState} from 'react';
import {createRoot} from 'react-dom/client';
import './styles.css';
import {ROOM_IMAGES} from './rooms.js';
import {DIAL,clampTemp,angleOf,pointOnArc,tempFromPoint,arcDash,trackDash} from './dial.js';
import {Theme,defineTheme} from '@astryxdesign/core/theme';
import {Card} from '@astryxdesign/core/Card';
import {Button} from '@astryxdesign/core/Button';
import {SegmentedControl,SegmentedControlItem} from '@astryxdesign/core/SegmentedControl';
const climaraTheme=defineTheme({name:'climara',tokens:{'--color-accent':['#c2410c','#fb923c'],'--radius-container':'24px'}});

const fmt=v=>v==null?'–':Number(v).toFixed(1).replace('.',',');
const clamp=clampTemp;
async function api(path,opts){const r=await fetch(path,{headers:{'Content-Type':'application/json'},...opts});if(!r.ok)throw new Error(await r.text());return r.json()}

const Icon=({d,label})=><svg className="icon" viewBox="0 0 24 24" role="img" aria-label={label}><path d={d}/></svg>;
const DropIcon=()=><Icon label="Luftfeuchtigkeit" d="M12 3c3.5 4.2 6 7.6 6 11a6 6 0 1 1-12 0c0-3.4 2.5-6.8 6-11z"/>;
const FlameIcon=()=><Icon label="Heizt" d="M12 2c1 4-4 6-4 10a4.5 4.5 0 0 0 9 0c0-2-1-3.5-2-5-.3 1.2-1 2-2 2.5C13.5 6.5 13 4 12 2z"/>;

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

function RoomCard({r,onOpen,onTemp}){
 const heating=r.state==='heat';
 return <Card className="card" padding={0} onClick={onOpen}>
  <div className="cardTop">
   <h2 title={r.name}>{r.name}</h2>
   <span className={heating?'heatBadge on':'heatBadge'}>{heating?<><FlameIcon/>Heizt</>:'Bereit'}</span>
  </div>
  <div className="istRow">
   <div><span className="label">Ist</span><strong className="ist">{fmt(r.current)}°</strong></div>
   <div className="humidity"><DropIcon/><span>{r.humidity??'–'}%<small>Feuchte</small></span></div>
  </div>
  <div className="zielRow" onClick={e=>e.stopPropagation()}>
   <Button label="−" variant="secondary" size="lg" aria-label={`${r.name} Zieltemperatur senken`} onClick={()=>onTemp((r.target??21)-.5)}/>
   <div className="ziel"><span className="label">Ziel</span><strong>{fmt(r.target)}°</strong></div>
   <Button label="+" variant="secondary" size="lg" aria-label={`${r.name} Zieltemperatur erhöhen`} onClick={()=>onTemp((r.target??21)+.5)}/>
  </div>
 </Card>
}

function App(){
 const [rooms,setRooms]=useState([]),[mode,setMode]=useState('home'),[selected,setSelected]=useState(null),[error,setError]=useState(''),[busy,setBusy]=useState(false);
 const load=async()=>{try{const d=await api('api/rooms');setRooms(d.rooms);setMode(d.mode);setError('')}catch(e){setError('Verbindung zur Heizung fehlgeschlagen')}};
 useEffect(()=>{load();const t=setInterval(load,15000);return()=>clearInterval(t)},[]);
 const room=useMemo(()=>rooms.find(r=>r.id===selected),[rooms,selected]);
 const setTemp=async(r,v)=>{v=clamp(v);setRooms(rs=>rs.map(x=>x.id===r.id?{...x,target:v}:x));try{await api(`api/rooms/${r.id}/temperature`,{method:'POST',body:JSON.stringify({temperature:v})})}catch{setError('Temperatur konnte nicht gesetzt werden');load()}};
 const setModeApi=async(m)=>{setMode(m);setBusy(true);try{await api('api/mode',{method:'POST',body:JSON.stringify({mode:m,room_id:selected})});await load()}catch{setError('Modus konnte nicht gesetzt werden')}finally{setBusy(false)}};
 const modes=label=><SegmentedControl value={mode} onChange={setModeApi} label="Modus" layout="fill" size="lg" isDisabled={busy}>{[['home','Zuhause'],['away','Abwesend'],['boost',label]].map(([m,l])=><SegmentedControlItem key={m} value={m} label={l}/>)}</SegmentedControl>;
 if(room)return <main className="app detail">
  <header><Button label="‹ Räume" variant="secondary" size="lg" onClick={()=>setSelected(null)}/>
   <div className="detailTitle"><h1>{room.name}</h1><p>{room.state==='heat'?'Heizt':'Bereit'} · Ist {fmt(room.current)}° · Feuchte {room.humidity??'–'}%</p></div></header>
  <section className="hero"><IsoRoom type={room.type||room.id} heating={room.state==='heat'} humidity={room.humidity}/></section>
  <Dial value={room.target??21} current={room.current} onChange={v=>setTemp(room,v)}/>
  {modes('Boost 1 Std.')}
  {error&&<p className="error">{error}</p>}
 </main>;
 return <main className="app">
  <header className="top"><div><p className="eyebrow">Zuhause</p><h1>Guten Abend</h1></div><span className="status">{mode==='away'?'Abwesend':mode==='boost'?'Boost':'Zuhause'}</span></header>
  {modes('Boost')}
  {error&&<p className="error">{error}</p>}
  <section className="grid">{rooms.map(r=><RoomCard key={r.id} r={r} onOpen={()=>setSelected(r.id)} onTemp={v=>setTemp(r,v)}/>)}</section>
  {!rooms.length&&!error&&<p className="loading">Räume werden geladen …</p>}
 </main>
}
createRoot(document.getElementById('root')).render(<Theme theme={climaraTheme} mode="light"><App/></Theme>);
