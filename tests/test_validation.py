"""Checks on the cleaning stage and the lineage log."""

import importlib.util
import json
import sys

import pandas as pd
import pytest

from helpers import ROOT


def test_validated_data_is_clean(project):
    df = pd.read_csv(project / "data/staging/validated_orders.csv")
    assert df.isna().sum().sum() == 0
    assert not df.duplicated().any()
    assert (df["quantity"] > 0).all()
    assert (df["unit_price"] > 0).all()
    assert not df["order_date"].str.contains("/").any()
    assert (df["total_amount"] == (df["quantity"] * df["unit_price"]).round(2)).all()


def test_no_rows_lost_in_sql_layer(project, conn):
    validated = pd.read_csv(project / "data/staging/validated_orders.csv")
    assert conn.execute("SELECT COUNT(*) FROM fact_orders").fetchone()[0] == len(validated)


def test_lineage_log_covers_every_stage_with_consistent_counts(project):
    log = json.loads((project / "metadata/lineage_log.json").read_text())
    stages = {r["stage"]: r for r in log}
    for stage in ("01_ingest", "02_validate", "03_transform", "04_generate_reports"):
        assert stage in stages, f"{stage} missing from lineage log"
    for record in log:
        assert record["rows_dropped"] == record["rows_in"] - record["rows_out"]
    assert stages["02_validate"]["rows_in"] == stages["01_ingest"]["rows_out"]
    assert stages["03_transform"]["rows_in"] == stages["02_validate"]["rows_out"]


def test_slash_dates_are_converted_day_first(project):
    """DD/MM/YYYY must become the right ISO date (05/03 is 5 March, not 3 May)."""
    staged = pd.read_csv(project / "data/staging/staging_orders.csv", dtype={"order_date": str})
    validated = pd.read_csv(project / "data/staging/validated_orders.csv", dtype={"order_date": str})
    slash = staged[staged["order_date"].str.contains("/")].drop_duplicates("order_id")
    if slash.empty:
        pytest.skip("this input has no DD/MM/YYYY dates")
    expected = pd.to_datetime(slash["order_date"], format="%d/%m/%Y").dt.strftime("%Y-%m-%d")
    got = validated.set_index("order_id")["order_date"]
    kept = slash["order_id"].isin(got.index)
    assert kept.sum() > 0
    assert (got.loc[slash.loc[kept, "order_id"]].values == expected[kept].values).all()


def test_quality_summary_counts_the_date_defect(project):
    """Rows with a DD/MM/YYYY date are invalid before cleaning, so the 'before' metric must include them."""
    staged = pd.read_csv(project / "data/staging/staging_orders.csv", dtype={"order_date": str})
    slash_share = staged["order_date"].str.contains("/").mean() * 100
    summary = pd.read_csv(project / "reports/quality_score_summary.csv").set_index("metric")["value"]
    assert summary["pct_rows_with_any_issue_before"] >= slash_share - 0.01
    assert summary["pct_rows_with_any_issue_after"] <= summary["pct_rows_with_any_issue_before"]


def test_rows_with_issues_is_computed_not_hard_coded():
    spec = importlib.util.spec_from_file_location("validate_mod", ROOT / "scripts/02_validate.py")
    sys.path.insert(0, str(ROOT / "scripts"))
    try:
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
    finally:
        sys.path.remove(str(ROOT / "scripts"))
    clean = pd.DataFrame({
        "customer_email": ["a@x.com", "b@x.com"], "quantity": [1, 2], "unit_price": [1.0, 2.0],
        "product_category": ["Books", "Toys"], "order_date": ["2024-01-05", "2024-02-06"]})
    dirty = clean.copy()
    dirty.loc[0, "order_date"] = "05/01/2024"       # unconverted DD/MM/YYYY
    dirty.loc[1, "customer_email"] = "not-an-email"  # invalid email
    assert mod.rows_with_issues(clean, mod.build_validity_masks(clean)).sum() == 0
    assert mod.rows_with_issues(dirty, mod.build_validity_masks(dirty)).sum() == 2
