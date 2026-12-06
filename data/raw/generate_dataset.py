from pathlib import Path
from datetime import datetime, timedelta, date
import csv, random, math, json, collections

OUT = Path(__file__).resolve().parent
rng = random.Random(20251205)
products = [
 ('P001','Classic 3-in-1 Coffee',20,0.75),('P002','Less Sugar 3-in-1 Coffee',18,0.75),
 ('P003','Black Instant Coffee',3,0.60),('P004','White Coffee',35,1.00),('P005','Mocha Coffee',28,1.20)]
lines=[('L01','Packing Line 1','Vertical sachet packing'),('L02','Packing Line 2','Vertical sachet packing'),('L03','Packing Line 3','Vertical sachet packing')]
reasons=[
 ('D01','Film feeding / tracking issue','Equipment','Unplanned',7,24,0.19),
 ('D02','Sealing jaw / heater fault','Equipment','Unplanned',12,45,0.12),
 ('D03','Auger filler jam','Equipment','Unplanned',8,30,0.14),
 ('D04','Product changeover','Setup','Planned',15,42,0),
 ('D05','Film roll replacement','Setup','Planned',5,12,0.17),
 ('D06','Powder material shortage','Material','Unplanned',8,35,0.09),
 ('D07','Weight check / adjustment','Quality','Unplanned',5,18,0.11),
 ('D08','Sensor / photoeye fault','Equipment','Unplanned',8,28,0.07),
 ('D09','Compressed air interruption','Utility','Unplanned',10,40,0.03),
 ('D10','Cleaning / sanitation during production','Sanitation','Planned',12,32,0.06),
 ('D11','Downstream carton packing blockage','Flow','Unplanned',5,25,0.02)]
reasonmap={x[0]:x for x in reasons}
prod=[]; events=[]; previous={}; op=[]
for line_idx,(lid,*_) in enumerate(lines):
 for sh in range(3):
  for j in range(2):
   oid=f'OP{line_idx*6+sh*2+j+1:02d}'; op.append((oid,f'Operator {oid[2:]}'))

def iso(dt):return dt.isoformat(sep=' ',timespec='seconds')
def write(name,header,rows):
 with (OUT/name).open('w',newline='',encoding='utf-8') as f:
  w=csv.writer(f);w.writerow(header);w.writerows(rows)

# Shift date is the start date, even for night shifts crossing midnight.
for i in range(365):
 day=date(2025,1,1)+timedelta(days=i)
 if day.weekday()==6: continue
 for sh,h in enumerate((6,14,22)):
  start=datetime.combine(day,datetime.min.time())+timedelta(hours=h)
  end=start+timedelta(hours=8)
  # Scheduled break from hour 4 to hour 4.5. It is excluded from OEE and stop logs.
  for li,(lid,*_) in enumerate(lines):
   rid=f'RUN-{len(prod)+1:05d}'
   old=previous.get(lid)
   product=old if old and rng.random()<0.64 else rng.choices(products,weights=[34,24,18,14,10])[0]
   changed=old is not None and product!=old
   previous[lid]=product
   pid,_,_,ct=product
   oid=f'OP{li*6+sh*2+((i//7)%2)+1:02d}'
   stoplist=[]
   if changed: stoplist.append(('D04',rng.randint(15,42)))
   # Persistent line differences, night shift variation, and a simulated Q3 sealing issue.
   num=rng.choices([0,1,2,3,4,5,6],weights=[7,14,25,25,17,9,3])[0]
   if li==1 and rng.random()<0.30:num+=1
   if sh==2 and rng.random()<0.18:num+=1
   options=[r for r in reasons if r[0]!='D04']
   weights=[r[6]*(2.8 if li==1 and 7<=day.month<=9 and r[0]=='D02' else 1.0)*(1.5 if pid=='P004' and r[0]=='D03' else 1.0) for r in options]
   for _ in range(num):
    r=rng.choices(options,weights=weights)[0];stoplist.append((r[0],rng.randint(r[4],r[5])))
   if rng.random()<0.012:stoplist.append(('D02',rng.randint(50,100)))
   # Place changeover at shift start, remaining events randomly in available time windows.
   free=[(0,240),(270,480)]; placed=[]
   for code,dur in stoplist:
    slots=[(a,b) for a,b in free if b-a>=dur]
    if not slots: continue
    a,b=rng.choice(slots) if code!='D04' else slots[0]
    pos=a if code=='D04' else rng.randint(a,b-dur)
    free.remove((a,b)); free.extend([(a,pos),(pos+dur,b)]);free.sort()
    placed.append((pos,pos+dur,code))
   placed.sort()
   down=sum(b-a for a,b,c in placed); runtime=450-down
   performance=max(.68,min(.995,rng.gauss(.955-.020*li-.018*sh-(.025 if pid=='P004' else 0),.030)))
   count=math.floor(runtime*60/ct*performance)
   reject_rate=max(.002,min(.10,rng.gauss(.012+.003*li+.002*sh+(.012 if any(c=='D02' for a,b,c in placed) else 0)+(.006 if changed else 0),.005)))
   rejects=min(count,round(count*reject_rate));good=count-rejects
   prod.append((rid,day.isoformat(),f'S{sh+1}',lid,pid,oid,iso(start),iso(end),480,30,450,runtime,down,ct,round(runtime*60/count,6),math.floor(450*60/ct),count,good,rejects))
   for a,b,c in placed:
    r=reasonmap[c]
    events.append((f'DT-{len(events)+1:06d}',rid,iso(start+timedelta(minutes=a)),iso(start+timedelta(minutes=b)),b-a,c,r[1],r[2],r[3]))

