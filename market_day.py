"""Read-only selected-day market view, with privately sourced missing-day supplements."""
from pathlib import Path
from datetime import datetime,date,time,timedelta
from functools import lru_cache
import hashlib,json,math,os
from kp_engine import IST

ROOT=Path(__file__).resolve().parent/'archive/market-days'

def valid_ohlc(row):
    try:
        o,h,l,c=(float(row[k]) for k in ('open','high','low','close'))
        return all(math.isfinite(v) and v>0 for v in (o,h,l,c)) and l<=min(o,c)<=max(o,c)<=h
    except (TypeError,ValueError,KeyError):return False

def validate_supplement(value,day):
    if value.get('instrument')!='NSE_INDEX|Nifty 50' or value.get('day')!=day.isoformat():raise ValueError('Market supplement instrument/date mismatch')
    rows=value.get('rows',[])
    if not isinstance(rows,list) or len(rows)>1500:raise ValueError('Market supplement exceeds budget')
    seen=set()
    for row in rows:
        stamp=datetime.fromisoformat(row['timestamp'])
        if stamp.tzinfo is None or stamp.astimezone(IST).date()!=day or stamp.second or stamp.microsecond or stamp in seen or not valid_ohlc(row):raise ValueError('Invalid or duplicate supplemental candle')
        seen.add(stamp)
    daily=value.get('daily')
    if daily and not valid_ohlc(daily):raise ValueError('Invalid supplemental daily candle')
    return value

@lru_cache(maxsize=64)
def supplement(day_text):
    day=date.fromisoformat(day_text);path=ROOT/(day_text+'.json')
    if path.is_file():return validate_supplement(json.loads(path.read_text()),day)
    if os.getenv('NIFTY_CLOUD')=='1':
        from cloud_firebase import document
        payload=document('research_market_days/'+day_text)
        if payload:
            raw=payload.get('data','')
            if len(raw.encode())>512*1024 or hashlib.sha256(raw.encode()).hexdigest()!=payload.get('sha256'):raise ValueError('Market supplement checksum mismatch')
            return validate_supplement(json.loads(raw),day)
    return None

def selected_day(con,day,now=None):
    now=(now or datetime.now(IST)).astimezone(IST)
    if day>now.date():return {'day':str(day),'instrument':'NIFTY 50','daily':None,'rows':[],'status':'future','sources':[],'note':'Future market prices are unavailable.'}
    start=datetime.combine(day,time(),IST);end=start+timedelta(days=1)
    raw=con.execute("SELECT open,high,low,close,provider,quality FROM daily WHERE instrument='NIFTY 50' AND day=?",[day]).fetchone()
    daily=None
    if raw:
        candidate=dict(zip(('open','high','low','close','source','quality'),raw))
        if valid_ohlc(candidate):daily=candidate
        elif str(candidate.get('quality','')).startswith('Close only') and candidate['close'] is not None and math.isfinite(candidate['close']) and candidate['close']>0:
            daily={**candidate,'open':None,'high':None,'low':None}
    records=con.execute('SELECT timestamp,open,high,low,close,source FROM intraday WHERE timestamp>=? AND timestamp<? AND timestamp<=? AND interval_minutes=1 ORDER BY timestamp',[start,end,now]).fetchall()
    rows=[]
    for stamp,o,h,l,c,source in records:
        row={'timestamp':stamp.astimezone(IST).isoformat(),'open':o,'high':h,'low':l,'close':c,'source':source}
        if valid_ohlc(row):rows.append(row)
    note=None
    if daily is None or not rows:
        try:
            extra=supplement(str(day))
            if extra:
                if daily is None:daily=extra.get('daily')
                if not rows:rows=[r for r in extra['rows'] if datetime.fromisoformat(r['timestamp'])<=now]
        except Exception:
            note='Supplemental provider data could not be verified or loaded; no substitute prices are shown.'
    rows.sort(key=lambda r:r['timestamp'])
    if day==now.date() and daily:
        daily={**daily,'close':None,'close_status':'Not finalized for the current day'}
    elif daily:daily={**daily,'close_status':'Stored daily provider close'}
    sources=sorted({r['source'] for r in rows}|({daily['source']} if daily else set()))
    return {'day':str(day),'instrument':'NIFTY 50','daily':daily,'rows':rows,'sources':sources,
            'status':'available' if rows else 'daily_only' if daily else 'unavailable',
            'last_candle_timestamp':rows[-1]['timestamp'] if rows else None,'minute_candles':len(rows),
            'convention':'Intraday timestamps mark candle close; the 09:16 candle covers 09:15–09:16 IST.',
            'note':note or ('No intraday candles stored for this date. A daily candle is not expanded into an intraday chart.' if not rows else None)}
