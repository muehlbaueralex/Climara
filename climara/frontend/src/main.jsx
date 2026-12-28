import React,{useEffect,useMemo,useRef,useState} from 'react';
import {createRoot} from 'react-dom/client';
import './styles.css';
import {ROOM_IMAGES} from './rooms.js';
import {Theme,defineTheme} from '@astryxdesign/core/theme';
import {Card} from '@astryxdesign/core/Card';
import {Button} from '@astryxdesign/core/Button';
import {SegmentedControl,SegmentedControlItem} from '@astryxdesign/core/SegmentedControl';
const climaraTheme=defineTheme({name:'climara',tokens:{'--color-accent':['#c2410c','#fb923c'],'--radius-container':'28px'}});

const fmt=v=>v==null?'–':Number(v).toFixed(1).replace('.',',');
const clamp=v=>Math.min(26,Math.max(16,Math.round(v*2)/2));
async function api(path,opts){const r=await fetch(path,{headers:{'Content-Type':'application/json'},...opts});if(!r.ok)throw new Error(await r.text());return r.json()}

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

function Dial({value,onChange}){
 const ref=useRef(); const angle=-210+((value-16)/10)*240;
 const setFromEvent=e=>{const r=ref.current.getBoundingClientRect(),x=e.clientX-r.left-r.width/2,y=e.clientY-r.top-r.height/2;let a=Math.atan2(y,x)*180/Math.PI+90;if(a>180)a-=360;a=Math.max(-120,Math.min(120,a));onChange(clamp(16+((a+120)/240)*10))};
 return <div className="dialWrap"><div ref={ref} className="dial" onPointerDown={e=>{e.currentTarget.setPointerCapture(e.pointerId);setFromEvent(e)}} onPointerMove={e=>e.buttons&&setFromEvent(e)}>
  <svg viewBox="0 0 220 220"><circle cx="110" cy="110" r="88" className="dialTrack"/><circle cx="110" cy="110" r="88" className="dialProg" strokeDasharray={`${((value-16)/10)*440} 553`} transform="rotate(150 110 110)"/></svg>
  <div className="dialCenter"><span>Ziel</span><strong>{fmt(value)}°</strong><small>ziehen oder tippen</small></div>
  <i className="dialDot" style={{transform:`rotate(${angle+90}deg) translateY(-88px)`}}/>
 </div>
 <div className="stepRow"><button aria-label="Temperatur senken" onClick={()=>onChange(clamp(value-.5))}>−</button><button aria-label="Temperatur erhöhen" onClick={()=>onChange(clamp(value+.5))}>+</button></div></div>
}

function App(){
 const [rooms,setRooms]=useState([]),[mode,setMode]=useState('home'),[selected,setSelected]=useState(null),[error,setError]=useState(''),[busy,setBusy]=useState(false);
 const load=async()=>{try{const d=await api('api/rooms');setRooms(d.rooms);setMode(d.mode);setError('')}catch(e){setError('Verbindung zur Heizung fehlgeschlagen')}};
 useEffect(()=>{load();const t=setInterval(load,15000);return()=>clearInterval(t)},[]);
 const room=useMemo(()=>rooms.find(r=>r.id===selected),[rooms,selected]);
 const setTemp=async(r,v)=>{v=clamp(v);setRooms(rs=>rs.map(x=>x.id===r.id?{...x,target:v}:x));try{await api(`api/rooms/${r.id}/temperature`,{method:'POST',body:JSON.stringify({temperature:v})})}catch{setError('Temperatur konnte nicht gesetzt werden');load()}};
 const setModeApi=async(m)=>{setMode(m);setBusy(true);try{await api('api/mode',{method:'POST',body:JSON.stringify({mode:m,room_id:selected})});await load()}catch{setError('Modus konnte nicht gesetzt werden')}finally{setBusy(false)}};
 if(room)return <main className="app detail">
  <header><Button label="‹ Räume" variant="secondary" size="lg" onClick={()=>setSelected(null)}/><div><h1>{room.name}</h1><p>{room.state==='heat'?'Heizt':'Bereit'} · {fmt(room.current)}° aktuell</p></div><span className="hum">💧 {room.humidity??'–'}%</span></header>
  <section className="hero"><IsoRoom type={room.type||room.id} heating={room.state==='heat'} humidity={room.humidity}/></section>
  <Dial value={room.target??21} onChange={v=>setTemp(room,v)}/>
  <SegmentedControl value={mode} onChange={setModeApi} label="Modus" layout="fill" size="lg" isDisabled={busy}>{[['home','Zuhause'],['away','Abwesend'],['boost','Boost 1 Std.']].map(([m,l])=><SegmentedControlItem key={m} value={m} label={l}/>)}</SegmentedControl>
  {error&&<p className="error">{error}</p>}
 </main>;
 return <main className="app">
  <header className="top"><div><p className="eyebrow">Zuhause</p><h1>Guten Abend</h1></div><span className="status">{mode==='away'?'Abwesend':mode==='boost'?'Boost':'Zuhause'}</span></header>
  <SegmentedControl value={mode} onChange={setModeApi} label="Modus" layout="fill" size="lg" isDisabled={busy}>{[['home','Zuhause'],['away','Abwesend'],['boost','Boost']].map(([m,l])=><SegmentedControlItem key={m} value={m} label={l}/>)}</SegmentedControl>
  {error&&<p className="error">{error}</p>}
  <section className="grid">{rooms.map(r=><Card key={r.id} className="card" padding={2} onClick={()=>setSelected(r.id)}>
    <IsoRoom type={r.type||r.id} heating={r.state==='heat'} humidity={r.humidity}/>
    <div className="cardBody"><div><h2>{r.name}</h2><p>{fmt(r.current)}° · 💧 {r.humidity??'–'}%</p></div><strong>{fmt(r.target)}°</strong></div>
    <div className="quick" onClick={e=>e.stopPropagation()}><Button label="−" variant="secondary" size="lg" aria-label={`${r.name} kühler`} onClick={()=>setTemp(r,(r.target??21)-.5)}/><span>Ziel</span><Button label="+" variant="secondary" size="lg" aria-label={`${r.name} wärmer`} onClick={()=>setTemp(r,(r.target??21)+.5)}/></div>
  </Card>)}</section>
  {!rooms.length&&!error&&<p className="loading">Räume werden geladen …</p>}
 </main>
}
createRoot(document.getElementById('root')).render(<Theme theme={climaraTheme} mode="light"><App/></Theme>);
