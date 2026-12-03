"""
05_business_findings.py
------------------------
Computes headline business findings from the warehouse and writes them to
reports/business_findings.md. Every number is calculated from the data in
data/processed/warehouse.db, so the same script produces honest findings for
the real Online Retail II run or for the synthetic demo data.

Findings:
    1. Market concentration   - share of revenue by region/country
    2. Seasonality            - peak month and Q4 share of revenue
    3. Customer concentration - share of revenue from the top 10% of customers,
                                plus repeat-purchase rate
    (+ returns, when metadata/source_profile.json exists from the adapter)
"""

import json
import os
import sqlite3

import pandas as pd

DB_PATH = "data/processed/warehouse.db"
PROFILE_PATH = "metadata/source_profile.json"
OUT_PATH = "reports/business_findings.md"
MONTH = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def pct(x):
    return f"{x * 100:.1f}%"


def build_findings(conn):
    total = conn.execute("SELECT SUM(total_amount) FROM fact_orders").fetchone()[0]
    findings = []

    # 1. Market concentration -------------------------------------------------
    region = pd.read_sql("SELECT region, revenue FROM vw_region_performance", conn)
    region = region[region["region"] != "Unknown"].sort_values("revenue", ascending=False)
    top = region.iloc[0]
    rest = region.iloc[1:]
    rest_total = rest["revenue"].sum()
    top3_rest = rest.head(3)
    findings.append((
        "Revenue depends heavily on one market"
        if top["revenue"] / total > 0.5 else "Revenue is spread across markets",
        f"{top['region']} generates {pct(top['revenue'] / total)} of revenue. "
        f"Among the other {len(rest)} markets, the top three "
        f"({', '.join(top3_rest['region'])}) hold {pct(top3_rest['revenue'].sum() / rest_total)} "
        f"of the non-{top['region']} revenue.",
    ))

    # 2. Seasonality ----------------------------------------------------------
    monthly = pd.read_sql("SELECT order_year, order_month, total_revenue FROM vw_monthly_revenue", conn)
    full = monthly.sort_values(["order_year", "order_month"]).iloc[1:-1]  # first/last month may be partial
    if full.empty:
        full = monthly
    by_month = full.groupby("order_month")["total_revenue"].mean()
    peak_m = int(by_month.idxmax())
    low_m = int(by_month.idxmin())
    q4_share = monthly.loc[monthly["order_month"] >= 10, "total_revenue"].sum() / monthly["total_revenue"].sum()
    findings.append((
        f"Revenue peaks in {MONTH[peak_m - 1]}",
        f"Averaged over complete months, {MONTH[peak_m - 1]} is the strongest month "
        f"({by_month[peak_m]:,.0f} per month) and {MONTH[low_m - 1]} the weakest "
        f"({by_month[low_m]:,.0f}), a {by_month[peak_m] / by_month[low_m]:.1f}x gap. "
        f"October to December account for {pct(q4_share)} of all revenue in the data.",
    ))

    # 3. Customer concentration -----------------------------------------------
    cust = pd.read_sql("SELECT lifetime_orders, lifetime_spend FROM dim_customer", conn)
    cust = cust.sort_values("lifetime_spend", ascending=False)
    n_top = max(1, round(len(cust) * 0.10))
    top_share = cust["lifetime_spend"].head(n_top).sum() / cust["lifetime_spend"].sum()
    repeat = (cust["lifetime_orders"] > 1).mean()
    findings.append((
        "A small group of customers drives revenue"
        if top_share > 0.3 else "Customer revenue is fairly evenly spread",
        f"The top 10% of customers ({n_top:,} of {len(cust):,}) generate {pct(top_share)} "
        f"of revenue. {pct(repeat)} of customers ordered more than once.",
    ))

    # 4. Returns (only when the adapter produced a source profile) ------------
    if os.path.exists(PROFILE_PATH):
        with open(PROFILE_PATH) as f:
            p = json.load(f)
        text = (
            f"{p['cancellation_lines']:,} cancellation lines worth {abs(p['cancellation_value']):,.0f} "
            f"were excluded from revenue, equal to {pct(abs(p['cancellation_value']) / total)} "
            f"of recognised sales."
        )
        if "missing_customer_id_sales_value" in p:
            uncovered = p["missing_customer_id_sales_value"]
            text += (
                f" A further {p['missing_customer_id_sales_lines']:,} sales lines worth {uncovered:,.0f} "
                f"had no Customer ID and are also excluded, so every figure on this page covers "
                f"identified customers only ({pct(uncovered / (total + uncovered))} of sales value "
                f"is not covered)."
            )
        findings.append(("Returns, and revenue this analysis does not cover", text))
    return findings, total


def main():
    conn = sqlite3.connect(DB_PATH)
    try:
        findings, total = build_findings(conn)
    finally:
        conn.close()

    lines = [f"# Business findings\n\nTotal recognised revenue: {total:,.2f}\n"]
    for i, (title, body) in enumerate(findings, 1):
        lines.append(f"## {i}. {title}\n\n{body}\n")
    text = "\n".join(lines)
    with open(OUT_PATH, "w") as f:
        f.write(text)
    print(text)


if __name__ == "__main__":
    main()
