import React,{useEffect,useMemo,useState} from 'react';
import {useQuery} from '@tanstack/react-query';
import './market-day.css';
const money=(v:any)=>v==null?'Unavailable':Number(v).toLocaleString('en-IN',{minimumFractionDigits:2,maximumFractionDigits:2});
const ist=(v:any)=>Number.isFinite(new Date(v).getTime())?new Date(new Date(v).getTime()+19800000).toISOString().slice(11,16):'—';
function aggregate(rows:any[],interval:number){
 if(interval===1||!rows.length)return rows;
 const start=new Date(rows[0].timestamp).getTime()-60000,groups=new Map<number,any[]>();
 for(const r of rows){const key=Math.floor((new Date(r.timestamp).getTime()-start-1)/(interval*60000));groups.set(key,[...(groups.get(key)||[]),r])}
 return [...groups.values()].filter(g=>g.length===interval&&g.every((r,i)=>i===0||new Date(r.timestamp).getTime()-new Date(g[i-1].timestamp).getTime()===60000)).map(g=>({timestamp:g[g.length-1].timestamp,open:g[0].open,high:Math.max(...g.map(r=>r.high)),low:Math.min(...g.map(r=>r.low)),close:g[g.length-1].close}));
}
export function MarketDay({timestamp}:{timestamp:string}){
 const epoch=new Date(timestamp).getTime(),valid=Number.isFinite(epoch),day=valid?new Date(epoch+19800000).toISOString().slice(0,10):'';
 const [interval,setInterval]=useState(5),[hover,setHover]=useState<any>(null);
 useEffect(()=>setHover(null),[day,interval]);
 const q=useQuery({queryKey:['market-day',day],enabled:valid,staleTime:300000,retry:false,queryFn:async({signal})=>{
  const r=await fetch('/api/market-day?day='+day,{signal:AbortSignal.any([signal,AbortSignal.timeout(27000)])});if(!r.ok)throw Error('Selected-day NIFTY data could not load');return r.json();
 }});
 const data=q.data,raw=data?.rows||[],rows=useMemo(()=>aggregate(raw,interval),[data,interval]);
 const at=raw.filter((r:any)=>new Date(r.timestamp).getTime()<=epoch).at(-1);
 const open=data?.daily?.open??(raw[0]&&ist(raw[0].timestamp)==='09:16'?raw[0].open:null),close=data?.daily?.close;
 const change=open!=null&&close!=null?close-open:null;
 const first=raw.length?new Date(raw[0].timestamp).getTime()-60000:0,last=raw.length?new Date(raw.at(-1).timestamp).getTime():1;
 const lo=rows.length?Math.min(...rows.map(r=>r.low)):0,hi=rows.length?Math.max(...rows.map(r=>r.high)):1,pad=(hi-lo)*.07||1;
 const x=(v:number)=>74+(v-first)/Math.max(1,last-first)*836,y=(v:number)=>278-(v-lo+pad)/(hi-lo+2*pad)*242;
 return <section className="market-day-panel" aria-label={'NIFTY market day '+day}>
  <div className="market-day-heading"><div><span className="market-day-eyebrow">ACTUAL MARKET DATA</span><h2>NIFTY 50 · {day}</h2></div><span>Selected time: {ist(timestamp)} IST</span></div>
  {!valid?<p>Select a valid date and time to view NIFTY prices.</p>:q.isPending?<p role="status">Loading the selected day’s NIFTY prices…</p>:q.isError?<p role="alert">{q.error.message} <button onClick={()=>q.refetch()}>Retry</button></p>:<>
   <div className="market-day-cards">
    <article><span>Day open</span><strong data-testid="market-day-open">{money(open)}</strong><small>{data.daily?.open!=null?data.daily.source:(open!=null?'First recorded 09:15 minute open':'No opening price stored')}</small></article>
    <article><span>Daily close</span><strong data-testid="market-day-close">{money(close)}</strong><small>{data.daily?.close_status||'No daily closing price stored'}</small></article>
    <article><span>Open → close</span><strong className={change==null?'':change>0?'market-up':change<0?'market-down':''}>{change==null?'Unavailable':`${change>0?'+':''}${money(change)}`}<em>{change==null?'':` (${(100*change/open).toFixed(2)}%)`}</em></strong><small>Observed daily index movement</small></article>
    <article><span>At / before {ist(timestamp)} IST</span><strong data-testid="market-day-at-time">{money(at?.close)}</strong><small>{at?`Candle close · ${ist(at.timestamp)} IST`:'No earlier candle stored for this day'}</small></article>
   </div>
   {rows.length?<><div className="market-day-chart-controls"><span>{data.minute_candles} stored one-minute candles · Last candle {ist(data.last_candle_timestamp)} IST</span><label>Candles<select aria-label="Market candle interval" value={interval} onChange={e=>setInterval(Number(e.target.value))}>{[1,5,15].map(v=><option key={v} value={v}>{v} minute{v===1?'':'s'}</option>)}</select></label></div>
   <div className="market-day-chart-scroll"><svg viewBox="0 0 940 330" role="img" aria-label={'NIFTY 50 candlestick chart for '+day} onMouseLeave={()=>setHover(null)}>
    {[lo,(lo+hi)/2,hi].map((v,i)=><g key={i}><line x1="74" x2="910" y1={y(v)} y2={y(v)} stroke="#e4eaf0"/><text x="64" y={y(v)+4} textAnchor="end">{money(v)}</text></g>)}
    {rows.map((r:any,i:number)=>{const cx=x(new Date(r.timestamp).getTime()-interval*30000),color=r.close>=r.open?'#43866e':'#b36860',width=Math.max(1,Math.min(12,836/(raw.length/interval)*.65));return <g key={r.timestamp}><line x1={cx} x2={cx} y1={y(r.high)} y2={y(r.low)} stroke={color}/><rect x={cx-width/2} y={y(Math.max(r.open,r.close))} width={width} height={Math.max(1,Math.abs(y(r.open)-y(r.close)))} fill={color}/><rect tabIndex={0} role="button" aria-label={`${ist(r.timestamp)} IST Open ${r.open} High ${r.high} Low ${r.low} Close ${r.close}`} x={cx-Math.max(2,width)} y="24" width={Math.max(4,width*2)} height="260" fill="transparent" onMouseEnter={()=>setHover(r)} onFocus={()=>setHover(r)}><title>{`${ist(r.timestamp)} IST · O ${money(r.open)} · H ${money(r.high)} · L ${money(r.low)} · C ${money(r.close)}`}</title></rect></g>})}
    {epoch>=first&&epoch<=last&&<g><line x1={x(epoch)} x2={x(epoch)} y1="23" y2="281" stroke="#546f8e" strokeDasharray="5 4"/><text x={Math.min(848,Math.max(120,x(epoch)))} y="16" textAnchor="middle">Selected {ist(timestamp)}</text></g>}
    {[0,.25,.5,.75,1].map((f,i)=><text key={i} x={x(first+(last-first)*f)} y="308" textAnchor={i===0?'start':i===4?'end':'middle'}>{ist(first+(last-first)*f)}</text>)}
   </svg></div><p className="market-day-hover" aria-live="polite">{hover?`${ist(hover.timestamp)} IST · Open ${money(hover.open)} · High ${money(hover.high)} · Low ${money(hover.low)} · Close ${money(hover.close)}`:'Hover over a candle to inspect its open, high, low and close.'}</p>
   </>:<p className="market-day-empty">{data.status==='future'?'Future market prices are unavailable.':'No intraday NIFTY candles stored for this date. No sample chart has been substituted.'}</p>}
   <p className="market-day-source">{data.sources?.length?`Sources: ${data.sources.join(' · ')}. `:''}Daily cards use stored provider prices; the chart uses actual intraday candles. Selected time does not change the date’s daily open or close. {data.note||''}</p>
  </>}
 </section>
}
