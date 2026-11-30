"""Bounded alternative-astronomy experiment; saves all choices and later predictions."""
from pathlib import Path
from datetime import datetime,time,timedelta,timezone
from itertools import combinations
import json,hashlib,math
import numpy as np,pandas as pd,duckdb,joblib,swisseph as swe
from kp_engine import IST,julian_day
from historical import DB
from sbc_api import dataset,ROOT as EPHE
from sbc_pattern_search import load,bootstrap_interval
from kp_sbc_research import variants,metrics,select_variant,select_threshold,evaluate_fixed

OUT=Path(__file__).resolve().parent/'archive/alternative-astronomy'
POLICY={'version':'alternative-astronomy-1','train':'2021–2023','validation':'2024','later':'2025–2026, previously examined',
 'target':'official daily close versus same-day open; UP/DOWN, flats excluded',
 'feature_families':['Calendar control','Lunar geometry','Pairwise angles','Motion and ingresses','Panchanga indices','All astronomy','Market context','Market + astronomy'],
 'models':'same four fixed logistic/forest variants as KP/SBC experiment; select validation log loss',
 'selection':'No later outcomes select features, models or thresholds. No refitting after validation.',
 'selective_rule':'fixed 0.55–0.80 probability filters; >=30 validation sessions, >=10 episodes, >=70% validation accuracy',
 'interpretation':'Exploratory associations, not causal planetary effects. Raw probabilities are uncalibrated. No approval changes.',
 'sources':['https://www.astro.com/swisseph/swephprg.htm','https://escholarship.org/uc/item/70z5b0ng'],
 'seed':20261130}
BODIES={'Sun':swe.SUN,'Moon':swe.MOON,'Mercury':swe.MERCURY,'Venus':swe.VENUS,'Mars':swe.MARS,'Jupiter':swe.JUPITER,'Saturn':swe.SATURN}

def separation(a,b):
    d=abs(a-b)%360
    return min(d,360-d)

def snapshot(when):
    from custom_api import ASTRO_LOCK
    dataset() # Validate private ephemeris checksum before using files.
    with ASTRO_LOCK:
        swe.set_ephe_path(str(EPHE));swe.set_sid_mode(swe.SIDM_LAHIRI)
        jd=julian_day(when);ayan=swe.get_ayanamsa_ut(jd);result={}
        for name,body in BODIES.items():
            e,flags=swe.calc_ut(jd,body,swe.FLG_SWIEPH|swe.FLG_SPEED)
            q,qflags=swe.calc_ut(jd,body,swe.FLG_SWIEPH|swe.FLG_SPEED|swe.FLG_EQUATORIAL)
            if not flags&swe.FLG_SWIEPH or not qflags&swe.FLG_SWIEPH:raise ValueError('Swiss fallback rejected')
            result[name]={'longitude':e[0],'latitude':e[1],'distance_au':e[2],'speed':e[3],'declination':q[1],'sidereal':(e[0]-ayan)%360}
    return result

