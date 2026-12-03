"""
06_build_site.py
-----------------
Builds a single self-contained page, site/index.html, from the pipeline outputs:
data quality scorecard, revenue reconciliation checks, business findings and the
lineage trail. It has no dependencies beyond pandas and loads nothing from the
network, so it can be hosted on GitHub Pages or any static host.
"""

import html
import json
import os
from datetime import datetime, timezone

import pandas as pd

OUT_PATH = "site/index.html"


def read_csv(path):
    return pd.read_csv(path)


def table(df, number_format="{:,.2f}"):
    return df.to_html(index=False, border=0, na_rep="", float_format=number_format.format)


def findings_html(path="reports/business_findings.md"):
    out = []
    for block in open(path).read().split("\n"):
        block = block.strip()
        if block.startswith("## "):
            out.append(f"<h3>{html.escape(block[3:])}</h3>")
        elif block and not block.startswith("#") and not block.startswith("Total recognised"):
            out.append(f"<p>{html.escape(block)}</p>")
    return "\n".join(out)


def main():
    kpis = read_csv("reports/quality_score_summary.csv").set_index("metric")["value"]
    category = read_csv("reports/category_performance.csv")
    monthly = read_csv("reports/monthly_revenue.csv")
    region = read_csv("reports/region_performance.csv")

    total = float(pd.read_csv("data/staging/validated_orders.csv")["total_amount"].sum())
    checks = []
    for name, frame, col in [("Category revenue", category, "revenue"),
                             ("Monthly revenue", monthly, "total_revenue"),
                             ("Region revenue", region, "revenue")]:
        subtotal = float(frame[col].sum())
        ok = abs(subtotal - total) <= 0.005 * len(frame) + 0.01
        checks.append((name, subtotal, "PASS" if ok else "FAIL"))
    all_ok = all(c[2] == "PASS" for c in checks)
    check_rows = "".join(
        f"<tr><td>{n}</td><td class='num'>{s:,.2f}</td><td class='num'>{total:,.2f}</td>"
        f"<td><span class='tag {st.lower()}'>{st}</span></td></tr>" for n, s, st in checks)

    with open("metadata/lineage_log.json") as f:
        lineage = pd.DataFrame(json.load(f)).drop_duplicates("stage", keep="last")
    lineage = lineage[["stage", "source", "target", "rows_in", "rows_out", "rows_dropped"]]

    real = os.path.exists("metadata/source_profile.json")
    source_label = "Online Retail II (real data)" if real else "Synthetic demo data"

    page = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Data Lineage and Quality Report</title>
<style>
:root{{--bg:#f7f8fa;--card:#fff;--ink:#14202e;--dim:#5d6a7a;--line:#e1e5ea;--ok:#0f766e;--bad:#b91c1c;--accent:#1d4ed8}}
@media (prefers-color-scheme:dark){{:root{{--bg:#0e141b;--card:#161e28;--ink:#e6ebf1;--dim:#93a1b3;--line:#263241;--ok:#34d399;--bad:#f87171;--accent:#60a5fa}}}}
*{{box-sizing:border-box}} body{{margin:0;background:var(--bg);color:var(--ink);font:15px/1.5 system-ui,-apple-system,Segoe UI,Roboto,sans-serif}}
main{{max-width:1000px;margin:0 auto;padding:28px 16px 60px}} h1{{font-size:22px;margin:0 0 4px}} h2{{font-size:16px;margin:32px 0 10px}} h3{{font-size:15px;margin:16px 0 4px}}
.sub{{color:var(--dim);margin:0 0 20px}} .cards{{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:12px}}
.card{{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:14px}} .card b{{display:block;font-size:24px;font-variant-numeric:tabular-nums}} .card span{{color:var(--dim);font-size:12px}}
.panel{{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:6px 14px 14px;overflow-x:auto}}
table{{border-collapse:collapse;width:100%;font-size:13px}} th,td{{text-align:left;padding:7px 10px;border-bottom:1px solid var(--line);white-space:nowrap}} th{{color:var(--dim);font-weight:600}}
td.num,td:nth-child(n+4){{font-variant-numeric:tabular-nums}} .tag{{padding:2px 8px;border-radius:99px;font-size:12px;font-weight:600;border:1px solid currentColor}} .pass{{color:var(--ok)}} .fail{{color:var(--bad)}}
p{{margin:4px 0}} footer{{color:var(--dim);font-size:12px;margin-top:30px}}
</style></head><body><main>
<h1>Data Lineage and Quality Report</h1>
<p class="sub">Source: {html.escape(source_label)} &middot; Reconciliation: <span class="tag {'pass' if all_ok else 'fail'}">{'ALL CHECKS PASS' if all_ok else 'CHECK FAILED'}</span></p>
<div class="cards">
<div class="card"><b>{kpis['quality_score_before']:.1f} &rarr; {kpis['quality_score_after']:.1f}</b><span>Quality score, before &rarr; after</span></div>
<div class="card"><b>{kpis['pct_rows_with_any_issue_before']:.1f}% &rarr; {kpis['pct_rows_with_any_issue_after']:.0f}%</b><span>Rows with at least one issue</span></div>
<div class="card"><b>{int(kpis['rows_before']):,} &rarr; {int(kpis['rows_after']):,}</b><span>Rows, before &rarr; after cleaning</span></div>
<div class="card"><b>{int(kpis['duplicate_rows_removed']):,}</b><span>Duplicate rows removed</span></div>
</div>
<h2>Revenue reconciliation</h2>
<div class="panel"><table><tr><th>Breakdown</th><th>Sum of parts</th><th>Total revenue</th><th>Status</th></tr>{check_rows}</table></div>
<h2>Business findings</h2><div class="panel">{findings_html()}</div>
<h2>Revenue by category</h2><div class="panel">{table(category)}</div>
<h2>Revenue by month</h2><div class="panel">{table(monthly)}</div>
<h2>Lineage: latest run, stage by stage</h2><div class="panel">{table(lineage, "{:,.0f}")}</div>
<footer>Generated {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')} by scripts/06_build_site.py</footer>
</main></body></html>"""

    os.makedirs("site", exist_ok=True)
    with open(OUT_PATH, "w", encoding="utf-8") as f:
        f.write(page)
    print(f"Wrote {OUT_PATH} ({len(page):,} bytes), reconciliation {'PASS' if all_ok else 'FAIL'}")
    if not all_ok:
        raise SystemExit("Reconciliation failed - refusing to publish.")


if __name__ == "__main__":
    main()
