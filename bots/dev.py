import sys, time, datetime as dt, base64, gzip; sys.path.insert(0, ".")
import pandas as pd, numpy as np
from bots import sources as S, panel as P, team, book
t0=time.time(); T=lambda m: print(f"[{time.time()-t0:.0f}s] {m}", flush=True)
now=pd.Timestamp.now("UTC"); today=now.tz_convert(S.IST).date()
if sys.argv[1]=="tone":
    h,no=S.headlines(S.INDIA_FEEDS,now); T(f"india headlines {len(h)} {pd.Series([x['source'] for x in h]).value_counts().to_dict()} {no}"); print([x['title'] for x in h[::12]])
    h,no=S.headlines(S.BTC_FEEDS,now); T(f"btc headlines {len(h)} {no}")
    try: fl=S.nse_filings(now); T(f"filings {len(fl)}"); print([x['title'][:110] for x in fl[::max(1,len(fl)//30)]])
    except Exception as e: T(repr(e))
    tone,no=S.news_tone(today,budget=500); T(f"tone {len(tone)} {tone.index.min()} {tone.index.max()} {no}")
    print("TONE<<"+base64.b64encode(gzip.compress(tone.to_csv().encode())).decode()+">>TONE")
    sys.exit()
raw,f=S.nse_days(today); T(f"nse {len(raw)} rows {raw.date.nunique()} days failed={f[:5]} n={len(f)}")
a=S.corporate_actions(today); n=S.nse_names(); T("actions, names")
p=P.build(raw,a,n); T(f"panel {p.close.shape}")
print(len(p.notes)); print("\n".join(p.notes))
last=np.where(p.member[-1])[0]; print(" ".join(p.symbols[last]))
print("fund", p.fund_close[[0,500,700,750,1000,-1]])
with np.errstate(all="ignore"): r=p.close[1:]/p.close[:-1]-1
b=np.argwhere((abs(r)>.3)&p.member[1:]); print("big moves",len(b)); print([(p.symbols[j],str(p.dates[i+1].date()),round(r[i,j],2)) for i,j in b][:80])
print("days with holes", [(str(d.date())) for d,g in zip(p.dates,np.isnan(p.close).mean(1)) if g>.6][-10:])
