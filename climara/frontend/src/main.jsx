import React,{useEffect,useMemo,useRef,useState} from 'react';
import {createRoot} from 'react-dom/client';
import './styles.css';

const fmt=v=>v==null?'–':Number(v).toFixed(1).replace('.',',');
const clamp=v=>Math.min(26,Math.max(16,Math.round(v*2)/2));
async function api(path,opts){const r=await fetch(path,{headers:{'Content-Type':'application/json'},...opts});if(!r.ok)throw new Error(await r.text());return r.json()}

function IsoRoom({type,heating,humidity}){
 const drops=Array.from({length:Math.min(10,Math.max(2,Math.round((humidity||40)/8)))});
 return <svg className="iso" viewBox="0 0 320 190" role="img" aria-label="Isometrischer Raum">
  <defs><linearGradient id={`floor-${type}`} x1="0" x2="1"><stop offset="0" stopColor="#f3d9b8"/><stop offset="1" stopColor="#e8bd8d"/></linearGradient>
  <linearGradient id={`heat-${type}`} x1="0" x2="1"><stop offset="0" stopColor="#ffb35c"/><stop offset=".5" stopColor="#ff7a45"/><stop offset="1" stopColor="#ffc46b"/></linearGradient></defs>
  <polygon points="35,118 160,58 290,118 160,178" fill={`url(#floor-${type})`}/>
  <polygon points="35,118 35,48 160,105 160,178" fill="#f7ead9"/>
  <polygon points="290,118 290,48 160,105 160,178" fill="#efe0cd"/>
  <polygon points="35,48 160,8 290,48 160,105" fill="#fff8ee" opacity=".65"/>
  {/* underfloor pipes */}
  <g className={heating?'pipes heating':'pipes'} fill="none" stroke={`url(#heat-${type})`} strokeWidth="5" strokeLinecap="round">
   <path d="M70 128 L160 92 L250 128"/><path d="M88 143 L160 112 L235 143"/><path d="M112 157 L160 132 L212 157"/>
  </g>
  {type==='living_room'&&<g><rect x="105" y="82" width="95" height="34" rx="10" fill="#8fb7a5" transform="skewY(-8)"/><rect x="118" y="70" width="70" height="28" rx="9" fill="#a8c8b8" transform="skewY(-8)"/><rect x="225" y="62" width="48" height="30" rx="4" fill="#334155"/><rect x="230" y="67" width="38" height="20" fill="#7dd3fc"/></g>}
  {type==='bedroom'&&<g><polygon points="95,122 185,82 235,108 145,148" fill="#ffffff"/><polygon points="95,122 145,148 145,132 95,106" fill="#dbeafe"/><rect x="102" y="88" width="58" height="24" rx="10" fill="#fff" transform="rotate(-18 130 100)"/><polygon points="130,132 210,96 235,108 160,146" fill="#f9a8d4" opacity=".75"/></g>}
  {(type==='bathroom'||type==='bathroom_2')&&<g><ellipse cx="165" cy="118" rx="72" ry="28" fill="#fff"/><ellipse cx="165" cy="112" rx="58" ry="20" fill="#bae6fd"/><rect x="225" y="58" width="42" height="62" rx="8" fill="#e0f2fe" opacity=".8"/><circle cx="246" cy="52" r="8" fill="#94a3b8"/></g>}
  <g className="drops">{drops.map((_,i)=><circle key={i} cx={70+i*22} cy={55+(i%3)*12} r="3" fill="#38bdf8" opacity=".55" style={{animationDelay:`${i*.35}s`}}/>)}</g>
 </svg>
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
  <header><button className="back" onClick={()=>setSelected(null)}>‹ Räume</button><div><h1>{room.name}</h1><p>{room.state==='heat'?'Heizt':'Bereit'} · {fmt(room.current)}° aktuell</p></div><span className="hum">💧 {room.humidity??'–'}%</span></header>
  <section className="hero"><IsoRoom type={room.id} heating={room.state==='heat'} humidity={room.humidity}/></section>
  <Dial value={room.target??21} onChange={v=>setTemp(room,v)}/>
  <nav className="modes" aria-label="Modus">{[['home','Zuhause'],['away','Abwesend'],['boost','Boost 1 Std.']].map(([m,l])=><button key={m} className={mode===m?'active':''} disabled={busy} onClick={()=>setModeApi(m)}>{l}</button>)}</nav>
  {error&&<p className="error">{error}</p>}
 </main>;
 return <main className="app">
  <header className="top"><div><p className="eyebrow">Climara</p><h1>Climara</h1></div><span className="status">{mode==='away'?'Abwesend':mode==='boost'?'Boost':'Zuhause'}</span></header>
  <nav className="modes" aria-label="Modus">{[['home','Zuhause'],['away','Abwesend'],['boost','Boost']].map(([m,l])=><button key={m} className={mode===m?'active':''} disabled={busy} onClick={()=>setModeApi(m)}>{l}</button>)}</nav>
  {error&&<p className="error">{error}</p>}
  <section className="grid">{rooms.map(r=><article key={r.id} className="card" onClick={()=>setSelected(r.id)}>
    <IsoRoom type={r.id} heating={r.state==='heat'} humidity={r.humidity}/>
    <div className="cardBody"><div><h2>{r.name}</h2><p>{fmt(r.current)}° · 💧 {r.humidity??'–'}%</p></div><strong>{fmt(r.target)}°</strong></div>
    <div className="quick" onClick={e=>e.stopPropagation()}><button aria-label={`${r.name} kühler`} onClick={()=>setTemp(r,(r.target??21)-.5)}>−</button><span>Ziel</span><button aria-label={`${r.name} wärmer`} onClick={()=>setTemp(r,(r.target??21)+.5)}>+</button></div>
  </article>)}</section>
  {!rooms.length&&!error&&<p className="loading">Räume werden geladen …</p>}
 </main>
}
createRoot(document.getElementById('root')).render(<App/>);
