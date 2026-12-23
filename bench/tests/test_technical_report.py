"""Every percentage in docs/report.md must be in the results file it came from.

Each claim is (words from the report, results file, section, start of the table row). The numbers in
the words must all be in that row, and a percentage in the report that no claim covers fails too.
"""

import json
import re

import pytest

from chronobench.evaluate import REPO_ROOT
from chronobench.metrics import group_of

RESULTS = REPO_ROOT / "bench" / "results"
REPORT = " ".join((REPO_ROOT / "docs" / "report.md").read_text().split())
HEADLINE, SYSTEM, FROZEN = "## Unseen root service", "## Unseen system", "## Frozen test split"
KIND, ABLATION = "## AC@3 by fault kind", "## Ablation"
NAMES = "| Service names only (reads no logs) |"
CLAIMS = [
    ("top three 52.6% of the time", "rootrank", HEADLINE, "| **RootRank**"),
    ("Guessing gets 19.8%", "rootrank", HEADLINE, "| Chance"),
    ('first", gets 28.1%', "rootrank", HEADLINE, "| First error"),
    ("never sees a label gets 51.1%", "rootrank", HEADLINE, "| Isolation Forest"),
    ("in training | 62.9%", "rootrank", FROZEN, "| **RootRank**"),
    ("| 61.4% |", "rootrank", FROZEN, NAMES),
    ("(headline) | 52.6%", "rootrank", HEADLINE, "| **RootRank**"),
    ("| 0.6% |", "rootrank", HEADLINE, NAMES),
    ("systems held out | 53.5%", "rootrank", SYSTEM, "| **RootRank**"),
    ("| 18.7% |", "rootrank", SYSTEM, NAMES),
    ("| 6.6% | 19.8% |", "rootrank", HEADLINE, "| Chance"),
    ("| 7.2% | 28.1% | 16 to 41", "rootrank", HEADLINE, "| First error"),
    ("| 7.8% | 26.5% | 14 to 40", "rootrank", HEADLINE, "| ChronoLog-H"),
    ("| 27.7% | 51.1% | 39 to 63", "rootrank", HEADLINE, "| Isolation Forest"),
    ("| 37.2% | 52.6% | 43 to 61", "rootrank", HEADLINE, "| **RootRank**"),
    ("rule by 24.5 points", "rootrank", "| RootRank minus", "| First error"),
    ("(paired interval +10.6 to +36.6)", "rootrank", "| RootRank minus", "| First error"),
    ("gap is 1.6 points (-6.4 to +8.2)", "rootrank", "| RootRank minus", "| Isolation Forest"),
    ("is 9.5 points", "unsupervised", "## Paired", "| RootRank (LightGBM lambdarank) minus Iso"),
    ("(-5.0 to +22.4)", "unsupervised", "## Paired", "| RootRank (LightGBM lambdarank) minus Iso"),
    ("finds 100.0% of code faults", "ablation", KIND, "| code fault"),
    ("in 81 of the 90 cases", "ablation", KIND, "RootRank solves"),
    ("269 cases are resource faults", "ablation", KIND, "| resource fault"),
    ("90 cases are code faults", "ablation", KIND, "| code fault"),
    ("it gets 36.8%", "ablation", KIND, "| resource fault"),
    ("Isolation Forest 35.2%", "unsupervised", "## AC@3 by fault kind", "| resource fault"),
    ("rule 20.8% and guessing 19.4%", "ablation", KIND, "| resource fault"),
    ("alone score 54.1%", "ablation", ABLATION, "| only novel templates"),
    ("drops to 40.8%", "ablation", ABLATION, "| without novel templates |"),
    ("gave 51.5%", "ablation", ABLATION, "| all features + distribution-shift"),
    ("and 51.6%", "ablation", ABLATION, "| all features + neighbour-precedence"),
    ("score to 49.1%", "ablation", ABLATION, "| all features + ChronoLog-H score"),
    ("It gets 24.5%", "rootrank", HEADLINE, "| LOF, k = 20"),
    ("folds gives 41.9%", "rootrank", HEADLINE, "| LOF, k chosen"),
    ("an F1 of 26.7%", "anomaly-v2", "## BGL", "| **v2** Isolation Forest"),
    ("scores 30.8%", "anomaly-v2", "## BGL", "| Severity rule"),
    ("from 53.2%", "autostart", "## Results", "| true start"),
    ("to 45.0%", "autostart", "## Results", "| estimated start"),
    ("dropping 40% of all lines gives 51.3%", "robustness", "## AC@3", "| 40% of lines dropped"),
]
# Not measurements of today's code: confidence levels, and the wrong value that was corrected.
NOT_RESULTS = ["are 95% bootstrap intervals", "95% interval (AC@3)", "guessing as 10.7% at AC@3"]


def _numbers(text: str) -> list[str]:
    return re.findall(r"\d+(?:\.\d+)?", re.sub(r"AC@\d|F1", "", text))


@pytest.mark.parametrize(("words", "file", "section", "row"), CLAIMS)
def test_claim_is_in_its_results_file(words: str, file: str, section: str, row: str):
    assert words in REPORT, "the report no longer says this: update the claim"
    text = (RESULTS / f"RESULTS-{file}.md").read_text()
    line = next(x for x in text[text.index(section) :].splitlines() if x.startswith(row))
    assert set(_numbers(words)) <= set(_numbers(line)), line


def test_no_percentage_is_left_unchecked():
    rest = REPORT
    for words in sorted([c[0] for c in CLAIMS] + NOT_RESULTS, key=len, reverse=True):
        rest = rest.replace(words, " ")
    assert re.findall(r".{0,40}\d%", rest) == []


def test_counts_that_no_table_holds():
    cases = json.loads((RESULTS / "rcaeval-full.json").read_text())["cases"]
    assert f"{len(cases)} cases" in REPORT
    assert f"only {len({group_of(c['case_id']) for c in cases})} such groups" in REPORT
    assert f"In {sum(not c['reachable'] for c in cases)} cases the broken service" in REPORT
    sizes = [c["candidates"] for c in cases]
    assert f"{min(sizes)} to {max(sizes)} candidate services" in REPORT
