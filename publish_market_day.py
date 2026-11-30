"""Owner-only provider recovery; snapshots remain private and never overwrite the main database."""
from pathlib import Path
from datetime import date,datetime
import argparse,hashlib,json
import pandas as pd
from kp_engine import IST
from upstox_history import fetch,normalize,verify_instrument,KEY
from market_day import ROOT,validate_supplement

def recover(day):
    from custom_api import token
    secret=token()
    if not secret:raise ValueError('Local Upstox credential unavailable')
    verify_instrument();now=datetime.now(IST)
    if day>=now.date():raise ValueError('Recovery supports completed historical days only')
    daily_body=fetch(secret,day,day,unit='days');minute_body=fetch(secret,day,day)
    bars=normalize(minute_body,day,day,pd.Timestamp(now));daily_rows=daily_body.get('data',{}).get('candles',[])
    daily=None
    if len(daily_rows)==1:
        stamp=pd.Timestamp(daily_rows[0][0])
        if stamp.tzinfo is None or stamp.tz_convert(IST).date()!=day:raise ValueError('Wrong daily candle date')
        daily={**dict(zip(('open','high','low','close'),map(float,daily_rows[0][1:5]))),'source':'Upstox daily','quality':'Broker API OHLC'}
    records=[]
    if not bars.empty:
        for row in bars.to_dict('records'):
            records.append({**{k:float(row[k]) for k in ('open','high','low','close')},'timestamp':row['timestamp'].isoformat(),'source':'Upstox 1m'})
    data={'instrument':KEY,'day':str(day),'daily':daily,'rows':records,'retrieved_at':now.isoformat(),
          'raw_daily_sha256':hashlib.sha256(json.dumps(daily_body,sort_keys=True).encode()).hexdigest(),
          'raw_minutes_sha256':hashlib.sha256(json.dumps(minute_body,sort_keys=True).encode()).hexdigest()}
    validate_supplement(data,day);ROOT.mkdir(parents=True,exist_ok=True)
    raw=ROOT.parent/'market-day-source';raw.mkdir(parents=True,exist_ok=True)
    for unit,body in [('days',daily_body),('minutes',minute_body)]:(raw/(str(day)+'-'+unit+'.json')).write_text(json.dumps(body,sort_keys=True))
    (ROOT/(str(day)+'.json')).write_text(json.dumps(data,separators=(',',':')))
    return data

def publish(day):
    from cloud_firebase import document
    data=validate_supplement(json.loads((ROOT/(str(day)+'.json')).read_text()),day)
    raw=json.dumps(data,separators=(',',':'))
    if len(raw.encode())>512*1024:raise ValueError('Supplement exceeds private document budget')
    document('research_market_days/'+str(day),{'data':raw,'sha256':hashlib.sha256(raw.encode()).hexdigest()})
    print('Private provider day published:',day,'minute candles:',len(data['rows']))

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('day',type=date.fromisoformat);p.add_argument('--publish',action='store_true');p.add_argument('--use-saved',action='store_true');a=p.parse_args()
    if not a.use_saved:
        d=recover(a.day);print('Recovered',a.day,'daily:',bool(d['daily']),'minute candles:',len(d['rows']))
    if a.publish:publish(a.day)