ph=['production_id','production_date','shift_id','line_id','product_id','operator_id','start_time','end_time','shift_duration_min','planned_break_min','planned_run_time_min','actual_run_time_min','downtime_min','ideal_cycle_time_sec','actual_cycle_time_sec','planned_output','total_output','good_count','rejected_count']
eh=['downtime_id','production_id','start_time','end_time','downtime_min','reason_code','downtime_cause','category','downtime_type']
write('production_records.csv',ph,prod)
write('downtime_records.csv',eh,events)
write('products.csv',['product_id','product_name','net_weight_g','ideal_cycle_time_sec'],products)
write('production_lines.csv',['line_id','line_name','machine_type'],lines)
write('downtime_causes.csv',['reason_code','downtime_cause','category','downtime_type'],[r[:4] for r in reasons])
write('operators.csv',['operator_id','operator_name'],op)
write('shifts.csv',['shift_id','shift_name','start_clock','end_clock'],[('S1','Morning','06:00','14:00'),('S2','Afternoon','14:00','22:00'),('S3','Night','22:00','06:00')])
# Validate raw data relationships and physical constraints.
by=collections.defaultdict(list)
for e in events: by[e[1]].append(e)
assert len({p[0] for p in prod})==len(prod)
assert len({e[0] for e in events})==len(events)
assert set(by).issubset({p[0] for p in prod})
assert len({(p[1],p[2],p[3]) for p in prod})==len(prod)
for p in prod:
 rid,_,_,lid,pid,oid,st,en,shift,brk,plan,run,down,ct,actct,target,total,good,rej=p
 assert lid in {l[0] for l in lines} and pid in {x[0] for x in products} and oid in {o[0] for o in op}
 assert shift-brk==plan==run+down and total==good+rej and 0<total<=target and total*ct<=run*60+1e-8
 assert abs(actct-run*60/total)<=.00000051
 assert ct==next(x[3] for x in products if x[0]==pid)
 st=datetime.fromisoformat(st);en=datetime.fromisoformat(en)
 last=st;sumdown=0
 for e in by[rid]:
  a,b=map(datetime.fromisoformat,e[2:4]);assert last<=a<b<=en
  assert b<=st+timedelta(hours=4) or a>=st+timedelta(hours=4,minutes=30)
  assert (b-a).total_seconds()==e[4]*60 and e[6:9]==reasonmap[e[5]][1:4]
  last=b;sumdown+=e[4]
 assert sumdown==down
plan=sum(p[10] for p in prod);run=sum(p[11] for p in prod);down=sum(p[12] for p in prod)
total=sum(p[16] for p in prod);good=sum(p[17] for p in prod);rej=sum(p[18] for p in prod)
ideal_total=sum(p[13]*p[16]/60 for p in prod);ideal_good=sum(p[13]*p[17]/60 for p in prod)
a=run/plan; perf=ideal_total/run; q=ideal_good/ideal_total; oee=ideal_good/plan
assert math.isclose(a*perf*q,oee)
summary={'synthetic':True,'production_records':len(prod),'downtime_records':len(events),'production_days':len({p[1] for p in prod}),'planned_minutes':plan,'actual_run_minutes':run,'downtime_minutes':down,'total_output':total,'good_count':good,'rejected_count':rej,'availability_pct':round(a*100,4),'performance_pct':round(perf*100,4),'quality_time_weighted_pct':round(q*100,4),'quality_unit_yield_pct':round(good/total*100,4),'oee_pct':round(oee*100,4),'validation':'PASS: keys, foreign keys, shift uniqueness, counts, time reconciliation, event durations, no overlaps, break exclusions, cycle capacity, OEE identity'}
(OUT/'validation_summary.json').write_text(json.dumps(summary,indent=2)+'\n')
print(json.dumps(summary,indent=2));print('first production',prod[0]);print('first event',events[0])
