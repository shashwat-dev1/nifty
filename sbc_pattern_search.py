"""Frozen-split exploratory SBC subset search. Never approves production models.

2025/26 were examined in earlier work: later evaluation here is not a new untouched test.
Only the 2021–23 / 2024 portions select rules. All selected rules and failed rules are retained.
"""
from pathlib import Path
from itertools import combinations
from collections import defaultdict,Counter
import json,hashlib,math
import numpy as np,pandas as pd,duckdb,openpyxl
from sbc_api import dataset,compute
from sbc_engine import GRAHAS
from historical import DB
from datetime import datetime,time
from zoneinfo import ZoneInfo

OUT=Path(__file__).resolve().parent/'archive/sbc/pattern-search'
POLICY={'version':'sbc-exploration-1','target':'official daily close minus same-day open; strictly binary, exact flats excluded',
 'train_end':'2023-12-31','validation_end':'2024-12-31','later_years':[2025,2026],
 'minimum_train_days':40,'minimum_validation_days':15,'minimum_train_episodes':10,'minimum_validation_episodes':3,
 'selection_train_accuracy':.70,'selection_validation_accuracy':.70,'minimum_later_days':50,'minimum_later_days_per_year':15,
 'required_later_accuracy':.70,'bootstrap_replicates':5000,'block_days':5,'seed':20261130,
 'families':['incoming_chandra_contacts_am_pm','reference_net_scores_am_pm','nakshatra_motion_am_pm'],
 'status':'Exploratory only. Previously examined 2025/2026 periods; future prospective confirmation required.',
 'source_rule':'Daily OHLC must reconcile to an existing NSE via PowerNSE archive record within 0.11 points. This is cross-source agreement, not full authenticity certification.'}
SANSKRIT={'Sun':'Surya','Moon':'Chandra','Mars':'Mangal','Mercury':'Budh','Jupiter':'Guru','Venus':'Shukra','Saturn':'Shani','Rahu':'Rahu','Ketu':'Ketu'}

def subsets():return [c for n in range(1,10) for c in combinations(range(9),n)]

def episodes(indices):
    return sum(i==0 or n!=indices[i-1]+1 for i,n in enumerate(indices))

def rule_groups(features,indices,subset):
    groups=defaultdict(list)
    for i in indices:groups[tuple(features[i][j] for j in subset)].append(int(i))
    return groups

def select_rules(features,outcomes,train,validation):
    selected=[];all_rules=[]
    for subset in subsets():
        tg=rule_groups(features,train,subset);vg=rule_groups(features,validation,subset)
        for key,ix in tg.items():
            if len(ix)<POLICY['minimum_train_days']:continue
            up=float(outcomes[ix].mean());direction=int(up>.5);acc=max(up,1-up)
            if acc<POLICY['selection_train_accuracy']:continue
            vi=vg.get(key,[]);v=float((outcomes[vi]==direction).mean()) if vi else None
            reason=[]
            if episodes(ix)<POLICY['minimum_train_episodes']:reason.append('insufficient training episodes')
            if len(vi)<POLICY['minimum_validation_days']:reason.append('insufficient validation days')
            if episodes(vi)<POLICY['minimum_validation_episodes']:reason.append('insufficient validation episodes')
            if v is None or v<POLICY['selection_validation_accuracy']:reason.append('validation below 70%')
            rule={'subset':list(subset),'key':key,'direction':direction,'train_n':len(ix),'train_accuracy':acc,
                  'train_episodes':episodes(ix),'validation_n':len(vi),'validation_accuracy':v,
                  'validation_episodes':episodes(vi),'selection':'REJECTED' if reason else 'SELECTED','reason':reason}
            all_rules.append(rule)
            if not reason:selected.append(rule)
    return selected,all_rules

