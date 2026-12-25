import sys, time, collections; sys.path.insert(0,sys.argv[2] if len(sys.argv)>2 else ".")
import numpy as np, pandas as pd, datetime as dt
from bots import team, review, sources as S, panel as P, backtest as B
from bots.book import replay
def go(m):
    r=team.run(m); W=review.warnings(m,r.score); rules=team.RULES[m.name]; k=B.YEAR[m.name]; s=r.start+1
    t=r.trades["team"]; F=[review.facts(m,r,x) for x in t]
    lose=[(x,f,review.cause(f)) for x,f in zip(t,F) if x["result_pct"]<0]
    print(m.name,"trades",len(t),"losses",len(lose)); c=collections.Counter(l for *_,l in lose)
    for l,n in c.most_common(): print(f"  {l:8} {n:4} {100*n/len(lose):4.0f}%  avg {np.mean([x['result_pct'] for x,_,q in lose if q==l]):+.1f}%   e.g. {review.explain(l,[f for _,f,q in lose if q==l][-1])}")
    L=review.Lessons(W,m.col,m.dates,sure=99)
    for x in t: L.add(x,int(m.dates.searchsorted(pd.Timestamp(x["sold"]))))
    L.memory=10**9; print("  all-time table:"); [print("   ",a,tuple(round(float(q),2) for q in b)) for a,b in L.table(len(m.dates)).items()]
    base=r.value["team"][s:]; hold=m.bench_close[s:]
    def line(n,v,nt): x=B.summary(v,k); e=B.edge(v,base,m.dates[s:],k); print(f"  {n:34} {x['yearly']:+.1f}%/yr worst {x['worst']:.0f}% sharpe {x['sharpe']:.2f} trades {nt} vs team {e[0]:+.1f} ({e[1]:+.1f} to {e[2]:+.1f})")
    line("team as it is",base,len(t))
    for n,kw in (("lessons, 2 standard errors",{}),("lessons, easy bar 1 SE",dict(sure=1.0))):
        L=review.Lessons(W,m.col,m.dates,**kw); v,tr,_,_=replay(m,r.score["team"],rules,r.start,lessons=L); line(n,v[s:],len(tr)); h=len(v)//2
        print("     heeded:",[(str(m.dates[t].date()),x) for t,x in L.heeded][:14],len(L.heeded))
    return r
if __name__=="__main__":
    if sys.argv[1]=="btc":
        d,h=S.load("btc_1Dutc.pkl"),S.load("btc_1H.pkl"); tone=pd.read_csv("bots/paper/tone.csv",index_col=0,parse_dates=True).iloc[:,0]; go(team.btc_market(d,h,tone))
    else:
        now=dt.datetime.now(dt.timezone.utc); from bots import __main__ as M; p,_,n=M.get_shares(now); go(team.shares_market(p))
