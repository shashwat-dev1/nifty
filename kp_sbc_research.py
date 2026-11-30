"""Chronological daily KP + SBC experiment; no production approvals or trading claims."""
from pathlib import Path
from datetime import datetime,time
from itertools import product
import json,hashlib,math
import numpy as np,pandas as pd,joblib
from sklearn.pipeline import make_pipeline
from sklearn.feature_extraction import DictVectorizer
from sklearn.preprocessing import StandardScaler
from sklearn.linear_model import LogisticRegression
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import accuracy_score,balanced_accuracy_score,log_loss,brier_score_loss,confusion_matrix
from kp_engine import KPChart,IST
from sbc_api import compute,dataset
from sbc_engine import GRAHAS,interactions,VERSION as SBC_VERSION
from historical import MODEL as KP_VERSION
from sbc_pattern_search import load,bootstrap_interval,episodes

OUT=Path(__file__).resolve().parent/'archive/kp-sbc-research'
POLICY={'version':'kp-sbc-daily-1','target':'Official daily close > same-day open (UP), otherwise DOWN; exact flat outcomes excluded',
 'training':'2021–2023','validation':'2024','later_evaluation':'2025–2026; previously examined, not an untouched test',
 'selection_metric':'validation log loss, then fixed variant order','confidence_thresholds':[.55,.60,.65,.70,.75,.80],
 'minimum_validation_selective_days':30,'minimum_validation_selective_episodes':10,'validation_selective_accuracy':.70,
 'minimum_later_selective_days':50,'minimum_later_days_per_year':15,'bootstrap':'5-day moving blocks, 5000 replicates',
 'seed':20261130,'status':'Exploratory, unapproved. Raw model probabilities are not certified as calibrated.'}

def feature_row(day):
    """Only astronomical inputs; both observation times are calculable before the day."""
    kp={};sbc={};scores={}
    for label,hour in [('AM',time(9,15)),('PM',time(15,15))]:
        when=datetime.combine(day,hour,IST)
        r=compute(when)
        # SBC explicitly uses true nodes. KP keeps its verified mean-node configuration.
        k=KPChart(when).calculate()
        for key,value in k['ruling_planets'].items():kp[label+' lord '+key]=value
        kp[label+' score']=k['kp_score']
        for key,value in k['components'].items():kp[label+' '+key]=value
        sbc[label+' phase']='waxing' if (r['longitudes'][1]-r['longitudes'][0])%360<180 else 'waning'
        hits,matrix,_=interactions(r['nakshatras'],r['retrograde'],dataset()['config'])
        for i,name in enumerate(GRAHAS):
            prefix=label+' '+name+' '
            sbc[prefix+'nakshatra']=r['nakshatras'][i];sbc[prefix+'longitude']=r['longitudes'][i]
            sbc[prefix+'speed']=r['speeds'][i];sbc[prefix+'retrograde']=int(r['retrograde'][i])
            sbc[prefix+'reference score']=r['scores'][i]
            # Preserve the components hidden by a net-zero reference score.
            for key,target in [('front',dataset()['config']['vedha'][r['nakshatras'][i]][0]),('diagonal1',dataset()['config']['vedha'][r['nakshatras'][i]][1]),('diagonal2',dataset()['config']['vedha'][r['nakshatras'][i]][2]),('shared',r['nakshatras'][i])]:
                sbc[prefix+'Chandra '+key+' hit']=int(i!=1 and target==r['nakshatras'][1])
            sbc[prefix+'Chandra signed effect']=matrix[i][1]
        sbc[label+' positive contribution to Chandra']=sum(max(0,matrix[i][1]) for i in range(9))
        sbc[label+' negative contribution to Chandra']=sum(min(0,matrix[i][1]) for i in range(9))
        scores[label]={'kp':k['kp_score'],'sbc_moon':r['scores'][1],'sbc_average':sum(r['scores'])/9}
    kp['score change']=kp['PM score']-kp['AM score']
    for name in GRAHAS:
        sbc[name+' reference score change']=sbc['PM '+name+' reference score']-sbc['AM '+name+' reference score']
        sbc[name+' changed nakshatra']=int(sbc['AM '+name+' nakshatra']!=sbc['PM '+name+' nakshatra'])
    combined={**{'KP '+k:v for k,v in kp.items()},**{'SBC '+k:v for k,v in sbc.items()}}
    combined['AM score signs agree']=int(np.sign(scores['AM']['kp'])==np.sign(scores['AM']['sbc_moon']) and scores['AM']['kp']!=0)
    combined['AM KP score x Moon positive contribution']=scores['AM']['kp']*sbc['AM positive contribution to Chandra']
    combined['AM KP score x Moon negative contribution']=scores['AM']['kp']*sbc['AM negative contribution to Chandra']
    return {'KP-only':kp,'SBC-only':sbc,'Combined':combined},scores

