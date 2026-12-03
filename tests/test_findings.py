"""The findings script: three numbered findings, computed from the warehouse, with coverage stated."""

import re

import pandas as pd

from helpers import run


def test_findings_are_written_and_consistent_with_the_data(project):
    run(project, "scripts/05_business_findings.py")
    text = (project / "reports/business_findings.md").read_text()
    total = float(pd.read_csv(project / "data/staging/validated_orders.csv")["total_amount"].sum())
    assert f"{total:,.2f}" in text
    assert len(re.findall(r"^## [123]\. ", text, flags=re.M)) == 3
    share = float(re.search(r"generates (\d+\.\d)% of revenue", text).group(1))
    assert 0 < share <= 100


def test_real_data_findings_state_what_is_excluded(project):
    if not (project / "metadata/source_profile.json").exists():
        return  # synthetic input: no adapter profile
    run(project, "scripts/05_business_findings.py")
    text = (project / "reports/business_findings.md").read_text()
    assert "had no Customer ID and are also excluded" in text
    assert "cancellation lines" in text
