from datetime import datetime
from pathlib import Path
import zipfile,hashlib
import pytest
from fastapi.testclient import TestClient
from sbc_engine import interactions,calculate,GRAHAS
from sbc_api import MatchRequest,matches_record,view,dataset
from custom_api import app

def config():
    return {'vedha':{'A':['B','C','D'],'B':['A','C','D']},'weights':[[1,1,2] for _ in GRAHAS],'thresholds':[2,1,-1,-2]}

def record(timestamp='2020-01-01T09:15:00+05:30'):
    return {'timestamp':timestamp,'nakshatras':['A']*9,'longitudes':[0]*9,'retrograde':[False]*9,'scores':[8]*9,'speeds':[1]*9}

def test_self_hits_excluded_and_retrograde_weight_applied():
    c=config();retro=[True]+[False]*8
    hits,matrix,scores=interactions(['A']*9,retro,c)
    assert all(hits[i][i]==matrix[i][i]==0 for i in range(9))
    assert matrix[0][1]==2 and scores[0]==8 and scores[1]==9

def test_exact_partial_and_required_fields(monkeypatch):
    import sbc_api
    monkeypatch.setattr(sbc_api,'dataset',lambda:{'config':config()})
    target=record();candidate=record('2019-01-01T15:15:00+05:30')
    body=MatchRequest(timestamp=target['timestamp'],grahas=['Sun','Moon'])
    assert matches_record(target,candidate,body)[0]==['Sun','Moon']
    candidate['scores'][1]=7
    assert matches_record(target,candidate,body)[0]==['Sun']
    body.fields=['nakshatra'];assert matches_record(target,candidate,body)[0]==['Sun','Moon']
    candidate['nakshatras'][1]='B';assert matches_record(target,candidate,body)[0]==['Sun']

def test_selected_scope_recalculates_pair_effects(monkeypatch):
    import sbc_api
    monkeypatch.setattr(sbc_api,'dataset',lambda:{'config':config()})
    body=MatchRequest(timestamp=record()['timestamp'],grahas=['Sun','Moon'],scope='selected')
    assert view(record(),body)['scores']=={'Sun':1,'Moon':1}
    body.scope='all';assert view(record(),body)['scores']=={'Sun':8,'Moon':8}

def test_angular_matching_wraps_at_zero(monkeypatch):
    import sbc_api
    monkeypatch.setattr(sbc_api,'dataset',lambda:{'config':config()})
    a=record();b=record();a['longitudes'][0]=359.99;b['longitudes'][0]=.01
    body=MatchRequest(timestamp=a['timestamp'],grahas=['Sun'],fields=['longitude'],longitude_tolerance=.03)
    assert matches_record(a,b,body)[0]==['Sun']
    body.longitude_tolerance=.001;assert matches_record(a,b,body)[0]==[]

def test_api_input_rejections_and_spa():
    c=TestClient(app)
    base={'timestamp':'2026-11-30T09:15:00+05:30'}
    for extra in ({'grahas':[]},{'grahas':['Fake']},{'fields':[]},{'timestamp':'2026-11-30T09:15:00'},{'grahas':['Sun'],'minimum':2,'mode':'partial'},{'grahas':['Sun','Sun']}):
        assert c.post('/api/sbc/matches',json={**base,**extra}).status_code==422
    assert c.get('/SBC').status_code==200

def test_archive_parity_and_real_frontend_api_flow():
    if not Path('archive/sbc/data.json.gz').exists():pytest.skip('Private SBC source archive not installed')
    c=TestClient(app);body={'timestamp':'2026-11-30T09:15:00+05:30','grahas':['Sun','Moon']}
    data=c.post('/api/sbc/explore',json=body).json()
    assert data['metadata']['validation']['mismatches']==0
    assert data['metadata']['validation']['checks']>=1098
    assert len(data['forecast'])==120 and len(data['intraday'])==26
    assert sum(data['selected']['scores'].values())==data['selected']['total']
    result=c.post('/api/sbc/matches',json=body).json()
    assert result['total']==sum(result['summary'][k] for k in ('positive','negative','zero'))
    assert result['total']>0
    for row in result['rows']:
        assert row['timestamp'][:10]<'2026-11-30'
        again=c.post('/api/sbc/explore',json={**body,'timestamp':row['timestamp']}).json()
        for g in row['grahas']:
            actual=next(x for x in again['selected']['grahas'] if x['name']==g['name'])
            assert (g['nakshatra'],g['score'])==(actual['nakshatra'],actual['score'])

def test_sbc_restore_rejects_path_injection(tmp_path):
    from cloud_bootstrap import restore_sbc
    archive=tmp_path/'bad.zip'
    with zipfile.ZipFile(archive,'w') as z:z.writestr('../escape','bad')
    digest=hashlib.sha256(archive.read_bytes()).hexdigest()
    with pytest.raises(ValueError,match='paths'):restore_sbc(archive,digest,tmp_path/'out')
    with pytest.raises(ValueError,match='checksum'):restore_sbc(archive,'0'*64,tmp_path/'out')