def load(path):
    w=openpyxl.load_workbook(path,read_only=True,data_only=True)
    stream=w['Daily Data'].iter_rows(values_only=True);header=next(stream);rows=[dict(zip(header,r)) for r in stream]
    c=duckdb.connect(str(DB),read_only=True)
    source=c.execute("select day,open,high,low,close from daily where instrument='NIFTY 50' and provider='NSE via PowerNSE'").fetchall();c.close()
    archive=defaultdict(list)
    for d,*values in source:archive[str(d)[:10]].append(values)
    keep=[];rejected=[]
    for row in rows:
        d=str(row['Date'].date());candidates=archive.get(d,[])
        if not any(all(abs(float(v)-row[k])<=.11 for v,k in zip(values,['Open','High','Low','Close'])) for values in candidates):
            rejected.append({'date':d,'reason':'no NSE via PowerNSE comparison record' if not candidates else 'OHLC source disagreement'});continue
        if row['Close']==row['Open']:
            rejected.append({'date':d,'reason':'flat open-to-close outcome'});continue
        keep.append(row)
    w.close();return keep,rejected

def features_for(rows):
    families={key:[] for key in POLICY['families']};ist=ZoneInfo('Asia/Kolkata')
    for row in rows:
        observations=[]
        for hour in (time(9,15),time(15,15)):
            when=datetime.combine(row['Date'].date(),hour,ist)
            r=compute(when)
            from sbc_engine import interactions
            hits,matrix,scores=interactions(r['nakshatras'],r['retrograde'],dataset()['config'])
            # Phase known from astronomical Sun/Moon elongation, not market outcomes.
            phase=1 if (r['longitudes'][1]-r['longitudes'][0])%360<180 else -1
            observations.append((r,matrix,phase))
        a,am,phase=observations[0];p,pm,_=observations[1]
        families['incoming_chandra_contacts_am_pm'].append(tuple(
            ('phase',phase,a['nakshatras'][1],p['nakshatras'][1]) if j==1 else (am[j][1],pm[j][1]) for j in range(9)))
        families['reference_net_scores_am_pm'].append(tuple((a['scores'][j],p['scores'][j]) for j in range(9)))
        families['nakshatra_motion_am_pm'].append(tuple((a['nakshatras'][j],a['retrograde'][j],p['nakshatras'][j],p['retrograde'][j]) for j in range(9)))
    return families

def bootstrap_interval(correct,baseline,active,days,candidates):
    rng=np.random.default_rng(POLICY['seed']);n=len(days);b=POLICY['block_days'];reps=POLICY['bootstrap_replicates']
    starts=rng.integers(0,n,size=(reps,math.ceil(n/b)))
    sampled=((starts[:,:,None]+np.arange(b))%n).reshape(reps,-1)[:,:n]
    denom=active[sampled].sum(axis=1);ok=denom>0
    acc=correct[sampled].sum(axis=1)[ok]/denom[ok]
    lift=(correct-baseline)[sampled].sum(axis=1)[ok]/denom[ok]
    alpha=.05/max(1,candidates)
    return {'accuracy_ci_95':np.quantile(acc,[.025,.975]).tolist(),
            'familywise_accuracy_lower':float(np.quantile(acc,alpha/2)),
            'familywise_baseline_lift_lower':float(np.quantile(lift,alpha/2)),
            'bootstrap_valid_replicates':int(ok.sum())}

