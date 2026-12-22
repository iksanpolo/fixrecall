# risk of review=1, risk of wrong answer=c. No charge for correct answer.
from fractions import Fraction as F
for c in [2,5,10,20,50]:
 for k in range(101):
  p=F(k,100)
  assert (p>=1- F(1,c)) == (c*(1-p)<=1)
# Audit policy: review unknowns when any compatible state is affected.
from itertools import product
def audit(v,h,u):
 return v!='1' and h!='local' and u!='view'
for x in product(['1','2','?'],['local','cloud','?'],['use','view','?']):
 possible=[s for s in product(['1','2'],['local','cloud'],['use','view']) if all(a==b or a=='?' for a,b in zip(x,s))]
 assert audit(*x)==(('2','cloud','use') in possible)
print('505 risk checks, 27 audit state checks passed')
