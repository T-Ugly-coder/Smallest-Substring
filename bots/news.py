"""Scores headlines with word lists. No AI is called, so it costs nothing and gives the same
answer every time, but it can't follow irony or context."""
import re

GOOD = """wins? bags? bagged secures? secured awarded surges? surged jumps? jumped soars? soared rall(?:y|ies|ied) gains? gained
rises? rose climbs? climbed zooms? zoomed spurts? record beats? upgrades? upgraded outperform outperforms expands? expansion
approves? approved approval profits? growth grows? grew strong robust buyback bonus dividend acquires? acquisition 
partnership tie-up order orders breakout inflows? adopts? adoption bullish rebounds? rebounded recovers? recovered higher boosts?
raises? stake-buy multibagger turnaround""".split()
BAD = """falls? fell drops? dropped slumps? slumped tumbles? tumbled plunges? plunged crash(?:es|ed)? sinks? sank slides? slid
declines? declined loss(?:es)? misses missed downgrades? downgraded underperform cuts? weak weaker fraud probe raids? penalty fined
fine defaults? defaulted insolvency bankruptcy resigns? resigned resignation quits? scam lawsuit sues? sued notice ban banned halts?
halted recall strike hacked? hacks? exploit bearish outflows? liquidations? liquidated lower warns? warning concerns? pledge pledged
delays? delayed evasion arrest(?:ed)? sell-off selloff""".split()
FLIPS = [(r"(?:narrows?|cuts?|reduces?|trims?|lower) (?:\w+ ){0,2}loss(?:es)?", 1), (r"profits? (?:\w+ ){0,2}(?:falls?|fell|drops?|dropped|declines?|declined|slips?|slumps?|down)", -1),
         (r"(?:falls?|drops?|declines?|slips?|slump) (?:\w+ ){0,2}in (?:\w+ ){0,2}profits?", -1), (r"loss(?:es)? widens?|widens? (?:\w+ ){0,2}loss(?:es)?", -1),
         (r"profit[- ]booking|profit[- ]taking", -1), (r"beats? (?:estimates|expectations|street)", 1), (r"tax (?:demand|notice)", -1),
         (r"below (?:estimates|expectations)", -1), (r"swings? to (?:a )?profit", 1), (r"swings? to (?:a )?loss", -1), (r"in order to|orderly", 0),
         # Orders by courts and regulators are not orders for goods.
         (r"actions? (?:\w+ ){0,3}(?:taken|initiated)|orders? passed|(?:court|tribunal|nclt|sebi|tax) (?:\w+ ){0,2}orders?", 0),
         (r"orders? (?:passed )?(?:by|of|from) (?:the )?(?:hon\W?\s?\w*|\w+ )?\s?(?:\w+ )?(?:court|tribunal|national company|authority|commission|sebi|nclt)", 0),
         (r"despite (?:\w+ ){0,3}(?:gains?|growth|profits?|rall(?:y|ies))", -1)]
_good, _bad = (re.compile(r"\b(?:" + "|".join(w) + r")\b", re.I) for w in (GOOD, BAD))
_not = re.compile(r"\b(?:no|not|denies|denied|without|rules out)\s+(?:\w+\s+){0,2}$", re.I)


def tone(title):
    """-1 (bad) to +1 (good); 0 when nothing in the headline says."""
    n = 0
    for pat, v in FLIPS:
        title, k = re.subn(pat, " ", title, flags=re.I)
        n += v * k
    for pat, v in ((_good, 1), (_bad, -1)):
        for m in pat.finditer(title):
            n += -v if _not.search(title[: m.start()]) else v
    return max(-1.0, min(1.0, n / 2))


# Names newspapers use that can't be worked out from the company's legal name.
SHORT = {"RELIANCE": ["RIL", "Reliance Industries"], "SBIN": ["SBI", "State Bank of India"], "TCS": ["TCS"], "HINDUNILVR": ["HUL"], "LT": ["L&T", "Larsen"],
         "M&M": ["M&M", "Mahindra & Mahindra", "Mahindra and Mahindra"], "BEL": ["BEL", "Bharat Electronics"], "HAL": ["HAL", "Hindustan Aeronautics"],
         "BHARTIARTL": ["Airtel"], "MARUTI": ["Maruti"], "TITAN": ["Titan"], "INFY": ["Infosys"], "HDFCBANK": ["HDFC Bank"], "ITC": ["ITC"],
         "KOTAKBANK": ["Kotak Mahindra Bank", "Kotak Bank"], "ETERNAL": ["Zomato", "Eternal shares", "Eternal share", "Eternal stock", "Eternal Q"], "PAYTM": ["Paytm"], "NYKAA": ["Nykaa"], "PNB": ["PNB"],
         "BAJFINANCE": ["Bajaj Finance"], "SUNPHARMA": ["Sun Pharma"], "DRREDDY": ["Dr Reddy", "Dr. Reddy"], "ULTRACEMCO": ["UltraTech"],
         "ADANIPORTS": ["Adani Ports"], "ADANIENT": ["Adani Enterprises"], "INDIGO": ["IndiGo", "InterGlobe"], "IOC": ["Indian Oil", "IOC"],
         "BPCL": ["BPCL"], "HINDPETRO": ["HPCL"], "SAIL": ["SAIL"], "PFC": ["PFC", "Power Finance"], "RECLTD": ["REC Ltd", "REC Limited"],
         "IDEA": ["Vodafone Idea"], "PCJEWELLER": ["PC Jeweller", "PC Jewellers"], "JIOFIN": ["Jio Financial"], "LICI": ["LIC"], "BSE": ["BSE Ltd", "BSE shares"],
         "MCX": ["MCX"], "HCLTECH": ["HCLTech", "HCL Tech"], "TECHM": ["Tech Mahindra"], "ASHOKLEY": ["Ashok Leyland"], "BANKBARODA": ["Bank of Baroda"]}
