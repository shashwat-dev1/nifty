"""Private, bounded SBC research API. Never mixes SBC scores with market probabilities."""
from datetime import date,datetime,time,timedelta
from functools import lru_cache
from pathlib import Path
from typing import Literal
import gzip,hashlib,json
from zoneinfo import ZoneInfo
from fastapi import APIRouter,HTTPException
from pydantic import BaseModel,Field,model_validator
from sbc_engine import GRAHAS,calculate,expand,bias,interactions

ROOT=Path(__file__).resolve().parent/'archive/sbc';IST=ZoneInfo('Asia/Kolkata')
router=APIRouter(prefix='/api/sbc')

@lru_cache(maxsize=1)
def dataset():
    if not (ROOT/'data.json.gz').is_file():raise HTTPException(503,'SBC source archive unavailable')
    with gzip.open(ROOT/'data.json.gz','rt',encoding='utf8') as f:data=json.load(f)
    if data['validation']['mismatches'] or data['validation']['checks']<1:raise HTTPException(503,'SBC workbook validation failed')
    for name,digest in data['ephemeris'].items():
        if name not in ('sepl_18.se1','semo_18.se1') or not (ROOT/name).is_file() or hashlib.sha256((ROOT/name).read_bytes()).hexdigest()!=digest:
            raise HTTPException(503,'SBC ephemeris integrity failure')
    return data

def moment(value):
    if value.tzinfo is None:raise ValueError('Timestamp requires timezone')
    value=value.astimezone(IST)
    if not date(1995,1,1)<=value.date()<=date(2100,12,31):raise ValueError('Supported dates: 1995–2100')
    return value

def compute(value):
    # Swiss state is process-global; share the KP lock, with its own explicit SBC settings.
    from custom_api import ASTRO_LOCK
    with ASTRO_LOCK:return calculate(moment(value),dataset()['config'],ROOT)

class Selection(BaseModel):
    timestamp:datetime
    grahas:list[Literal['Sun','Moon','Mars','Mercury','Jupiter','Venus','Saturn','Rahu','Ketu']]=Field(default_factory=lambda:list(GRAHAS),min_length=1,max_length=9)
    scope:Literal['all','selected']='all'
    @model_validator(mode='after')
    def validate_selection(self):
        self.timestamp=moment(self.timestamp)
        if len(self.grahas)!=len(set(self.grahas)):raise ValueError('Duplicate grahas')
        return self

class MatchRequest(Selection):
    mode:Literal['exact','partial']='exact'
    fields:list[Literal['nakshatra','score','motion','longitude']]=Field(default_factory=lambda:['nakshatra','score','motion'],min_length=1,max_length=4)
    minimum:int=Field(1,ge=1,le=9)
    longitude_tolerance:float=Field(0.1,ge=0,le=10)
    first:date=date(1995,1,1)
    last:date|None=None
    offset:int=Field(0,ge=0,le=100000)
    @model_validator(mode='after')
    def validate_match(self):
        if self.mode=='partial' and self.minimum>len(self.grahas):raise ValueError('Minimum exceeds selected grahas')
        if self.last and self.last<self.first:raise ValueError('Search end precedes start')
        return self

def view(record, selection):
    config=dataset()['config'];indices=[GRAHAS.index(g) for g in selection.grahas]
    if selection.scope=='all':scores=record['scores']
    else:
        _,matrix,_=interactions(record['nakshatras'],record['retrograde'],config)
        scores=[sum(matrix[i][j] for i in indices) for j in range(9)]
    total=sum(scores[i] for i in indices)
    return {'timestamp':record['timestamp'],'total':total,'average':total/len(indices),'bias':bias(total/len(indices),config),
            'scores':{GRAHAS[i]:scores[i] for i in indices},'biases':{GRAHAS[i]:bias(scores[i],config) for i in indices}}

@router.post('/explore')
def explore(body:Selection):
    data=dataset();record=compute(body.timestamp);day=body.timestamp.date()
    intraday=[view(compute(datetime.combine(day,time(9,15),IST)+timedelta(minutes=15*i)),body) for i in range(26)]
    forecast=[];d=day
    while len(forecast)<120:
        d+=timedelta(days=1)
        if d.weekday()<5:
            for hour in (time(9,15),time(15,15)):forecast.append(view(compute(datetime.combine(d,hour,IST)),body))
    return {'selected':{**expand(record,data['config']),**view(record,body)},'intraday':intraday,'forecast':forecast,
            'metadata':{'version':data['version'],'validation':data['validation'],'sources':data['sources'],
            'archive_from':data['records'][0]['timestamp'],'archive_through':data['historical_through'],
            'archive_slots':data['times'],'generated_at':data['generated_at'],
            'saved_workbook_forecast':[data['forecast_saved_from'],data['forecast_saved_through']],
            'method':'Lahiri · true nodes · workbook Vedha grid · self-hits excluded'}}

def matches_record(target,candidate,body):
    tv=view(target,body);cv=view(candidate,body);matched=[]
    for graha in body.grahas:
        i=GRAHAS.index(graha);ok=True
        for field in body.fields:
            if field=='nakshatra':ok &= target['nakshatras'][i]==candidate['nakshatras'][i]
            elif field=='score':ok &= tv['scores'][graha]==cv['scores'][graha]
            elif field=='motion':ok &= target['retrograde'][i]==candidate['retrograde'][i]
            else:
                delta=abs(target['longitudes'][i]-candidate['longitudes'][i])%360
                ok &= min(delta,360-delta)<=body.longitude_tolerance
        if ok:matched.append(graha)
    return matched,cv

@router.post('/matches')
def matches(body:MatchRequest):
    data=dataset();target=compute(body.timestamp);found=[];counts={'positive':0,'negative':0,'zero':0};averages=[];days=set()
    # Strictly earlier calendar days. Future astronomical projections never count as historical evidence.
    cutoff=min(body.timestamp.date()-timedelta(days=1),body.last or body.timestamp.date(),date.fromisoformat(data['historical_through']))
    for candidate in reversed(data['records']):
        d=date.fromisoformat(candidate['timestamp'][:10])
        if not body.first<=d<=cutoff:continue
        matched,v=matches_record(target,candidate,body)
        required=len(body.grahas) if body.mode=='exact' else body.minimum
        if len(matched)<required:continue
        days.add(d);a=v['average'];counts['positive' if a>0 else 'negative' if a<0 else 'zero']+=1;averages.append(a)
        found.append({'timestamp':candidate['timestamp'],'matched':matched,'different':[g for g in body.grahas if g not in matched],
                      'average':a,'bias':v['bias'],'grahas':[{'name':g,'nakshatra':candidate['nakshatras'][GRAHAS.index(g)],
                      'score':v['scores'][g],'motion':'Vakri' if candidate['retrograde'][GRAHAS.index(g)] else 'Direct',
                      'longitude':candidate['longitudes'][GRAHAS.index(g)]} for g in body.grahas]})
    import statistics
    return {'total':len(found),'days':len(days),'rows':found[body.offset:body.offset+25],
            'summary':{**counts,'mean':statistics.mean(averages) if averages else None,'median':statistics.median(averages) if averages else None},
            'criteria':{'grahas':body.grahas,'fields':body.fields,'required':len(body.grahas) if body.mode=='exact' else body.minimum,'scope':body.scope},
            'coverage':{'first':data['records'][0]['timestamp'][:10],'through':str(min(cutoff,date.fromisoformat(data['historical_through']))),'times':data['times']}}
