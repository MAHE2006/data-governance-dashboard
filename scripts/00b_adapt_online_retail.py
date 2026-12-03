"""
00b_adapt_online_retail.py
---------------------------
Maps the real UCI / Kaggle "Online Retail II" (or the older "Online Retail")
file onto the pipeline's raw_orders schema, so main.py runs on real data.

Usage (from the project root):
    python scripts/00b_adapt_online_retail.py path/to/online_retail_II.csv
    python scripts/00b_adapt_online_retail.py path/to/online_retail_II.xlsx
    python main.py            # sees data/raw/raw_orders.csv and skips the generator

Accepts .csv (UTF-8 or Latin-1) and .xlsx (all sheets are concatenated).

What it does, and what it deliberately does NOT invent
------------------------------------------------------
Source column            -> raw_orders column
  Invoice / InvoiceNo      -> order_id          digits of the invoice number
  Customer ID              -> customer_id       rows without one are dropped
  (none in source)         -> customer_email    surrogate customer<ID>@retail.invalid
  StockCode                -> product_id        stable integer code per StockCode
  Description              -> product_category  RULE-BASED bucket (see CATEGORY_RULES)
  Quantity / Price         -> quantity / unit_price
  InvoiceDate              -> order_date        ISO YYYY-MM-DD
  Country                  -> region
  (none in source)         -> payment_method    "Unknown"

Rows removed here (counted in metadata/source_profile.json, not silently):
  * cancellation invoices (start with "C") - profiled as returns, not revenue
  * non-sales invoices (e.g. "A..." bad-debt adjustments)
  * rows with no Customer ID
  * rows whose InvoiceDate cannot be parsed
Row-level problems such as duplicates, zero prices and negative quantities are
left for 02_validate.py so the lineage log shows where they were removed.

The source has no product category. CATEGORY_RULES is an illustrative keyword
classification; category findings are only as good as these rules.
"""

import json
import re
import sys

import pandas as pd

from lineage_tracker import LineageTracker

RAW_OUT = "data/raw/raw_orders.csv"
PROFILE_OUT = "metadata/source_profile.json"
STOCK_MAP_OUT = "metadata/stockcode_map.csv"

# Normalised header (lowercase letters only) -> internal name
COLUMN_ALIASES = {
    "invoice": "invoice", "invoiceno": "invoice",
    "stockcode": "stock_code",
    "description": "description",
    "quantity": "quantity",
    "invoicedate": "invoice_date",
    "price": "unit_price", "unitprice": "unit_price",
    "customerid": "customer_id",
    "country": "region",
}
REQUIRED = {"invoice", "stock_code", "quantity", "invoice_date",
            "unit_price", "customer_id", "region"}

# First match wins; anything unmatched becomes "Other".
CATEGORY_RULES = [
    ("Christmas & Seasonal", r"\b(CHRISTMAS|XMAS|ADVENT|SANTA|SNOWMAN|SNOWFLAKE|EASTER)\b"),
    ("Lighting & Candles", r"\b(CANDLE|CANDLES|LANTERN|LAMP|T-LIGHT|TEALIGHT|LIGHT|LIGHTS)\b"),
    ("Bags & Storage", r"\b(BAG|BAGS|BASKET|BOX|TIN|JAR|STORAGE|CASE|TRUNK|CRATE)\b"),
    ("Kitchen & Dining", r"\b(MUG|CUP|TEA|TEAPOT|PLATE|BOWL|CAKE|SPOON|BAKING|CUTLERY|LUNCH|BOTTLE|GLASS|JUG)\b"),
    ("Party & Gifts", r"\b(PARTY|BUNTING|BALLOON|GIFT|WRAP|CARD|RIBBON|BIRTHDAY|CRACKER)\b"),
    ("Stationery & Craft", r"\b(PEN|PENCIL|NOTEBOOK|STICKER|STAMP|PAPER|CRAFT|BOOK)\b"),
    ("Home Decor", r"\b(FRAME|CUSHION|HEART|SIGN|DOORMAT|CLOCK|MIRROR|DECORATION|HOOK|HANGING|WALL|HOLDER)\b"),
]
COMPILED_RULES = [(name, re.compile(pat)) for name, pat in CATEGORY_RULES]


def categorise(description):
    text = str(description).upper()
    for name, pattern in COMPILED_RULES:
        if pattern.search(text):
            return name
    return "Other"


