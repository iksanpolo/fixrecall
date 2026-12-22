import csv,numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.model_selection import train_test_split
from sklearn.preprocessing import normalize
def read(path):
 with open(path) as f:return list(csv.reader(f))[1:]
a,b=read('train.csv'),read('test.csv')
print(len(a),len(b),len(set(y for x,y in a)))
norm=lambda x:' '.join(x.lower().split())
held={norm(x) for x,y in b}
a=[r for r in a if norm(r[0]) not in held]
tr,val=train_test_split(a,test_size=.2,stratify=[y for x,y in a],random_state=42)
print(len(tr),len(val))
f=TfidfVectorizer(analyzer='char_wb',ngram_range=(3,5),sublinear_tf=True)
X=f.fit_transform([x for x,y in tr])
labels,ids=np.unique([y for x,y in tr],return_inverse=True)
C=normalize(np.eye(len(labels))[ids].T@X)
def run(rows):
 Q=f.transform([x for x,y in rows])
 s=Q@C.T
 y=np.array([y for x,y in rows])
 near=labels[ids[(Q@X.T).argmax(axis=1).A1]]
 top=np.sort(s,axis=1)
 return near!=y,labels[s.argmax(1)]!=y,top[:,-1]-top[:,-2]
_,ve,vm=run(val)
n,e,m=run(b)
print('wrong nearest/centroid',sum(n),sum(e))
def loss(e,m,t,c):return np.where(m<t,1,e*c)
for c in (2,5,10,20):
 t=min(np.arange(1001)/1000,key=lambda t:loss(ve,vm,t,c).sum())
 print('cost,margin,accepted,wrong,total',c,t,sum(m>=t),sum(e&(m>=t)),sum(loss(e,m,t,c)))