def run(path):
    OUT.mkdir(parents=True,exist_ok=True)
    # Policy is written before loading outcomes or inspecting later-period predictions.
    policy=json.dumps(POLICY,sort_keys=True,indent=2);(OUT/'policy.json').write_text(policy)
    rows,rejected=load(path);dates=np.array([str(r['Date'].date()) for r in rows]);y=np.array([int(r['Close']>r['Open']) for r in rows]);points=np.array([r['Close']-r['Open'] for r in rows])
    train=np.flatnonzero(dates<='2023-12-31');validation=np.flatnonzero((dates>'2023-12-31')&(dates<='2024-12-31'));test=np.flatnonzero(dates>'2024-12-31')
    base_direction=int(y[train].mean()>.5);features=features_for(rows);selected=[];all_rules=[]
    for family,f in features.items():
        rules,records=select_rules(f,y,train,validation)
        for r in records:r['family']=family
        selected.extend(rules);all_rules.extend(records)
        print(family,'subsets',511,'train>=70% cells',len(records),'validation-qualified',len(rules),flush=True)
    # Freeze candidate identities before reading their later-period outcomes.
    frozen=json.dumps(selected,sort_keys=True);(OUT/'frozen_candidates.json').write_text(frozen)
    prediction_rows=[];results=[]
    for number,rule in enumerate(selected):
        ix=[int(i) for i in test if tuple(features[rule['family']][i][j] for j in rule['subset'])==rule['key']]
        active=np.isin(test,ix).astype(float);correct=active*(y[test]==rule['direction']);baseline=active*(y[test]==base_direction)
        yearly={str(year):{'n':sum(dates[i].startswith(str(year)) for i in ix),
                         'accuracy':float(np.mean([y[i]==rule['direction'] for i in ix if dates[i].startswith(str(year))])) if any(dates[i].startswith(str(year)) for i in ix) else None} for year in (2025,2026)}
        n=len(ix);accuracy=float(correct.sum()/n) if n else None
        row={**rule,'id':number,'grahas':[GRAHAS[i] for i in rule['subset']],'later_n':n,'later_episodes':episodes(ix),
             'later_accuracy':accuracy,'coverage':n/len(test),'yearly':yearly,'baseline_accuracy':float(baseline.sum()/n) if n else None,
             'average_signed_points':float(points[ix].mean()) if n else None}
        if n:row.update(bootstrap_interval(correct,baseline,active,test,len(selected)))
        sufficient=n>=POLICY['minimum_later_days'] and all(v['n']>=POLICY['minimum_later_days_per_year'] for v in yearly.values())
        row['supported_later_70_percent']=bool(sufficient and accuracy>=.7 and all(v['accuracy']>=.7 for v in yearly.values()) and row['familywise_baseline_lift_lower']>0)
        row['future_validated']=False
        for i in ix:prediction_rows.append({'id':number,'date':dates[i],'predicted':'UP' if rule['direction'] else 'DOWN','actual':'UP' if y[i] else 'DOWN','correct':bool(y[i]==rule['direction']),'open':rows[i]['Open'],'close':rows[i]['Close'],'points':points[i]})
        results.append(row)
    report={'policy':POLICY,'policy_sha256':hashlib.sha256(policy.encode()).hexdigest(),
      'source_sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'families':3,'subsets_per_family':511,'total_subset_definitions':1533,
      'samples':{'train':len(train),'validation':len(validation),'later':len(test)},'rejected_market_days':rejected,
      'training_70_percent_cells':len(all_rules),'validation_qualified_rules':len(selected),'supported_later_70_percent':sum(r['supported_later_70_percent'] for r in results),
      'results':results,'limitations':['Later years previously examined in project; no untouched future evaluation.','Workbook grid/weights, not independently certified classical motion-specific SBC.','Daily OHLC cannot reveal intraday movement order.','Source agreement does not prove full data authenticity.','Five-day bootstrap approximates dependence; slow-transit regimes may persist much longer.','Many rules overlap, and subset patterns can be redundant. No causal graha dominance follows.']}
    (OUT/'report.json').write_text(json.dumps(report,indent=2))
    (OUT/'all_training_candidates.json').write_text(json.dumps(all_rules))
    pd.DataFrame(prediction_rows).to_csv(OUT/'later_predictions.csv',index=False)
    render(report)
    print(json.dumps({k:v for k,v in report.items() if k not in ['policy','results','rejected_market_days','limitations']},indent=2))
    print('Later candidates:',json.dumps([{k:r[k] for k in ['id','grahas','later_n','later_accuracy','yearly','supported_later_70_percent']} for r in results]))
    return report

