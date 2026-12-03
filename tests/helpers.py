"""Shared test helpers: build an isolated copy of the project and run it."""

import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent


def build_project(dest: Path) -> Path:
    """Copy the code (not the data) into `dest` so a test run never touches the real project."""
    for name in ("scripts", "sql"):
        shutil.copytree(ROOT / name, dest / name, ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copy(ROOT / "main.py", dest / "main.py")
    for d in ("data/raw", "data/staging", "data/processed", "metadata", "reports"):
        (dest / d).mkdir(parents=True, exist_ok=True)
    return dest


def run(project: Path, *args: str) -> subprocess.CompletedProcess:
    result = subprocess.run([sys.executable, *args], cwd=project, capture_output=True, text=True)
    assert result.returncode == 0, (
        f"`python {' '.join(args)}` failed\n--- stdout ---\n{result.stdout}\n--- stderr ---\n{result.stderr}"
    )
    return result


DESCRIPTIONS = {
    "85123A": "WHITE HANGING HEART T-LIGHT HOLDER",
    "22423": "REGENCY CAKESTAND 3 TIER",
    "47566": "PARTY BUNTING",
    "84879": "ASSORTED COLOUR BIRD ORNAMENT",
    "21212": "PACK OF 72 RETROSPOT CAKE CASES",
    "POST": "POSTAGE",
}
COLUMNS = ["Invoice", "StockCode", "Description", "Quantity", "InvoiceDate",
           "Price", "Customer ID", "Country"]


def make_online_retail(n_invoices: int = 40, seed: int = 0) -> pd.DataFrame:
    """A SMALL FIXTURE in the exact column layout of Online Retail II.

    It is synthetic test data, not the real dataset. It reproduces the real file's
    quirks: cancellation invoices ('C...'), a bad-debt 'A...' invoice, missing
    Customer IDs, alphanumeric StockCodes, exact duplicate lines, a zero price and
    one unparseable date.
    """
    rng = np.random.default_rng(seed)
    rows = []
    for i, day in enumerate(pd.date_range("2010-01-05", "2010-12-20", periods=n_invoices)):
        for code in rng.choice(list(DESCRIPTIONS), size=3, replace=False):
            rows.append([str(500001 + i), code, DESCRIPTIONS[code],
                         int(rng.integers(1, 10)), day.strftime("%Y-%m-%d %H:%M:%S"),
                         round(float(rng.uniform(0.5, 20)), 2), float(12000 + i % 7),
                         "United Kingdom" if i % 3 else "France"])
    sales = pd.DataFrame(rows, columns=COLUMNS)

    extras = pd.DataFrame([
        ["C600001", "22423", DESCRIPTIONS["22423"], -2, "2010-03-01 09:00:00", 9.95, 12001.0, "United Kingdom"],
        ["C600002", "47566", DESCRIPTIONS["47566"], -5, "2010-03-02 09:00:00", 4.50, 12002.0, "France"],
        ["C600003", "21212", DESCRIPTIONS["21212"], -1, "2010-03-03 09:00:00", 1.25, 12003.0, "France"],
        ["A700001", "B", "Adjust bad debt", 1, "2010-03-04 09:00:00", -500.0, np.nan, "United Kingdom"],
        ["500900", "47566", DESCRIPTIONS["47566"], 3, "2010-04-01 09:00:00", 4.50, np.nan, "United Kingdom"],
        ["500901", "47566", DESCRIPTIONS["47566"], 1, "2010-04-02 09:00:00", 4.50, np.nan, "United Kingdom"],
        ["500902", "22423", DESCRIPTIONS["22423"], 2, "2010-04-03 09:00:00", 0.0, 12004.0, "France"],
        ["500903", "22423", DESCRIPTIONS["22423"], 2, "not a date", 5.0, 12005.0, "France"],
    ], columns=COLUMNS)
    duplicates = sales.head(2)  # exact duplicate lines
    return pd.concat([sales, duplicates, extras], ignore_index=True)