def read_source(path):
    if path.lower().endswith((".xlsx", ".xls")):
        sheets = pd.read_excel(path, sheet_name=None)
        return pd.concat(sheets.values(), ignore_index=True)
    try:
        return pd.read_csv(path)
    except UnicodeDecodeError:
        return pd.read_csv(path, encoding="ISO-8859-1")


def adapt(path):
    tracker = LineageTracker(log_path="metadata/lineage_log.json")

    df = read_source(path)
    df = df.rename(columns={c: COLUMN_ALIASES[re.sub(r"[^a-z]", "", c.lower())]
                            for c in df.columns
                            if re.sub(r"[^a-z]", "", c.lower()) in COLUMN_ALIASES})
    missing = REQUIRED - set(df.columns)
    if missing:
        raise ValueError(f"{path} is missing expected columns: {sorted(missing)}")
    if "description" not in df.columns:
        df["description"] = ""

    rows_in = len(df)
    invoice = df["invoice"].astype(str).str.strip()
    gross = df["quantity"] * df["unit_price"]

    # ---- profile what we are about to remove, so nothing disappears silently ----
    is_cancel = invoice.str.upper().str.startswith("C")
    is_sale_invoice = invoice.str.fullmatch(r"\d+")
    profile = {
        "source_file": str(path),
        "rows_in": int(rows_in),
        "cancellation_lines": int(is_cancel.sum()),
        "cancellation_value": round(float(gross[is_cancel].sum()), 2),
        "non_sales_invoice_lines": int((~is_cancel & ~is_sale_invoice).sum()),
        "missing_customer_id_lines": int(df["customer_id"].isna().sum()),
        # Sales lines dropped below for having no Customer ID. Reported with their
        # value so findings can say how much revenue the analysis does not cover.
        "missing_customer_id_sales_lines": int((df["customer_id"].isna() & is_sale_invoice).sum()),
        "missing_customer_id_sales_value": round(
            float(gross[df["customer_id"].isna() & is_sale_invoice].sum()), 2),
        "zero_or_negative_price_lines": int((df["unit_price"] <= 0).sum()),
        "exact_duplicate_lines": int(df.duplicated().sum()),
    }

    df = df[is_sale_invoice].copy()                       # drops C... and A... invoices
    invoice = invoice[is_sale_invoice]
    df = df[df["customer_id"].notna()].copy()
    invoice = invoice[df.index]

    order_date = pd.to_datetime(df["invoice_date"], errors="coerce")
    profile["unparseable_date_lines"] = int(order_date.isna().sum())
    keep = order_date.notna()
    df, invoice, order_date = df[keep].copy(), invoice[keep], order_date[keep]

    stock = df["stock_code"].astype(str).str.strip().str.upper()
    product_id, stock_codes = pd.factorize(stock, sort=True)
    stock_map = (pd.DataFrame({"stock_code": stock, "description": df["description"].astype(str)})
                 .drop_duplicates("stock_code").set_index("stock_code").loc[stock_codes]
                 .rename_axis("stock_code").reset_index())
    stock_map.insert(0, "product_id", range(1, len(stock_map) + 1))
    stock_map.to_csv(STOCK_MAP_OUT, index=False)

    customer_id = df["customer_id"].astype("int64")
    out = pd.DataFrame({
        "order_id": invoice.astype("int64"),
        "customer_id": customer_id,
        "customer_email": "customer" + customer_id.astype(str) + "@retail.invalid",
        "product_id": product_id + 1,
        "product_category": df["description"].map(categorise),
        "quantity": df["quantity"].astype("int64"),
        "unit_price": df["unit_price"].astype("float64"),
        "order_date": order_date.dt.strftime("%Y-%m-%d"),
        "region": df["region"].astype(str).str.strip(),
        "payment_method": "Unknown",
    })
    out["total_amount"] = (out["quantity"] * out["unit_price"]).round(2)
    out.to_csv(RAW_OUT, index=False)

    profile["rows_out"] = int(len(out))
    with open(PROFILE_OUT, "w") as f:
        json.dump(profile, f, indent=2)

    tracker.log_stage(
        stage_name="00b_adapt_online_retail",
        source=str(path),
        target=RAW_OUT,
        rows_in=rows_in,
        rows_out=len(out),
        columns=list(out.columns),
        transformation=("Mapped Online Retail columns to raw_orders schema; removed cancellations, "
                        "non-sales invoices, rows without Customer ID, unparseable dates; "
                        "derived category from Description keywords."),
        extra=profile,
    )
    return out, profile


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    adapt(sys.argv[1])
