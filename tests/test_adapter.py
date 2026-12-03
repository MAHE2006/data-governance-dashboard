"""The Online Retail II adapter: what it keeps, what it removes, and that it counts both."""

import json

import pandas as pd
import pytest

from helpers import build_project, make_online_retail, run


@pytest.fixture(scope="module")
def adapted(tmp_path_factory):
    proj = build_project(tmp_path_factory.mktemp("adapter"))
    source = make_online_retail()
    source.to_csv(proj / "source.csv", index=False)
    run(proj, "scripts/00b_adapt_online_retail.py", str(proj / "source.csv"))
    raw = pd.read_csv(proj / "data/raw/raw_orders.csv")
    profile = json.loads((proj / "metadata/source_profile.json").read_text())
    return proj, source, raw, profile


def test_profile_counts_match_the_source(adapted):
    _, source, _, profile = adapted
    cancelled = source["Invoice"].str.startswith("C")
    assert profile["rows_in"] == len(source)
    assert profile["cancellation_lines"] == int(cancelled.sum()) == 3
    assert profile["cancellation_value"] == round(
        float((source.loc[cancelled, "Quantity"] * source.loc[cancelled, "Price"]).sum()), 2)
    assert profile["non_sales_invoice_lines"] == 1
    assert profile["missing_customer_id_lines"] == int(source["Customer ID"].isna().sum())
    assert profile["exact_duplicate_lines"] == 2
    assert profile["unparseable_date_lines"] == 1


def test_output_rows_are_exactly_the_valid_sales_lines(adapted):
    _, source, raw, profile = adapted
    is_sale = source["Invoice"].str.fullmatch(r"\d+")
    has_customer = source["Customer ID"].notna()
    has_date = pd.to_datetime(source["InvoiceDate"], errors="coerce").notna()
    assert len(raw) == profile["rows_out"] == int((is_sale & has_customer & has_date).sum())
    assert not raw["order_id"].isin([600001, 600002, 600003, 700001]).any()


def test_output_matches_pipeline_schema(adapted):
    _, _, raw, _ = adapted
    assert list(raw.columns) == ["order_id", "customer_id", "customer_email", "product_id",
                                 "product_category", "quantity", "unit_price", "order_date",
                                 "region", "payment_method", "total_amount"]
    assert raw["order_date"].str.fullmatch(r"\d{4}-\d{2}-\d{2}").all()
    assert (raw["total_amount"] == (raw["quantity"] * raw["unit_price"]).round(2)).all()


def test_category_rules_and_stock_code_mapping(adapted):
    proj, _, raw, _ = adapted
    stock_map = pd.read_csv(proj / "metadata/stockcode_map.csv")
    assert stock_map["stock_code"].is_unique  # alphanumeric codes like 85123A get one integer id each
    merged = raw.drop_duplicates("product_id").merge(stock_map, on="product_id")
    category = dict(zip(merged["stock_code"], merged["product_category"]))
    assert category["47566"] == "Party & Gifts"
    assert category["85123A"] == "Lighting & Candles"
    assert category["21212"] == "Kitchen & Dining"
    assert category["22423"] == "Other"
    assert raw.groupby("product_id")["product_category"].nunique().max() == 1


def test_profile_reports_the_revenue_dropped_for_missing_customer_id(adapted):
    """Dropping lines with no Customer ID changes the revenue base, so its size must be on record."""
    _, source, _, profile = adapted
    is_sale = source["Invoice"].str.fullmatch(r"\d+")
    no_customer = source["Customer ID"].isna() & is_sale
    assert profile["missing_customer_id_sales_lines"] == int(no_customer.sum()) == 2
    assert profile["missing_customer_id_sales_value"] == pytest.approx(
        float((source.loc[no_customer, "Quantity"] * source.loc[no_customer, "Price"]).sum()), abs=0.01)