def variants():
    return [('logistic_C0.1',make_pipeline(DictVectorizer(sparse=False),StandardScaler(),LogisticRegression(C=.1,max_iter=1500,random_state=POLICY['seed']))),
            ('logistic_C1',make_pipeline(DictVectorizer(sparse=False),StandardScaler(),LogisticRegression(C=1,max_iter=1500,random_state=POLICY['seed']))),
            ('forest_depth3',make_pipeline(DictVectorizer(sparse=False),RandomForestClassifier(n_estimators=200,max_depth=3,min_samples_leaf=20,n_jobs=1,random_state=POLICY['seed']))),
            ('forest_depth6',make_pipeline(DictVectorizer(sparse=False),RandomForestClassifier(n_estimators=200,max_depth=6,min_samples_leaf=20,n_jobs=1,random_state=POLICY['seed'])))]

def metrics(y,p):
    if not len(y):return {'n':0}
    pred=(p>=.5).astype(int)
    return {'n':len(y),'up':int(y.sum()),'down':int(len(y)-y.sum()),'accuracy':float(accuracy_score(y,pred)),
            'balanced_accuracy':float(balanced_accuracy_score(y,pred)),'log_loss':float(log_loss(y,np.column_stack([1-p,p]),labels=[0,1])),
            'brier':float(brier_score_loss(y,p)),'confusion_matrix_down_up':confusion_matrix(y,pred,labels=[0,1]).tolist()}

def select_variant(candidates):
    return min(range(len(candidates)),key=lambda i:(candidates[i]['validation']['log_loss'],i))

def select_threshold(y,p):
    results=[]
    for threshold in POLICY['confidence_thresholds']:
        active=np.maximum(p,1-p)>=threshold;ix=np.flatnonzero(active)
        accuracy=float(((p[ix]>=.5)==y[ix]).mean()) if len(ix) else None
        eligible=bool(len(ix)>=30 and episodes(ix)>=10 and accuracy>=.7)
        results.append({'threshold':threshold,'n':len(ix),'episodes':int(episodes(ix)),'accuracy':accuracy,'eligible':eligible})
    good=[r for r in results if r['eligible']]
    return (min(good,key=lambda r:r['threshold'])['threshold'] if good else None),results

def evaluate_fixed(p,y,test,dates,base_direction,comparisons=3):
    active=np.ones(len(test));correct=((p>=.5)==y[test]).astype(float);baseline=(y[test]==base_direction).astype(float)
    return {**metrics(y[test],p),**bootstrap_interval(correct,baseline,active,test,comparisons),
            'yearly':{str(year):metrics(y[test][np.char.startswith(dates[test],str(year))],p[np.char.startswith(dates[test],str(year))]) for year in (2025,2026)}}

