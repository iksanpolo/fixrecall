import random,sqlite3
from model import audit
db=sqlite3.connect(':memory:')
db.execute('create table log(id integer, tenant text,v text,h text,u text)')
truth=set()
r=random.Random(102)
rows=[]
for i in range(1200):
 org=r.choice('AB')
 v=r.choice('12')
 h=r.choice(['local','cloud'])
 u=r.choice(['view','use'])
 if (org,v,h,u)==('A','2','cloud','use'):truth.add(i)
 rows.append((i,org,v,h,u))
for miss in (0,.1,.3):
 r=random.Random(88)
 obs=[(i,o,*['?' if r.random()<miss else x for x in fields]) for i,o,*fields in rows]
 db.execute('delete from log')
 db.executemany('insert into log values(?,?,?,?,?)',obs)
 for rule in ["1","v!='1' and h!='local'","v='2' and h='cloud' and u='use'","v!='1' and h!='local' and u!='view'"]:
  hit={x[0] for x in db.execute("select id from log where tenant='A' and "+rule)}
  print(miss,rule,len(hit),len(hit-truth),len(truth-hit))
 assert hit=={i for i,o,*fields in obs if o=='A' and audit(*fields)}
 assert not truth-hit
