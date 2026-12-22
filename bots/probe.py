import urllib.request as u, concurrent.futures as cf, time, datetime as d
UA={"User-Agent":"Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36","Accept":"*/*","Accept-Language":"en-US,en;q=0.9"}
U="""https://query1.finance.yahoo.com/v8/finance/chart/RELIANCE.NS?range=5d&interval=1d
https://query1.finance.yahoo.com/v8/finance/chart/%5ENSEI?range=10y&interval=1d
https://nsearchives.nseindia.com/products/content/sec_bhavdata_full_21122026.csv
https://nsearchives.nseindia.com/products/content/sec_bhavdata_full_01012020.csv
https://nsearchives.nseindia.com/products/content/sec_bhavdata_full_02072018.csv
https://nsearchives.nseindia.com/content/cm/BhavCopy_NSE_CM_0_0_0_20261221_F_0000.csv.zip
https://nsearchives.nseindia.com/content/historical/EQUITIES/2017/JAN/cm02JAN2017bhav.csv.zip
https://nsearchives.nseindia.com/content/indices/ind_close_all_21122026.csv
https://nsearchives.nseindia.com/content/indices/ind_close_all_01012020.csv
https://nsearchives.nseindia.com/content/indices/ind_nifty100list.csv
https://www.niftyindices.com/IndexConstituent/ind_nifty100list.csv
https://nsearchives.nseindia.com/content/RSS/Online_announcements.xml
https://nsearchives.nseindia.com/content/RSS/Financial_Results.xml
https://www.nseindia.com/api/corporates-corporateActions?index=equities
https://news.google.com/rss/search?q=Reliance+Industries+stock&hl=en-IN&gl=IN&ceid=IN:en
https://economictimes.indiatimes.com/markets/rssfeeds/1977021501.cms
https://economictimes.indiatimes.com/markets/stocks/rssfeeds/2146842.cms
https://www.moneycontrol.com/rss/marketreports.xml
https://www.livemint.com/rss/markets
https://www.livemint.com/rss/companies
https://www.thehindubusinessline.com/markets/feeder/default.rss
https://www.thehindubusinessline.com/companies/feeder/default.rss
https://www.business-standard.com/rss/markets-106.rss
https://www.coindesk.com/arc/outboundfeeds/rss/
https://cointelegraph.com/rss
https://decrypt.co/feed
https://bitcoinmagazine.com/feed
https://api.gdeltproject.org/api/v2/doc/doc?query=bitcoin&mode=timelinetone&format=json&startdatetime=20200101000000&enddatetime=20201231000000
https://api.alternative.me/fng/?limit=0
https://www.okx.com/api/v5/market/history-candles?instId=BTC-USDT&bar=1Dutc&limit=3
https://api.hyperliquid.xyz/info
https://api.exchange.coinbase.com/products/BTC-USD/candles?granularity=86400""".split()
def g(x):
    t=time.time()
    try:
        r=u.urlopen(u.Request(x,headers=UA),timeout=25); b=r.read(); return x,r.status,len(b),time.time()-t,b[:260]
    except Exception as e: return x,repr(e)[:90],0,time.time()-t,b""
with cf.ThreadPoolExecutor(8) as ex:
    for x,s,n,t,b in ex.map(g,U): print(f"{s}\t{n}\t{t:.1f}s\t{x}\n      {b!r}")
