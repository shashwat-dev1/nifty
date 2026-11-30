from datetime import date,datetime
import json
import duckdb,pytest
from kp_engine import IST
import market_day as m

def connection():
    c=duckdb.connect(':memory:');c.execute("SET TimeZone='Asia/Kolkata'")
    c.execute('create table daily(instrument varchar,day date,open double,high double,low double,close double,provider varchar,quality varchar)')
    c.execute('create table intraday(timestamp timestamptz,open double,high double,low double,close double,source varchar,interval_minutes int)')
    return c

def test_daily_close_not_replaced_by_last_minute(monkeypatch):
    monkeypatch.setattr(m,'supplement',lambda _:None)
    with connection() as c:
        c.execute("insert into daily values ('NIFTY 50','2026-11-27',100,110,90,105,'Fixture daily','OHLC')")
        c.execute("insert into intraday values ('2026-11-27 15:15:00+05:30',101,103,100,102,'Fixture minute',1)")
        result=m.selected_day(c,date(2026,11,27),datetime(2026,11,30,tzinfo=IST))
        assert result['daily']['open']==100 and result['daily']['close']==105
        assert result['rows'][0]['close']==102 and result['minute_candles']==1

def test_missing_minute_data_is_not_synthesized(monkeypatch):
    monkeypatch.setattr(m,'supplement',lambda _:None)
    with connection() as c:
        c.execute("insert into daily values ('NIFTY 50','2026-11-27',100,110,90,105,'Fixture','OHLC')")
        r=m.selected_day(c,date(2026,11,27),datetime(2026,11,30,tzinfo=IST))
        assert r['status']=='daily_only' and r['rows']==[] and r['daily']['close']==105

def test_date_boundaries_invalid_prices_and_future_clips(monkeypatch):
    monkeypatch.setattr(m,'supplement',lambda _:None)
    with connection() as c:
        c.execute("insert into intraday values ('2026-11-27 15:15:00+05:30',100,101,99,100,'Fixture',1),('2026-11-26 15:15:00+05:30',100,101,99,100,'Fixture',1),('2026-11-27 15:16:00+05:30',100,99,101,100,'Invalid fixture',1)")
        r=m.selected_day(c,date(2026,11,27),datetime(2026,11,30,tzinfo=IST))
        assert len(r['rows'])==1 and r['rows'][0]['timestamp'].startswith('2026-11-27T15:15')
        assert m.selected_day(c,date(2026,12,1),datetime(2026,11,30,tzinfo=IST))['status']=='future'

def test_current_day_close_is_not_presented_as_final(monkeypatch):
    monkeypatch.setattr(m,'supplement',lambda _:None)
    with connection() as c:
        c.execute("insert into daily values ('NIFTY 50','2026-11-27',100,110,90,105,'Fixture','OHLC')")
        r=m.selected_day(c,date(2026,11,27),datetime(2026,11,27,12,tzinfo=IST))
        assert r['daily']['open']==100 and r['daily']['close'] is None

def test_provenanced_close_only_record_remains_available(monkeypatch):
    monkeypatch.setattr(m,'supplement',lambda _:None)
    with connection() as c:
        c.execute("insert into daily values ('NIFTY 50','2026-11-27',NULL,NULL,NULL,105,'Fixture daily','Close only')")
        r=m.selected_day(c,date(2026,11,27),datetime(2026,11,30,tzinfo=IST))
        assert r['daily']['open'] is None and r['daily']['close']==105 and r['rows']==[]

def test_supplement_rejects_wrong_instrument_duplicate_and_nan():
    day=date(2026,11,27);row={'timestamp':'2026-11-27T15:15:00+05:30','open':100,'high':101,'low':99,'close':100}
    base={'instrument':'NSE_INDEX|Nifty 50','day':str(day),'rows':[row]}
    assert m.validate_supplement(base,day)==base
    for change in ({'instrument':'NSE_EQ|other'},{'rows':[row,row]},{'rows':[{**row,'open':float('nan')}]},{'day':'2026-11-26'}):
        with pytest.raises(ValueError):m.validate_supplement({**base,**change},day)

def test_real_recovered_day_api():
    if not (m.ROOT/'2026-11-27.json').exists():pytest.skip('Private provider-day cache not installed')
    from fastapi.testclient import TestClient
    from custom_api import app
    c=TestClient(app);r=c.get('/api/market-day?day=2026-11-27')
    assert r.status_code==200
    data=r.json();source=json.loads((m.ROOT/'2026-11-27.json').read_text())
    assert data['daily']['open']==source['daily']['open'] and data['daily']['close']==source['daily']['close']
    assert len(data['rows'])==375 and data['rows'][0]['timestamp'][11:16]=='09:16' and data['rows'][-1]['timestamp'][11:16]=='15:30'
    assert all(row['timestamp'].startswith('2026-11-27') for row in data['rows'])