def render(report):
    import html
    cards=[('Subset definitions',report['total_subset_definitions']),('Validation-qualified rules',report['validation_qualified_rules']),('Supported later 70% rules',report['supported_later_70_percent'])]
    rows=[]
    for r in report['results']:
        rows.append({'Grahas':', '.join(r['grahas']),'Features':r['family'],'Direction':'UP' if r['direction'] else 'DOWN','Train n':r['train_n'],'Validation n':r['validation_n'],'Validation accuracy':r['validation_accuracy'],'Later n':r['later_n'],'Later accuracy':r['later_accuracy'],'Coverage':r['coverage'],'2025':str(r['yearly']['2025']),'2026':str(r['yearly']['2026']),'Supported':r['supported_later_70_percent']})
    table=pd.DataFrame(rows).round(4).to_html(index=False) if rows else '<p>No rule passed the predeclared training and validation requirements.</p>'
    value='<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>SBC conditional-pattern study</title><style>body{font:15px/1.65 Segoe UI,Arial;background:#f3f5f7;color:#283e50;margin:0}main{max-width:1200px;margin:auto;padding:42px 24px}h1{font-size:32px;line-height:1.2}h2{font-size:20px}section{background:white;border:1px solid #dce4e9;border-radius:9px;padding:24px;margin:20px 0}.cards{display:flex;gap:16px;flex-wrap:wrap}.cards div{flex:1;min-width:180px;border:1px solid #dce4e9;border-radius:8px;padding:20px;background:white}.cards strong{display:block;font-size:32px}.eyebrow{color:#478070;font-size:12px;letter-spacing:2px}table{border-collapse:collapse;font-size:12px}td,th{padding:10px;border-bottom:1px solid #e4eaee;text-align:left;white-space:nowrap}th{background:#f2f6f8}.scroll{overflow:auto}small,p{color:#667b8a}</style><main><p class="eyebrow">SBC / DAILY RESEARCH</p><h1>Can a selective graha pattern reach 70%?</h1><p>One observation per market day. Known astronomical configurations at 09:15 and 15:15; direction means official daily close versus same-day open. No future market prices enter selection.</p><div class="cards">'+''.join('<div>'+html.escape(label)+'<strong>'+str(n)+'</strong></div>' for label,n in cards)+'</div><section><h2>What was tested</h2><p>All 511 nonempty graha subsets in three feature families: incoming Chandra contacts, per-reference net scores, and nakshatra/motion configurations. 2021–2023 selects training patterns; 2024 filters them. Every qualifying rule is then evaluated once on the already-examined 2025–2026 research period.</p><p>Training requires ≥40 days, ≥10 separate episodes and ≥70% accuracy. Validation requires ≥15 days, ≥3 episodes and ≥70%. Later support requires ≥50 days, ≥15 in each year, ≥70% in each year, and a positive multiplicity-adjusted paired baseline difference.</p><p>Samples: '+html.escape(str(report['samples']))+'. Excluded days without an agreeing NSE via PowerNSE OHLC comparison, or flat outcomes: '+str(len(report['rejected_market_days']))+'.</p></section><section><h2>All validation-qualified rules</h2><div class="scroll">'+table+'</div></section><section><h2>Limits</h2><p>'+html.escape(' '.join(report['limitations']))+'</p><p>No rule here is approved for live predictions. A 70% historical point estimate is not a 70% guaranteed future probability.</p></section></main>'
    rejected=json.loads((OUT/'all_training_candidates.json').read_text())
    examples=[{'Grahas':', '.join(GRAHAS[i] for i in r['subset']),
               'AM / PM score pattern':str(r['key']),'Predict':'UP' if r['direction'] else 'DOWN',
               'Training':f"{r['train_accuracy']:.1%} ({r['train_n']} days)",
               'Validation':f"{r['validation_accuracy']:.1%} ({r['validation_n']} days)" if r['validation_accuracy'] is not None else 'Unavailable',
               'Decision':'; '.join(r['reason'])} for r in rejected]
    if examples:
        evidence='<section><h2>Why the apparent 70% patterns were rejected</h2><div class="scroll">'+pd.DataFrame(examples).to_html(index=False)+'</div><p>These failed validation. Their later-year results were not used to rescue or select them.</p></section>'
        value=value.replace('<section><h2>Limits</h2>',evidence+'<section><h2>Limits</h2>')
    (OUT/'summary.html').write_text(value,encoding='utf8')

if __name__=='__main__':run(Path(r'C:/Users/OMEN/Downloads/SBC/Results/SBC Nifty 50 Vedha Backtest.xlsx'))
