"""python -m quant            run both studies and rewrite quant/RESULTS.md
python -m quant --search    run the big search and exam, rewrite quant/STRATEGY.md (about 15 minutes)
python -m quant --quality   only check the recording for holes and late rows"""
import argparse
import os
import time

import pandas as pd

from . import recorded, report, study_recorded, study_search, study_year


def main():
    ap = argparse.ArgumentParser(prog="python -m quant", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--quality", action="store_true")
    ap.add_argument("--search", action="store_true")
    ap.add_argument("--end", help="end of the price-history study, UTC, e.g. 2026-12-21T22:40 (default: the last full hour)")
    ap.add_argument("--out", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "RESULTS.md"))
    a = ap.parse_args()
    if a.quality:
        print(report.quality_lines(recorded.quality()))
        return
    end = int(pd.Timestamp(a.end, tz="UTC").timestamp() * 1000) if a.end else int(time.time() // 3600 * 3_600_000)
    if a.search:
        out = os.path.join(os.path.dirname(a.out), "STRATEGY.md")
        text = study_search.render(study_search.run(end))
        with open(out, "w") as f:
            f.write(text)
        print(f"wrote {out}")
        return
    text = report.render(study_recorded.run(), study_year.run(end))
    with open(a.out, "w") as f:
        f.write(text)
    print(f"wrote {a.out}")


if __name__ == "__main__":
    main()