def astronomy_features(day):
    a=snapshot(datetime.combine(day,time(9,15),IST));p=snapshot(datetime.combine(day,time(15,15),IST))
    lunar={};angles={};motion={};pancha={}
    for label,r in [('AM',a),('PM',p)]:
        phase=(r['Moon']['longitude']-r['Sun']['longitude'])%360
        for harmonic in (1,2,3):
            lunar[f'{label} phase sin {harmonic}']=math.sin(math.radians(harmonic*phase))
            lunar[f'{label} phase cos {harmonic}']=math.cos(math.radians(harmonic*phase))
        for name in ('Moon','Sun'):
            for key in ('latitude','declination','distance_au','speed'):lunar[f'{label} {name} {key}']=r[name][key]
        # These are geometry measures, NOT identification of an actual eclipse.
        lunar[label+' new/full alignment distance']=min(separation(phase,0),separation(phase,180))
        lunar[label+' absolute lunar latitude']=abs(r['Moon']['latitude'])
        for first,second in combinations(BODIES,2):
            delta=r[first]['longitude']-r[second]['longitude'];sep=separation(delta,0);key=f'{label} {first}-{second} '
            angles[key+'sin']=math.sin(math.radians(delta));angles[key+'cos']=math.cos(math.radians(delta))
            angles[key+'relative speed']=r[first]['speed']-r[second]['speed']
            for aspect in (0,60,90,120,180):angles[key+f'distance to {aspect}']=abs(sep-aspect)
        for name,v in r.items():
            for key in ('speed','latitude','declination'):motion[f'{label} {name} {key}']=v[key]
            motion[f'{label} {name} absolute speed']=abs(v['speed'])
            motion[f'{label} {name} retrograde']=int(v['speed']<0)
            motion[f'{label} {name} sign']=str(int(v['sidereal']//30))
            motion[f'{label} {name} nakshatra']=str(int(v['sidereal']/(360/27)))
        pancha[label+' tithi']=str(int(phase//12)+1)
        pancha[label+' paksha']='waxing' if phase<180 else 'waning'
        pancha[label+' half-tithi index']=str(int(phase//6))
        pancha[label+' yoga index']=str(int(((r['Sun']['sidereal']+r['Moon']['sidereal'])%360)/(360/27)))
        pancha[label+' Moon nakshatra']=str(int(r['Moon']['sidereal']/(360/27)))
    for name in BODIES:
        motion[name+' speed change']=p[name]['speed']-a[name]['speed']
        motion[name+' crossed station between observations']=int(a[name]['speed']*p[name]['speed']<0)
        motion[name+' changed sign']=int(int(a[name]['sidereal']//30)!=int(p[name]['sidereal']//30))
        motion[name+' changed nakshatra']=int(int(a[name]['sidereal']/(360/27))!=int(p[name]['sidereal']/(360/27)))
    pancha['weekday']=str(day.weekday())
    cal={'weekday':str(day.weekday()),'month':str(day.month)}
    for h in (1,2):
        phase=2*math.pi*(day.timetuple().tm_yday-1)/365.2425
        cal[f'annual sin {h}']=math.sin(h*phase);cal[f'annual cos {h}']=math.cos(h*phase)
    all_astro={**{'lunar '+k:v for k,v in lunar.items()},**{'angle '+k:v for k,v in angles.items()},**{'motion '+k:v for k,v in motion.items()},**{'panchanga '+k:v for k,v in pancha.items()}}
    return {'Calendar control':cal,'Lunar geometry':lunar,'Pairwise angles':angles,'Motion and ingresses':motion,'Panchanga indices':pancha,'All astronomy':all_astro}

def market_features(day,opening,history):
    # Strictly earlier sessions; no same-day high, low, close or afternoon prices.
    past=[r for r in history if r[0]<day]
    if len(past)<21:raise ValueError('Insufficient genuine prior-session history')
    values=np.array([r[1] for r in past[-21:]],dtype=float);returns=np.diff(np.log(values))
    return {'known opening gap':opening/values[-1]-1,'previous 1-session return':values[-1]/values[-2]-1,
            'previous 5-session return':values[-1]/values[-6]-1,'previous 20-session return':values[-1]/values[-21]-1,
            'previous 5-session volatility':float(returns[-5:].std()),'previous 20-session volatility':float(returns.std())}

def run(path):
    OUT.mkdir(parents=True,exist_ok=True);policy=json.dumps(POLICY,sort_keys=True,indent=2);(OUT/'policy.json').write_text(policy)
    rows,rejected=load(path);dates=np.array([str(r['Date'].date()) for r in rows]);y=np.array([int(r['Close']>r['Open']) for r in rows])
    train=np.flatnonzero(dates<='2023-12-31');val=np.flatnonzero((dates>'2023-12-31')&(dates<='2024-12-31'));test=np.flatnonzero(dates>'2024-12-31')
    c=duckdb.connect(str(DB),read_only=True);history=c.execute("select day,close from daily where instrument='NIFTY 50' and provider='NSE via PowerNSE' and close>0 order by day").fetchall();c.close()
    features={k:[] for k in POLICY['feature_families']}
    for row in rows:
        f=astronomy_features(row['Date'].date());m=market_features(row['Date'].date(),row['Open'],history)
        f['Market context']=m;f['Market + astronomy']={**m,**f['All astronomy']}
        for family in features:features[family].append(f[family])
    base_probability=float(y[train].mean());base_direction=int(base_probability>=.5);selected=[];review=[]
    for family,x in features.items():
        candidates=[]
        for name,model in variants():
            model.fit([x[i] for i in train],y[train]);v=model.predict_proba([x[i] for i in val])[:,1]
            item={'family':family,'variant':name,'validation':metrics(y[val],v)};candidates.append(item);review.append(item)
            joblib.dump(model,OUT/(family+'_'+name+'.joblib'))
        chosen=candidates[select_variant(candidates)];artifact=family+'_'+chosen['variant']+'.joblib';model=joblib.load(OUT/artifact)
        vp=model.predict_proba([x[i] for i in val])[:,1];threshold,threshold_review=select_threshold(y[val],vp)
        selected.append({**chosen,'artifact':artifact,'threshold':threshold,'threshold_review':threshold_review})
        print('Validation selection:',family,chosen['variant'],round(chosen['validation']['log_loss'],4),'threshold',threshold,flush=True)
    (OUT/'frozen_selection.json').write_text(json.dumps(selected,indent=2))
    results=[];predictions=[];probabilities={}
    for choice in selected:
        family=choice['family'];model=joblib.load(OUT/choice['artifact']);x=features[family]
        p=model.predict_proba([x[i] for i in test])[:,1];probabilities[family]=p
        later=evaluate_fixed(p,y,test,dates,base_direction,comparisons=len(selected))
        row={**choice,'later':later}
        if choice['threshold'] is not None:
            mask=np.maximum(p,1-p)>=choice['threshold'];active=mask.astype(float)
            result={**metrics(y[test][mask],p[mask]),'coverage':float(mask.mean())}
            if mask.any():result.update(bootstrap_interval(active*((p>=.5)==y[test]),active*(y[test]==base_direction),active,test,len(selected)))
            result['yearly']={str(yr):metrics(y[test][mask&np.char.startswith(dates[test],str(yr))],p[mask&np.char.startswith(dates[test],str(yr))]) for yr in (2025,2026)}
            row['selective']=result
        else:row['selective']={'status':'No threshold passed the predeclared validation requirements.'}
        results.append(row)
        for j,i in enumerate(test):predictions.append({'date':dates[i],'family':family,'probability_up_uncalibrated':p[j],'predicted_up':bool(p[j]>=.5),'actual_up':bool(y[i]),'open':rows[i]['Open'],'close':rows[i]['Close']})
        print('Later:',family,'accuracy',round(later['accuracy'],4),'balanced',round(later['balanced_accuracy'],4),'log loss',round(later['log_loss'],4),flush=True)
    paired=[]
    for family,baseline in [('All astronomy','Calendar control'),('Market + astronomy','Market context')]:
        p=probabilities[family];b=probabilities[baseline]
        uncertainty=bootstrap_interval(((p>=.5)==y[test]).astype(float),((b>=.5)==y[test]).astype(float),np.ones(len(test)),test,2)
        paired.append({'family':family,'baseline':baseline,'accuracy_difference':float(((p>=.5)==y[test]).mean()-((b>=.5)==y[test]).mean()),'familywise_lift_lower':uncertainty['familywise_baseline_lift_lower']})
    report={'policy':POLICY,'policy_sha256':hashlib.sha256(policy.encode()).hexdigest(),'source_sha256':hashlib.sha256(path.read_bytes()).hexdigest(),
            'samples':{'train':len(train),'validation':len(val),'later':len(test)},'excluded_dates':rejected,'candidate_models':review,
            'results':results,'baseline':evaluate_fixed(np.full(len(test),base_probability),y,test,dates,base_direction,comparisons=8),
            'paired_comparisons':paired,'artifact_checksums':{p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in OUT.glob('*.joblib')},
            'training_last_date':str(dates[train[-1]]),'swiss_version':swe.version,
            'limitations':['2025/2026 already examined; this is exploratory later-period evaluation, not untouched confirmation.','Many experiments have now been run on this historical period. No future-prediction success is established.','Ephemeris geometry is measurable; a relationship with market returns is a separate unproven hypothesis.','Dataset provenance and calendar certification retain existing limitations.','Distances and alignments are not evidence of a gravitational mechanism driving prices.','No actual eclipses or solar/geomagnetic activity were tested in this experiment.','Five-day block intervals approximate dependence and do not fully model long planetary transit cycles.','No production deployment, model approval or scheduler changes.']}
    (OUT/'report.json').write_text(json.dumps(report,indent=2));pd.DataFrame(predictions).to_csv(OUT/'later_predictions.csv',index=False);render(report)
    return report

def render(report):
    import html
    table=[]
    for name,l in [('Majority baseline',report['baseline'])]+[(r['family'],r['later']) for r in report['results']]:
        table.append({'Approach':name,'Accuracy':f"{l['accuracy']:.1%}",'Balanced accuracy':f"{l['balanced_accuracy']:.1%}",'Log loss':round(l['log_loss'],4),'Brier':round(l['brier'],4),'2025':f"{l['yearly']['2025']['accuracy']:.1%}",'2026':f"{l['yearly']['2026']['accuracy']:.1%}"})
    value='<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>Alternative astronomy research</title><style>body{margin:0;background:#f3f5f7;color:#2b4254;font:15px/1.7 Segoe UI,Arial}main{max-width:1200px;margin:auto;padding:40px 24px}h1{font-size:34px;line-height:1.2}h2{font-size:20px}.eyebrow{font-size:12px;letter-spacing:2px;color:#427e6f}p{color:#63798b}section{background:white;border:1px solid #dce4e9;border-radius:9px;padding:24px;margin:22px 0}.scroll{overflow:auto}table{width:100%;border-collapse:collapse;font-size:13px}th,td{padding:12px;border-bottom:1px solid #e3e9ee;text-align:left;white-space:nowrap}th{background:#f2f6f8}</style><main><p class="eyebrow">ASTRONOMICAL FEATURES / DAILY NIFTY RESEARCH</p><h1>Looking beyond KP and SBC</h1><p>One fixed experiment: lunar geometry, pairwise angles, motion, ingresses and Panchanga indices. Calendar and market-only controls help check whether astronomical features add information.</p><section><h2>Same daily direction target, same later sessions</h2><div class="scroll">'+pd.DataFrame(table).to_html(index=False)+'</div><p>Training: '+str(report['samples']['train'])+' sessions in 2021–2023. Validation: '+str(report['samples']['validation'])+' in 2024. Later evaluation: '+str(report['samples']['later'])+' in previously examined 2025–2026. Four fixed candidate models per approach; validation log loss selects one. Predictions and model artifacts saved.</p></section><section><h2>Selective 70% validation filters</h2>'+''.join('<p><b>'+html.escape(r['family'])+':</b> '+html.escape(r['selective'].get('status',str(r['selective'])))+'</p>' for r in report['results'])+'</section><section><h2>What these approaches mean</h2><p><b>Lunar:</b> continuous Moon–Sun phase, distance, latitude and declination. <b>Pairwise angles:</b> separations, relative speeds and distances from 0°, 60°, 90°, 120° and 180°. <b>Motion:</b> direct/retrograde speed and changes, plus sign/nakshatra crossings between observations. <b>Panchanga:</b> tithi, paksha, half-tithi index, yoga and Moon nakshatra. Each is calculated at 09:15 and 15:15 from known ephemeris data. No afternoon market price is used as an input.</p><p>Market context uses only the opening gap and earlier-session returns/volatility. Calendar controls use weekday/month and annual seasonal harmonics. Accurate astronomical calculations do not imply accurate market predictions.</p></section><section><h2>Evidence limits</h2><p>'+html.escape(' '.join(report['limitations']))+'</p><p><a href="https://www.astro.com/swisseph/swephprg.htm">Swiss Ephemeris calculation reference</a> · <a href="https://escholarship.org/uc/item/70z5b0ng">Published lunar-phase/return association study</a> (not validation of this NIFTY model).</p></section></main>'
    (OUT/'summary.html').write_text(value,encoding='utf8')

if __name__=='__main__':run(Path(r'C:/Users/OMEN/Downloads/SBC/Results/SBC Nifty 50 Vedha Backtest.xlsx'))