def run(path):
    OUT.mkdir(parents=True,exist_ok=True)
    policy=json.dumps(POLICY,sort_keys=True,indent=2);(OUT/'policy.json').write_text(policy)
    rows,rejected=load(path);dates=np.array([str(r['Date'].date()) for r in rows]);y=np.array([int(r['Close']>r['Open']) for r in rows])
    train=np.flatnonzero(dates<='2023-12-31');val=np.flatnonzero((dates>'2023-12-31')&(dates<='2024-12-31'));test=np.flatnonzero(dates>'2024-12-31')
    families={k:[] for k in ('KP-only','SBC-only','Combined')};raw=[]
    for row in rows:
        f,scores=feature_row(row['Date'].date());raw.append(scores)
        for family in families:families[family].append(f[family])
    baseline_probability=float(y[train].mean());base_direction=int(baseline_probability>=.5)
    selected=[];all_candidates=[]
    # Only train and validation outcomes select models/thresholds; no fit/refit on later outcomes.
    for family,x in families.items():
        candidates=[]
        for name,model in variants():
            model.fit([x[i] for i in train],y[train]);p=model.predict_proba([x[i] for i in val])[:,1]
            row={'family':family,'variant':name,'validation':metrics(y[val],p)}
            candidates.append(row);all_candidates.append(row)
            joblib.dump(model,OUT/(family+'_'+name+'.joblib'))
        index=select_variant(candidates);chosen=candidates[index];name=chosen['variant'];model=joblib.load(OUT/(family+'_'+name+'.joblib'))
        vp=model.predict_proba([x[i] for i in val])[:,1];threshold,thresholds=select_threshold(y[val],vp)
        selected.append({**chosen,'threshold':threshold,'threshold_review':thresholds,'artifact':family+'_'+name+'.joblib'})
        print('Selected on validation:',family,name,'log loss',round(chosen['validation']['log_loss'],4),'qualified threshold',threshold,flush=True)
    (OUT/'frozen_selection.json').write_text(json.dumps(selected,indent=2))
    results=[];predictions=[];all_probabilities={}
    for chosen in selected:
        family=chosen['family'];model=joblib.load(OUT/chosen['artifact']);x=families[family]
        p=model.predict_proba([x[i] for i in test])[:,1];all_probabilities[family]=p
        row={**chosen,'later':evaluate_fixed(p,y,test,dates,base_direction)}
        if chosen['threshold'] is not None:
            active=(np.maximum(p,1-p)>=chosen['threshold']).astype(float);correct=active*((p>=.5)==y[test]);base=active*(y[test]==base_direction)
            mask=active.astype(bool);n=int(active.sum())
            yearly={str(year):metrics(y[test][mask&np.char.startswith(dates[test],str(year))],p[mask&np.char.startswith(dates[test],str(year))]) for year in (2025,2026)}
            selective={**metrics(y[test][mask],p[mask]),'coverage':n/len(test),'yearly':yearly}
            if n:selective.update(bootstrap_interval(correct,base,active,test,3))
            selective['supported_70_percent']=bool(n>=50 and selective['accuracy']>=.7 and all(v.get('n',0)>=15 and v.get('accuracy',0)>=.7 for v in yearly.values()) and selective['familywise_baseline_lift_lower']>0)
            row['selective']=selective
        else:row['selective']={'status':'Unavailable: no confidence threshold passed the predeclared validation requirements.'}
        results.append(row)
        for j,i in enumerate(test):predictions.append({'date':dates[i],'family':family,'variant':chosen['variant'],'probability_up_uncalibrated':p[j],'predicted_up':bool(p[j]>=.5),'actual_up':bool(y[i]),'open':rows[i]['Open'],'close':rows[i]['Close'],'selected_for_selective_forecast':bool(chosen['threshold'] is not None and max(p[j],1-p[j])>=chosen['threshold'])})
        print(family,'later accuracy',round(row['later']['accuracy'],4),'balanced',round(row['later']['balanced_accuracy'],4),flush=True)
    # Fixed sign-agreement hypotheses: zero remains neutral and abstains.
    agreements=[]
    for reference in ('sbc_moon','sbc_average'):
        kp=np.array([np.sign(raw[i]['AM']['kp']) for i in test]);sbc=np.array([np.sign(raw[i]['AM'][reference]) for i in test]);mask=(kp==sbc)&(kp!=0)
        pred=(kp>0).astype(int);active=mask.astype(float);correct=active*(pred==y[test]);base=active*(y[test]==base_direction);n=int(mask.sum())
        result={'name':'AM KP sign agrees with '+reference,'n':n,'coverage':n/len(test),'accuracy':float(correct.sum()/n) if n else None,
                'yearly':{str(year):{'n':int((mask&np.char.startswith(dates[test],str(year))).sum()),'accuracy':float((pred[mask&np.char.startswith(dates[test],str(year))]==y[test][mask&np.char.startswith(dates[test],str(year))]).mean()) if (mask&np.char.startswith(dates[test],str(year))).any() else None} for year in (2025,2026)}}
        if n:result.update(bootstrap_interval(correct,base,active,test,2))
        agreements.append(result)
        for j,i in enumerate(test):predictions.append({'date':dates[i],'family':result['name'],'predicted_up':bool(pred[j]) if mask[j] else None,'actual_up':bool(y[i]),'open':rows[i]['Open'],'close':rows[i]['Close'],'selected_for_selective_forecast':bool(mask[j])})
    # Paired uncertainty for added SBC value on identical later dates.
    p=all_probabilities['Combined'];k=all_probabilities['KP-only'];s=all_probabilities['SBC-only'];paired={}
    for name,other in [('versus_KP',k),('versus_SBC',s)]:
        interval=bootstrap_interval(((p>=.5)==y[test]).astype(float),((other>=.5)==y[test]).astype(float),np.ones(len(test)),test,2)
        paired[name]={'accuracy_difference':float(accuracy_score(y[test],p>=.5)-accuracy_score(y[test],other>=.5)),'familywise_lift_lower':interval['familywise_baseline_lift_lower']}
    artifacts={f.name:hashlib.sha256(f.read_bytes()).hexdigest() for f in OUT.glob('*.joblib')}
    import sklearn,sys
    schema={family:sorted(x[0].keys()) for family,x in families.items()}
    fingerprint=hashlib.sha256(json.dumps({'dates':dates[train].tolist(),'targets':y[train].tolist(),'features':{family:[x[i] for i in train] for family,x in families.items()}},sort_keys=True).encode()).hexdigest()
    report={'policy':POLICY,'policy_sha256':hashlib.sha256(policy.encode()).hexdigest(),'kp_version':KP_VERSION,'sbc_version':SBC_VERSION,
            'training_fingerprint':fingerprint,'training_first_date':str(dates[train[0]]),'training_last_date':str(dates[train[-1]]),
            'feature_schema':schema,'software_versions':{'python':sys.version.split()[0],'scikit_learn':sklearn.__version__,'numpy':np.__version__},
            'source_sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'samples':{'train':len(train),'validation':len(val),'later':len(test)},
            'exclusions':rejected,'baseline':evaluate_fixed(np.full(len(test),baseline_probability),y,test,dates,base_direction),
            'all_validation_candidates':all_candidates,'results':results,'sign_agreement_rules':agreements,'paired_comparison':paired,'artifact_checksums':artifacts,
            'limitations':['Previously examined 2025/2026 are exploratory later-period comparisons, not new untouched evaluation.','Workbooks and daily archive cross-checks retain source-authenticity limitations.','SBC direction-dependent classical Vedha remains unverified; diagonal labels are preserved without reinterpretation.','Raw classifier probabilities are not calibrated future chances.','A frozen 5-day block bootstrap approximates dependence; it cannot fully account for long transits.','Daily outcomes do not prove the sequence of intraday price movements.','KP mean nodes and SBC true nodes are intentionally retained in their separate engines.','No production approval, scheduler or deployed UI changed.']}
    (OUT/'report.json').write_text(json.dumps(report,indent=2));pd.DataFrame(predictions).to_csv(OUT/'later_predictions.csv',index=False)
    render(report)
    print(json.dumps({'samples':report['samples'],'baseline_accuracy':report['baseline']['accuracy'],'agreements':agreements,'paired':paired},indent=2))
    return report