PLAIN = set("""indian india global central union united general national standard first star sun max home power energy steel metal bank finance
capital punjab gujarat bombay delhi madras southern western eastern northern royal prime premier signature century sagar shree oriental future
great eternal modern universal asian european american allied alpha apex aurum bright crown delta digital dynamic eagle elite empire express galaxy gold
golden silver grand green heritage ideal imperial infinity jupiter magnum mercury metro omega orient pacific paramount pearl phoenix pioneer
planet popular quality rainbow regency reliable sigma smart solar sterling summit supreme titan total trident unique value vantage victory vision
world zenith zodiac canada pride latent kernel tracks sonata balaji container ceat trade tips tiger trust venus welcome focus force credit
federal garden insurance industrial investment hotel housing gland amber angel cartrade nuclear people speciality thermal timken banks state""".split())


def aliases(names, wanted):
    """Which words in a headline mean which share. Short forms are used only when no other listed company shares them."""
    clean = {}
    for s, n in names.items():
        n = re.sub(r"\(.*?\)", " ", n)
        n = re.sub(r"\b(limited|ltd\.?|the)\b", " ", n, flags=re.I)
        clean[s] = re.sub(r"\s+", " ", n).strip(" .,-")
    firsts, pairs = {}, {}
    for s, n in clean.items():
        w = n.lower().split()
        if w:
            firsts.setdefault(w[0], set()).add(s)
            pairs.setdefault(" ".join(w[:2]), set()).add(s)
    out = {}
    for s in wanted:
        a = set(SHORT.get(s, []))
        w = clean.get(s, "").split()
        if len(w) >= 2:
            a.add(" ".join(w))
            if len(w) > 2 and len(pairs[" ".join(w[:2]).lower()]) == 1:
                a.add(" ".join(w[:2]))
        if w and len(w[0]) >= 5 and w[0].lower() not in PLAIN and len(firsts[w[0].lower()]) == 1:
            a.add(w[0])
        out[s] = sorted((x for x in a if len(x) >= 3), key=len, reverse=True)
    return {s: re.compile(r"(?<![\w&])(?:" + "|".join(re.escape(x) for x in a) + r")(?![\w&])", 0 if max(map(len, a)) <= 4 else re.I)
            for s, a in out.items() if a}


# Brokers are quoted about other companies far more often than they are the news themselves.
BROKERS = {"ANGELONE", "MOTILALOFS", "GROWW", "IIFL", "360ONE", "NUVAMA", "JMFINANCIL", "ICICIGI", "HDFCBANK", "KOTAKBANK", "ICICIBANK", "AXISBANK"}
ADVICE = re.compile(r"\b(?:bullish|bearish|initiat\w+|recommend\w*|picks?|ideas?|targets?|upside|stocks? to|says|sees|expects|rating|top \d+)\b", re.I)
FILING = re.compile(r"\b(?:award|bagg|order|contract|resign|default|penalt|fraud|insolven|downgrad|upgrad|buy ?back|bonus|search and seizure|show cause|strike)", re.I)


def score_shares(heads, filings, names, wanted):
    """{symbol: (score, number of items, the headline that counted most)}. Every share scores within -1 to 1."""
    pats, hits = aliases(names, wanted), {}
    for h in heads:
        v = tone(h["title"])
        who = [s for s, p in pats.items() if p.search(h["title"]) and not (s in BROKERS and ADVICE.search(h["title"]))]
        # A headline that names many shares is a market round-up and says little about any one of them.
        if v and 0 < len(who) <= 3:
            for s in who:
                hits.setdefault(s, []).append((v, f"{h['title']} ({h['source']})"))
    want = set(wanted)
    for f in filings:
        if f["symbol"] in want and FILING.search(f["title"]):
            v = tone(f["title"])
            if v:
                hits.setdefault(f["symbol"], []).append((v, f"{f['title'][:160]} (NSE filing)"))
    return {s: (sum(v for v, _ in x) / (len(x) + 1) * 1.5, len(x), max(x, key=lambda i: abs(i[0]))[1]) for s, x in hits.items()}
