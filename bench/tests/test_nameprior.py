import pandas as pd

from chronobench.nameprior import rank_by_name, run_name_prior
from chronobench.rootrank import ranks_for


def _table(*cases: tuple[str, str]) -> pd.DataFrame:
    """One row per candidate service; the features are never used, so there are none."""
    rows = [
        (c, s, int(s == root)) for c, root in cases for s in ("ads", "cart", "db", "web", "zip")
    ]
    return pd.DataFrame(rows, columns=["case_id", "service", "label"])


def test_the_usual_culprit_comes_first():
    train = _table(("re2ob_web_cpu_1", "web"), ("re2ob_web_mem_1", "web"), ("re2ob_db_cpu_1", "db"))
    ranked = rank_by_name(train, _table(("re2ob_web_disk_1", "web")), seed=0)
    assert ranked["re2ob_web_disk_1"][:2] == ["web", "db"]


def test_another_system_teaches_it_nothing_so_the_order_is_random_but_repeatable():
    train = _table(("re2ob_zip_cpu_1", "zip"))
    held = _table(*((f"re2ss_zip_cpu_{i}", "zip") for i in range(200)))
    ranked = rank_by_name(train, held, seed=1)
    assert ranked == rank_by_name(train, held, seed=1) != rank_by_name(train, held, seed=2)
    first = pd.Series([services[0] for services in ranked.values()]).value_counts()
    assert set(first.index) == {"ads", "cart", "db", "web", "zip"} and first.max() < 80


def test_holding_out_whole_services_defeats_it():
    """The point of the headline protocol: the held-out culprit was never seen as a culprit."""
    table = _table(
        *((f"re2ob_{s}_{f}_1", s) for s in ("cart", "db", "web", "zip") for f in ("cpu", "mem"))
    )
    # With every service in training, the four culprits always come ahead of the innocent one.
    assert max(ranks_for(rank_by_name(table, table, seed=0))) <= 4
    # Hold one out and its three fellow culprits are ranked ahead of it.
    held = table["case_id"].str.contains("_zip_")
    assert min(ranks_for(rank_by_name(table[~held], table[held], seed=0))) >= 4


def test_every_protocol_covers_the_same_cases_for_every_seed():
    cases = [
        (f"re2{y}_{s}_cpu_{i}", s) for y in ("ob", "ss") for s in ("db", "web") for i in (1, 2)
    ]
    result = run_name_prior(_table(*cases))
    for kind in ("service", "system", "frozen"):
        ids = result[kind]["case_ids"]
        assert all(len(r) == len(ids) for r in result[kind]["ranks_by_seed"].values())
    assert result["service"]["case_ids"] == sorted(c for c, _ in cases)
