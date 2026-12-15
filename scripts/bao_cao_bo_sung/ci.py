import pandas as pd, numpy as np, json, math
from sklearn.metrics import f1_score
L=["SUPPORTED","REFUTED","NOT_ENOUGH_INFO"]; O='D:/vfc_exp/out/'; rng=np.random.default_rng(42)
def mf(g,p):
    s=[]
    for l in L:
        a=((g==l)&(p==l)).sum(); s.append(2*a/max(1,(g==l).sum()+(p==l).sum()))
    return np.mean(s)*100
def boot(g,a,b=None,n=2000):
    r=[]
    for _ in range(n):
        i=rng.integers(0,len(g),len(g)); r.append(mf(g[i],a[i])-(mf(g[i],b[i]) if b is not None else 0))
    return np.percentile(r,[2.5,97.5]).round(1).tolist()
def wil(k,n,z=1.96):
    p=k/n; c=(p+z*z/2/n)/(1+z*z/n); h=z*math.sqrt(p*(1-p)/n+z*z/4/n/n)/(1+z*z/n); return k,n,round(100*(c-h),1),round(100*(c+h),1)
b=pd.read_csv(O+'e2e_dev_0.csv'); g=b.gold.values
for n in (0,50000,200000):
    d=pd.read_csv(O+f'e2e_dev_{n}.csv'); w=d.gold!=d.pred; q=d[d.pred!='NOT_ENOUGH_INFO']
    print(n,'F1',round(mf(g,d.pred.values),2),'Δ',round(mf(g,d.pred.values)-mf(g,b.pred.values),2),boot(g,d.pred.values,b.pred.values),'sai',w.sum(),'sai&trượt3',(w&(d.gold_rank>3)).sum(),'đổi dự đoán',(d.pred!=b.pred).sum(),'trích đúng bài khi quyết đoán',round(q.cite_ok.mean()*100,1),'trích ngoài',round(q.cite_outside.mean()*100,1),len(q), 'đúng-> sai',((b.gold==b.pred)&w).sum(),'sai->đúng',((b.gold!=b.pred)&~w).sum())
J=lambda t:pd.read_json(O+t+'.json')
for t in ('dev70_local','dev70_web_gate','real300_local','real300_web_gate'):
    d=J(t); print(t,round(mf(d.gold.values,d.pred.values),1),boot(d.gold.values,d.pred.values),wil(int((d.gold==d.pred).sum()),len(d)), {k:v.value_counts().to_dict() for k,v in d.groupby('extra').pred}, 'S/R sai trên tin bịa/sửa -> SUPPORTED', ((d.pred=='SUPPORTED')&(d.gold!='SUPPORTED')).sum())
a,c=J('real300_web_gate'),J('real300_local'); print('web-local',boot(a.gold.values,a.pred.values,c.pred.values))
for x in ('dev70','real300'):
    a,c=J(x+'_web_gate'),J(x+'_web_nogate'); print(x,'gate kích hoạt',a.gate.sum(),'đổi kết luận',(a.pred!=c.pred).sum()); print(a[a.gate==True][['id','gold','pred','kept','stale','undated','cited']].to_string()); print(c[a.gate==True][['id','pred','cited']].to_string())
o=J('time_2023_off')
for t in ('time_2023_on','time_2023_on_keepundated','time_2026_on','time_2026_on_keepundated'):
    d=J(t); print(t,'Δ',round(mf(d.gold.values,d.pred.values)-mf(o.gold.values,o.pred.values),1),boot(d.gold.values,d.pred.values,o.pred.values),'S/R đúng',((d.pred==d.gold)&(d.pred!=L[2])).sum(),'S/R',(d.pred!=L[2]).sum())
print('off đúng S/R',((o.pred==o.gold)&(o.pred!=L[2])).sum())
