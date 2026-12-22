import sys, time; sys.path.insert(0, ".")
import pandas as pd, numpy as np
from bots import sources as S, panel as P, team, backtest as B
t0=time.time(); T=lambda m: print(f"[{time.time()-t0:.0f}s] {m}", flush=True)
now=pd.Timestamp.now("UTC"); today=now.tz_convert(S.IST).date()
raw,f=S.nse_days(today); T(f"nse {raw.date.nunique()} days failed={f[:5]} n={len(f)}")
a=S.corporate_actions(today); n=S.nse_names(); T("actions, names")
p=P.build(raw,a,n); T(f"panel {p.close.shape}")
print(len(p.notes)); print("\n".join(p.notes))
with np.errstate(all="ignore"): r=p.close[1:]/p.close[:-1]-1
b=np.argwhere((abs(r)>.3)&p.member[1:]); print("big moves",len(b)); print([(p.symbols[j],str(p.dates[i+1].date()),float(round(r[i,j],2))) for i,j in b][:80])
m=team.shares_market(p); r=B.study(m); T("study")
print(B.table(m,r)); print(B.table(m,r,"2022-01-01")); print(B.by_year(m,r)); print(B.learning(m,r)); print(B.numbers(m,r))
