import urllib.request as u, concurrent.futures as cf, csv, io, json
UA={"User-Agent":"Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36","Accept":"*/*","Accept-Language":"en-US,en;q=0.9"}
B="https://nsearchives.nseindia.com/"
def g(x):
    try:
        with u.urlopen(u.Request(x,headers=UA),timeout=40) as r: return r.read()
    except Exception as e: return repr(e)[:100].encode()
U=[B+"content/equities/EQUITY_L.csv",B+"content/equities/symbolchange.csv",B+"content/equities/eq_etfseclist.csv",
 "https://www.nseindia.com/api/corporate-announcements?index=equities","https://www.nseindia.com/api/corporates-corporateActions?index=equities&from_date=01-10-2024&to_date=30-10-2024",
 "https://www.business-standard.com/rss/companies-101.rss","https://economictimes.indiatimes.com/news/company/rssfeeds/2143429.cms",
 "https://api.gdeltproject.org/api/v2/doc/doc?query=bitcoin&mode=timelinetone&format=json&startdatetime=20170101000000&enddatetime=20171231000000"]
for x,b in zip(U,cf.ThreadPoolExecutor(4).map(g,U)): print(len(b),x,"\n    ",b[:300],"\n    ",b[-250:])
print("== first date of the delivery file")
D=["01072019","01082019","03092019","01102019","01112019","02122019","31122019"]
for d,b in zip(D,cf.ThreadPoolExecutor(4).map(lambda d:g(B+f"products/content/sec_bhavdata_full_{d}.csv"),D)): print(d,len(b),b[:40])
print("== is PREV_CLOSE adjusted on the ex-date? Reliance 1:1 bonus ex 28 Oct 2024; Nestle 1:10 split ex 5 Jan 2024; Bajaj Finance Jun 2025")
for d,s in (("25102024","RELIANCE"),("28102024","RELIANCE"),("04012024","NESTLEIND"),("05012024","NESTLEIND"),("13062025","BAJFINANCE"),("16062025","BAJFINANCE")):
    print([l for l in g(B+f"products/content/sec_bhavdata_full_{d}.csv").decode().splitlines() if l.startswith(s+", EQ")])
