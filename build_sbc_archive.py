"""Read source workbooks without running macros; validate before publishing private data."""
import argparse,gzip,hashlib,json,shutil
from pathlib import Path
from datetime import datetime,date,time,timedelta
from zoneinfo import ZoneInfo
import openpyxl
from sbc_engine import calculate,GRAHAS,VERSION

ROOT=Path(__file__).resolve().parent
OUT=ROOT/'archive/sbc'
IST=ZoneInfo('Asia/Kolkata')

def build(folder,ephe):
    OUT.mkdir(parents=True,exist_ok=True)
    names=['SBC_Stock_Market_Predictor_Engine_v3 - All Grahas.xlsm','SBC All-Graha Forecast.xlsm']
    books=[openpyxl.load_workbook(folder/n,data_only=True) for n in names]
    configs=[]
    for w in books:
        grid=w['SBC Reference Grid'];settings=w['SBC Settings']
        configs.append({'vedha':{grid.cell(r,2).value:[grid.cell(r,c).value for c in (6,7,8)] for r in range(4,32)},
                        'weights':[[settings.cell(r,c).value for c in (3,4,5)] for r in range(5,14)],
                        'thresholds':[settings.cell(r,2).value for r in range(20,24)]})
    if configs[0]!=configs[1]:raise ValueError('Workbook SBC configurations differ; reconcile first')
    config=configs[1];checks=0;errors=[]
    for name,w in zip(names,books):
        s=w['SBC Predictor Dashboard'];when=datetime.combine(s['B5'].value.date(),s['B6'].value,tzinfo=IST)
        result=calculate(when,config,ephe)
        for i in range(9):
            actual=(s.cell(12+i,3).value,w['SBC All-Graha Vedha'].cell(41,2+i).value)
            expected=(result['nakshatras'][i],result['scores'][i]);checks+=1
            if actual!=expected:errors.append([name,str(when),GRAHAS[i],actual,expected])
    detail=books[1]['Graha Forecast Detail'];saved={}
    for row in detail.iter_rows(min_row=5,values_only=True):
        if not isinstance(row[0],datetime):continue
        ts=datetime.combine(row[0].date(),row[1],tzinfo=IST)
        saved.setdefault(ts,[]).append(row)
    for when,rows in saved.items():
        result=calculate(when,config,ephe)
        if len(rows)!=9:raise ValueError('Incomplete forecast snapshot')
        for i,row in enumerate(rows):
            checks+=1
            if (row[3],row[4])!=(result['nakshatras'][i],result['scores'][i]):errors.append([str(when),GRAHAS[i],row[3:5],[result['nakshatras'][i],result['scores'][i]]])
    report={'checks':checks,'mismatches':len(errors),'examples':errors[:20]}
    (OUT/'validation.json').write_text(json.dumps(report,indent=2,default=str))
    if errors:raise ValueError(f'Workbook parity failed: {report}')
    # Every calendar day, two exact workbook observation times; no closure inference.
    end=datetime.now(IST).date();future=end;count=0
    while count<60:
        future+=timedelta(days=1)
        if future.weekday()<5:count+=1
    records=[];d=date(1995,1,1)
    while d<=future:
        for t in (time(9,15),time(15,15)):records.append(calculate(datetime.combine(d,t,tzinfo=IST),config,ephe))
        d+=timedelta(days=1)
    source=[{'name':n,'sha256':hashlib.sha256((folder/n).read_bytes()).hexdigest()} for n in names]
    data={'version':VERSION,'config':config,'sources':source,'validation':report,'records':records,
          'historical_through':end.isoformat(),'generated_at':datetime.now(IST).isoformat(),
          'times':['09:15','15:15'],'forecast_saved_from':min(saved).date().isoformat(),'forecast_saved_through':max(saved).date().isoformat(),
          'ephemeris':{n:hashlib.sha256((ephe/n).read_bytes()).hexdigest() for n in ('sepl_18.se1','semo_18.se1')}}
    with gzip.open(OUT/'data.json.gz','wt',encoding='utf8') as f:json.dump(data,f,separators=(',',':'))
    for n in data['ephemeris']:shutil.copyfile(ephe/n,OUT/n)
    print(json.dumps({'records':len(records),'from':records[0]['timestamp'],'through':records[-1]['timestamp'],'validation':report,'compressed_bytes':(OUT/'data.json.gz').stat().st_size}))

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('folder',type=Path);p.add_argument('ephe',type=Path);a=p.parse_args();build(a.folder,a.ephe)
