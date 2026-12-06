"""Deterministically extend the immutable v1 baseline. Python standard library only."""
from pathlib import Path
from datetime import datetime, timedelta
from collections import Counter, defaultdict
import csv, random, json, hashlib, math
ROOT=Path(__file__).resolve().parents[1]; RAW=ROOT/'data/raw'; SC=ROOT/'data/scenario'; CH=ROOT/'data/challenge'; DOC=ROOT/'docs'
rng=random.Random(20261205)
def read(p):
    with p.open(newline='',encoding='utf-8') as f: return list(csv.DictReader(f))
def write(p,rows):
    assert rows
    with p.open('w',newline='',encoding='utf-8') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
def js(p,obj): p.write_text(json.dumps(obj,indent=2)+'\n',encoding='utf-8')
def dt(s): return datetime.fromisoformat(s)
def ts(x): return x.isoformat(sep=' ',timespec='seconds')
def n(x,k): return int(x[k])
base_names=['production_records','downtime_records','products','operators','production_lines','shifts','downtime_causes']
hashes={name+'.csv':hashlib.sha256((RAW/(name+'.csv')).read_bytes()).hexdigest() for name in base_names}
p=read(RAW/'production_records.csv'); d=read(RAW/'downtime_records.csv'); pm={r['production_id']:r for r in p}; dm={r['downtime_id']:r for r in d}; byrun=defaultdict(list)
for r in d: byrun[r['production_id']].append(r)
# Conservative explicit classification: D02/D08 are confirmed by simulation, other events are not.
maint=[]
components={'D02':[('Sealing jaw','Heater element failure','Replace heater element'),('Temperature controller','Temperature control fault','Repair controller'),('Sealing jaw','Jaw actuator fault','Repair actuator')], 'D08':[('Photoeye sensor','Sensor failure','Replace sensor'),('Sensor wiring','Electrical connection fault','Repair wiring')]}
for e in d:
    if e['reason_code'] not in components: continue
    total=n(e,'downtime_min'); wait=rng.randint(1,max(1,total//4)); verify=rng.randint(1,max(1,total//5)); repair=total-wait-verify
    start=dt(e['start_time']); rs=start+timedelta(minutes=wait); re=rs+timedelta(minutes=repair)
    comp,mode,action=rng.choice(components[e['reason_code']]); run=pm[e['production_id']]
    maint.append(dict(maintenance_id=f'MNT-{len(maint)+1:06d}',downtime_id=e['downtime_id'],line_id=run['line_id'],component_name=comp,failure_mode=mode,failure_start_time=e['start_time'],repair_start_time=ts(rs),repair_end_time=ts(re),production_resume_time=e['end_time'],response_time_min=wait,repair_duration_min=repair,verification_time_min=verify,restoration_duration_min=total,maintenance_action=action,maintenance_type='Corrective',failure_confirmed=1))
write(RAW/'maintenance_records.csv',maint)
reasons=[('R01','Underweight'),('R02','Overweight'),('R03','Poor sealing'),('R04','Damaged sachet'),('R05','Coding defect')]
write(RAW/'reject_causes.csv',[dict(reject_code=c,reject_cause=t) for c,t in reasons])
reject=[]
for r in p:
    rid=r['production_id']; count=n(r,'rejected_count'); codes={e['reason_code'] for e in byrun[rid]}
    weights=[3,1.5,3*(2.8 if 'D02' in codes else 1),1.2,0.7]; weights=[w*rng.uniform(.65,1.35) for w in weights]; alloc=[count*w/sum(weights) for w in weights]; ints=[math.floor(x) for x in alloc]
    for i in sorted(range(5),key=lambda i:alloc[i]-ints[i],reverse=True)[:count-sum(ints)]: ints[i]+=1
    for (code,_),q in zip(reasons,ints):
        if q: reject.append(dict(reject_record_id=f'REJ-{len(reject)+1:06d}',production_id=rid,reject_code=code,reject_count=q))
write(RAW/'reject_records.csv',reject)
# Matched counterfactual: all L02 Q3 runs, D02 durations reduced by 40% (rounded to nearest minute).
# Keep same IDs only within scenario namespace; all other events unchanged. No actual intervention claimed.
cohort=[r for r in p if r['line_id']=='L02' and '2025-07-01'<=r['production_date']<='2025-09-30']; cohort_ids={r['production_id'] for r in cohort}; afterp=[]; afterd=[]
for r in cohort:
    saved=0
    for e in byrun[r['production_id']]:
        a=e.copy()
        if e['reason_code']=='D02':
            old=n(e,'downtime_min'); new=max(1,round(old*.6)); saved+=old-new; a['downtime_min']=str(new); a['end_time']=ts(dt(e['start_time'])+timedelta(minutes=new))
        afterd.append(a)
    a=r.copy()
    if saved:
        run=n(r,'actual_run_time_min')+saved; oldrun=n(r,'actual_run_time_min'); output=round(n(r,'total_output')*run/oldrun); output=min(output,math.floor(run*60/float(r['ideal_cycle_time_sec']))); good=round(output*n(r,'good_count')/n(r,'total_output'))
        a.update(actual_run_time_min=str(run),downtime_min=str(n(r,'downtime_min')-saved),total_output=str(output),good_count=str(good),rejected_count=str(output-good),actual_cycle_time_sec=f'{run*60/output:.6f}')
    afterp.append(a)
write(SC/'production_after.csv',afterp); write(SC/'downtime_after.csv',afterd)
# Dirty input challenge: isolated copy, never alter baseline. Defect locations are deliberate.
cp=[r.copy() for r in p]; cd=[r.copy() for r in d]; faults=[]
def defect(table,key,field,kind,policy): faults.append(dict(table=table,record_id=key,field=field,issue=kind,expected_handling=policy))
cp.append(cp[0].copy()); defect('production_records',cp[0]['production_id'],'row','exact_duplicate','Deduplicate identical rows')
cp[1]['production_date']=dt(cp[1]['start_time']).strftime('%d/%m/%Y'); defect('production_records',cp[1]['production_id'],'production_date','non_iso_date','Parse explicitly as DD/MM/YYYY')
cp[2]['good_count']=''; defect('production_records',cp[2]['production_id'],'good_count','missing_derived_value','Derive total_output minus rejected_count')
cp[3]['product_id']='P999'; defect('production_records',cp[3]['production_id'],'product_id','invalid_fk','Quarantine run and all dependent records; do not guess')
cd.append(cd[0].copy()); defect('downtime_records',cd[0]['downtime_id'],'row','exact_duplicate','Deduplicate identical rows')
cd[1]['downtime_min']=str(n(cd[1],'downtime_min')+7); defect('downtime_records',cd[1]['downtime_id'],'downtime_min','duration_mismatch','Derive from end minus start and reconcile parent')
extra=cd[2].copy(); extra.update(downtime_id='DT-ORPHAN',production_id='RUN-ORPHAN'); cd.append(extra); defect('downtime_records','DT-ORPHAN','production_id','orphan_fk','Quarantine event')
write(CH/'production_records.csv',cp); write(CH/'downtime_records.csv',cd); write(CH/'defect_manifest.csv',faults)
# Extend dictionary without editing v1 original dictionary.
cols={
'maintenance_records':{'maintenance_id':'Unique maintenance ID (PK)','downtime_id':'Unique parent downtime event (FK); one corrective record per confirmed failure','line_id':'Line FK; must match parent run','component_name':'Simulated affected component','failure_mode':'Simulated confirmed failure mode','failure_start_time':'Local timestamp; equals downtime start','repair_start_time':'Local timestamp; active repair begins','repair_end_time':'Local timestamp; active repair ends','production_resume_time':'Local timestamp; equals downtime end','response_time_min':'Failure to repair start, minutes','repair_duration_min':'Active repair minutes','verification_time_min':'Repair end to production resume, minutes','restoration_duration_min':'Failure to production resume, minutes','maintenance_action':'Simulated corrective action','maintenance_type':'Corrective only','failure_confirmed':'1 indicates synthetic confirmed failure'},
'reject_causes':{'reject_code':'Reject reason PK','reject_cause':'Mutually exclusive primary reason label'},
'reject_records':{'reject_record_id':'Unique reject bucket ID (PK)','production_id':'Parent run FK','reject_code':'Primary reason FK; unique per run and reason','reject_count':'Number of sachets with primary reason; no double counting'}}
dictrows=read(RAW/'data_dictionary.csv')+[dict(file=t+'.csv',column=k,description=v) for t,fields in cols.items() for k,v in fields.items()]; write(DOC/'data_dictionary_v2.csv',dictrows)
# Integrity checks
for name in base_names: assert hashlib.sha256((RAW/(name+'.csv')).read_bytes()).hexdigest()==hashes[name+'.csv']
for rows,key in [(p,'production_id'),(d,'downtime_id'),(maint,'maintenance_id'),(reject,'reject_record_id')]: assert len({r[key] for r in rows})==len(rows)
assert len({r['downtime_id'] for r in maint})==len(maint)
assert {r['downtime_id'] for r in maint}=={r['downtime_id'] for r in d if r['reason_code'] in components}
for m in maint:
    e=dm[m['downtime_id']]; assert m['line_id']==pm[e['production_id']]['line_id']; assert m['failure_start_time']==e['start_time'] and m['production_resume_time']==e['end_time']; times=[dt(m[k]) for k in ['failure_start_time','repair_start_time','repair_end_time','production_resume_time']]; assert times==sorted(times)
    assert [(b-a).total_seconds()/60 for a,b in zip(times,times[1:])]==[m[k] for k in ['response_time_min','repair_duration_min','verification_time_min']]; assert sum(m[k] for k in ['response_time_min','repair_duration_min','verification_time_min'])==m['restoration_duration_min']==n(e,'downtime_min')
rej=Counter(); pairs=set()
for r in reject:
    assert r['production_id'] in pm and r['reject_code'] in dict(reasons) and r['reject_count']>0; pair=(r['production_id'],r['reject_code']); assert pair not in pairs; pairs.add(pair); rej[r['production_id']]+=r['reject_count']
assert all(rej[r['production_id']]==n(r,'rejected_count') for r in p)
def validate_runs(runs,events):
    lookup={r['production_id']:r for r in runs}; groups=defaultdict(list)
    assert len({e['downtime_id'] for e in events})==len(events)
    for e in events:
        assert e['production_id'] in lookup; r=lookup[e['production_id']]; s,t=dt(e['start_time']),dt(e['end_time']); start=dt(r['start_time']); end=dt(r['end_time']); assert start<=s<t<=end; assert (t-s).total_seconds()/60==n(e,'downtime_min'); assert t<=start+timedelta(hours=4) or s>=start+timedelta(hours=4,minutes=30); groups[e['production_id']].append(e)
    for r in runs:
        es=sorted(groups[r['production_id']],key=lambda e:e['start_time']); assert all(a['end_time']<=b['start_time'] for a,b in zip(es,es[1:])); assert sum(n(e,'downtime_min') for e in es)==n(r,'downtime_min'); assert n(r,'actual_run_time_min')+n(r,'downtime_min')==n(r,'planned_run_time_min'); assert n(r,'good_count')+n(r,'rejected_count')==n(r,'total_output'); assert n(r,'total_output')*float(r['ideal_cycle_time_sec'])<=n(r,'actual_run_time_min')*60+1e-6
validate_runs(p,d); validate_runs(afterp,afterd)
def metrics(rows):
    planned=sum(n(r,'planned_run_time_min') for r in rows)*60; actual=sum(n(r,'actual_run_time_min') for r in rows)*60; net=sum(n(r,'total_output')*float(r['ideal_cycle_time_sec']) for r in rows); goodtime=sum(n(r,'good_count')*float(r['ideal_cycle_time_sec']) for r in rows); out=sum(n(r,'total_output') for r in rows); good=sum(n(r,'good_count') for r in rows)
    return dict(runs=len(rows),planned_min=planned/60,operating_min=actual/60,downtime_min=(planned-actual)/60,total_output=out,good_count=good,rejected_count=out-good,availability_pct=round(100*actual/planned,6),performance_pct=round(100*net/actual,6),quality_weighted_pct=round(100*goodtime/net,6),unit_yield_pct=round(100*good/out,6),oee_pct=round(100*goodtime/planned,6),availability_loss_sec=round(planned-actual,6),performance_loss_sec=round(actual-net,6),quality_loss_sec=round(net-goodtime,6),fully_productive_sec=round(goodtime,6))
before=metrics(cohort); after=metrics(afterp); befored=[e for e in d if e['production_id'] in cohort_ids]; scen=dict(scenario_id='SC01',description='Paired counterfactual; not observed post-intervention data',line_id='L02',start_date='2025-07-01',end_date='2025-09-30',intervention='Reduce duration of D02 events by 40% (minute rounding); same failure frequency, product mix and planned time. Preserve run speed and yield approximately via integer output rounding.',before=before,after=after,d02_event_count=sum(e['reason_code']=='D02' for e in befored),d02_minutes_before=sum(n(e,'downtime_min') for e in befored if e['reason_code']=='D02'),d02_minutes_after=sum(n(e,'downtime_min') for e in afterd if e['reason_code']=='D02'),oee_change_pp=round(after['oee_pct']-before['oee_pct'],6),good_output_change=after['good_count']-before['good_count'])
js(SC/'scenario_metadata.json',scen)
rel={}
for lid in ['ALL','L01','L02','L03']:
    runs=[r for r in p if lid=='ALL' or r['line_id']==lid]; ms=[m for m in maint if lid=='ALL' or m['line_id']==lid]; hours=sum(n(r,'actual_run_time_min') for r in runs)/60; count=len(ms); rel[lid]=dict(operating_asset_hours=hours,failures=count,mtbf_hours=round(hours/count,6),mttr_active_min=round(sum(m['repair_duration_min'] for m in ms)/count,6),mean_restore_min=round(sum(m['restoration_duration_min'] for m in ms)/count,6),failures_per_100_operating_hours=round(count/hours*100,6))
quarantine_id=cp[3]['production_id']; quarantine_events=len(byrun[quarantine_id]); quarantine_rejects=sum(r['production_id']==quarantine_id for r in reject); quarantine_maint=sum(dm[m['downtime_id']]['production_id']==quarantine_id for m in maint)
summary=dict(version='2.0',synthetic=True,baseline_sha256=hashes,baseline=metrics(p),baseline_downtime_records=len(d),maintenance_records=len(maint),reject_records=len(reject),reject_causes=len(reasons),reject_totals_by_code=dict(Counter({c:sum(r['reject_count'] for r in reject if r['reject_code']==c) for c,_ in reasons})),reliability=rel,scenario=scen,challenge=dict(injected_defects=len(faults),input_production_rows=len(cp),input_downtime_rows=len(cd),expected_valid_production_rows=len(p)-1,expected_valid_downtime_rows=len(d)-quarantine_events,quarantined_parent=quarantine_id,quarantined_baseline_downtime_rows=quarantine_events,quarantined_orphan_events=1,quarantined_reject_rows=quarantine_rejects,quarantined_maintenance_rows=quarantine_maint,expected_valid_reject_rows=len(reject)-quarantine_rejects,expected_valid_maintenance_rows=len(maint)-quarantine_maint,expected_metrics=metrics([r for r in p if r['production_id']!=quarantine_id])),validation='PASS: original hashes, unique IDs, maintenance linkage and timeline, reject reconciliation, baseline and scenario event and output reconciliation, no overlap or break violations. Challenge expected counts are defined, not an implemented ETL test.')
js(DOC/'validation_summary_v2.json',summary)
print(json.dumps({k:summary[k] for k in ['maintenance_records','reject_records','reliability','scenario','challenge']},indent=2))