def render(report):
    import html
    rows=[{'Model':'Training-majority baseline','Later accuracy':report['baseline']['accuracy'],'Balanced accuracy':report['baseline']['balanced_accuracy'],'Log loss':report['baseline']['log_loss'],'Brier':report['baseline']['brier'],'2025 accuracy':report['baseline']['yearly']['2025']['accuracy'],'2026 accuracy':report['baseline']['yearly']['2026']['accuracy']}]
    for r in report['results']:
        l=r['later'];rows.append({'Model':r['family'],'Later accuracy':l['accuracy'],'Balanced accuracy':l['balanced_accuracy'],'Log loss':l['log_loss'],'Brier':l['brier'],'2025 accuracy':l['yearly']['2025']['accuracy'],'2026 accuracy':l['yearly']['2026']['accuracy']})
    table=pd.DataFrame(rows)
    for col in ['Later accuracy','Balanced accuracy','2025 accuracy','2026 accuracy']:table[col]=table[col].map(lambda x:f'{x:.1%}')
    agreements=pd.DataFrame([{'Rule':r['name'].replace('AM KP sign agrees with sbc_moon','Morning KP agrees with SBC Chandra reference').replace('AM KP sign agrees with sbc_average','Morning KP agrees with SBC all-graha average'),
                             'Sessions':r['n'],'Coverage':f"{r['coverage']:.1%}",'Accuracy':f"{r['accuracy']:.1%}" if r['accuracy'] is not None else 'Unavailable',
                             '95% block interval':f"{r['accuracy_ci_95'][0]:.1%}–{r['accuracy_ci_95'][1]:.1%}" if r['n'] else 'Unavailable'} for r in report['sign_agreement_rules']])
    value='<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>KP + SBC daily study</title><style>body{font:15px/1.7 Segoe UI,Arial;background:#f3f5f7;color:#2d4256;margin:0}main{max-width:1200px;margin:auto;padding:40px 24px}h1{font-size:34px;line-height:1.2}h2{font-size:20px}section{background:white;border:1px solid #dce4e9;border-radius:9px;padding:24px;margin:22px 0}.eyebrow{font-size:12px;color:#427e6f;letter-spacing:2px}p{color:#657a8c}.scroll{overflow:auto}table{border-collapse:collapse;font-size:13px;width:100%}th,td{padding:12px;border-bottom:1px solid #e3e9ee;text-align:left;white-space:nowrap}th{background:#f2f6f8}.cards{display:flex;gap:16px;flex-wrap:wrap}.cards article{padding:20px;border:1px solid #dce4e9;border-radius:8px;background:#fff;flex:1;min-width:180px}.cards strong{display:block;font-size:28px}</style><main><p class="eyebrow">KP + SBC / RESEARCH</p><h1>Does combining the systems help?</h1><p>Same daily NIFTY outcomes, same dates, separate verified astronomical configurations. The target is daily close versus open.</p><div class="cards"><article>Training days<strong>'+str(report['samples']['train'])+'</strong>2021–2023</article><article>Validation days<strong>'+str(report['samples']['validation'])+'</strong>2024</article><article>Later evaluation days<strong>'+str(report['samples']['later'])+'</strong>2025–2026 · previously examined</article></div><section><h2>Daily direction comparison</h2><div class="scroll">'+table.round(4).to_html(index=False)+'</div><p>Four fixed candidate models per feature family; validation log loss selects one. Each fitted model uses only 2021–2023. Every later prediction is saved for audit.</p></section><section><h2>Agreeing-score rules</h2><div class="scroll">'+agreements.round(4).to_html(index=False)+'</div><p>Only nonzero agreeing signs predict; zero is neutral and abstains. Reported accuracy applies only to the covered dates.</p></section><section><h2>Selective forecasts at 70% validation accuracy</h2>'+''.join('<p><b>'+html.escape(r['family'])+':</b> '+html.escape(str(r['selective']))+'</p>' for r in report['results'])+'</section><section><h2>What the experiment preserves</h2><p>Individual front, diagonal and shared-nakshatra hits remain separate. Positive and negative Chandra contributions remain separate even when the net is zero. Afternoon astronomy is calculable in advance; no afternoon market observation enters features. KP and SBC scores are not simply added as if their units were interchangeable.</p><p>'+html.escape(' '.join(report['limitations']))+'</p></section></main>'
    for row in report['results']:
        selective=row['selective']
        display=selective.get('status') or f"Accuracy {selective.get('accuracy',0):.1%}, coverage {selective.get('coverage',0):.1%}, {selective.get('n',0)} sessions."
        value=value.replace(html.escape(str(selective)),html.escape(display))
    (OUT/'summary.html').write_text(value,encoding='utf8')

if __name__=='__main__':run(Path(r'C:/Users/OMEN/Downloads/SBC/Results/SBC Nifty 50 Vedha Backtest.xlsx'))
