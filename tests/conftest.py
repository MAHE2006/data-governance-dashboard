import os
import shutil
import sqlite3

import pytest

from helpers import build_project, make_online_retail, run


@pytest.fixture(scope="session", params=["generated_data", "online_retail_format"])
def project(request, tmp_path_factory):
    """A fully executed copy of the pipeline.

    generated_data        -> synthetic generator (or your own file if RAW_ORDERS_CSV is set)
    online_retail_format  -> small fixture in the real Online Retail II layout, via the adapter
    Every test that uses this fixture therefore runs against both inputs.
    """
    proj = build_project(tmp_path_factory.mktemp(request.param))
    if request.param == "generated_data":
        supplied = os.environ.get("RAW_ORDERS_CSV")
        if supplied:
            shutil.copy(supplied, proj / "data/raw/raw_orders.csv")
    else:
        source = proj / "online_retail_fixture.csv"
        make_online_retail().to_csv(source, index=False)
        run(proj, "scripts/00b_adapt_online_retail.py", str(source))
    run(proj, "main.py")
    return proj


@pytest.fixture(scope="session")
def conn(project):
    connection = sqlite3.connect(project / "data/processed/warehouse.db")
    yield connection
    connection.close()
