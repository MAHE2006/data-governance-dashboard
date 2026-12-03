"""Reconciliation tests: every breakdown must add back up to total revenue.

These guard against the two defects found in review:
  * a fan-out join (dim_product with several rows per product) that
    multiplied category revenue;
  * unconverted DD/MM/YYYY dates that landed in a blank month.
"""

import re
import sqlite3

import pandas as pd
import pytest

ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def scalar(conn, sql):
    return conn.execute(sql).fetchone()[0]


def tolerance(n_groups):
    """Each group is ROUNDed to 2 decimals, so allow half a cent per group."""
    return 0.005 * n_groups + 0.01


@pytest.fixture
def total_revenue(project):
    """Independent expectation: sum the validated CSV with pandas, not SQL."""
    validated = pd.read_csv(project / "data/staging/validated_orders.csv")
    return float(validated["total_amount"].sum())


def test_fact_table_equals_validated_data(conn, total_revenue):
    assert scalar(conn, "SELECT SUM(total_amount) FROM fact_orders") == pytest.approx(total_revenue, abs=0.01)


@pytest.mark.parametrize("view, amount_col", [
    ("vw_category_performance", "revenue"),
    ("vw_monthly_revenue", "total_revenue"),
    ("vw_region_performance", "revenue"),
])
def test_view_totals_equal_total_revenue(conn, total_revenue, view, amount_col):
    df = pd.read_sql(f"SELECT {amount_col} FROM {view}", conn)
    assert df[amount_col].sum() == pytest.approx(total_revenue, abs=tolerance(len(df)))


@pytest.mark.parametrize("report, amount_col", [
    ("category_performance.csv", "revenue"),
    ("monthly_revenue.csv", "total_revenue"),
    ("region_performance.csv", "revenue"),
])
def test_exported_reports_equal_total_revenue(project, total_revenue, report, amount_col):
    """These CSVs are what Power BI loads, so they must reconcile too."""
    df = pd.read_csv(project / "reports" / report)
    assert df[amount_col].sum() == pytest.approx(total_revenue, abs=tolerance(len(df)))


def test_dim_product_has_one_row_per_product(conn):
    rows = scalar(conn, "SELECT COUNT(*) FROM dim_product")
    distinct = scalar(conn, "SELECT COUNT(DISTINCT product_id) FROM dim_product")
    in_facts = scalar(conn, "SELECT COUNT(DISTINCT product_id) FROM fact_orders")
    assert rows == distinct == in_facts


def test_category_join_does_not_change_row_count(conn):
    joined = scalar(conn, "SELECT COUNT(*) FROM fact_orders f JOIN dim_product p ON f.product_id = p.product_id")
    assert joined == scalar(conn, "SELECT COUNT(*) FROM fact_orders")


def test_unknown_category_only_when_product_is_always_unknown(project, conn):
    validated = pd.read_csv(project / "data/staging/validated_orders.csv")
    always_unknown = set(validated.groupby("product_id")["product_category"]
                         .agg(lambda s: (s == "Unknown").all()).loc[lambda s: s].index)
    unknown_in_dim = {r[0] for r in conn.execute(
        "SELECT product_id FROM dim_product WHERE product_category = 'Unknown'")}
    assert unknown_in_dim == always_unknown


def test_every_order_has_a_real_month(conn):
    bad_dates = [d for (d,) in conn.execute("SELECT DISTINCT order_date FROM fact_orders")
                 if d is None or not ISO_DATE.match(d)]
    assert bad_dates == []
    assert scalar(conn, "SELECT COUNT(*) FROM vw_monthly_revenue "
                        "WHERE order_year IS NULL OR order_month IS NULL") == 0


def test_no_amount_mismatches(conn):
    assert scalar(conn, "SELECT COUNT(*) FROM vw_anomalies_amount_mismatch") == 0


def test_the_fanout_bug_would_be_caught(conn):
    """Meta-test: re-create the old defect and prove the reconciliation check fails on it."""
    mem = sqlite3.connect(":memory:")
    conn.backup(mem)
    mem.executescript("""
        DROP TABLE dim_product;
        CREATE TABLE dim_product AS
            SELECT product_id, 'A' AS product_category FROM fact_orders GROUP BY product_id
            UNION ALL
            SELECT product_id, 'B' FROM fact_orders GROUP BY product_id;
    """)
    total = scalar(mem, "SELECT SUM(total_amount) FROM fact_orders")
    category_sum = scalar(mem, "SELECT SUM(revenue) FROM vw_category_performance")
    mem.close()
    assert category_sum == pytest.approx(2 * total, abs=0.05)
    assert abs(category_sum - total) > 1  # the reconciliation tests above would fail here
