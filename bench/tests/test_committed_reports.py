"""The committed markdown reports must be what today's code renders from the committed JSON."""

import json

import pytest

from chronobench.ablation_report import render_ablation_report
from chronobench.cli import _report_path
from chronobench.evaluate import REPO_ROOT
from chronobench.lof_report import render_unsupervised_report
from chronobench.report import render_report
from chronobench.rootrank_report import render_rootrank_report

RESULTS = REPO_ROOT / "bench" / "results"


def _load(name: str) -> dict:
    return json.loads((RESULTS / f"{name}.json").read_text())


@pytest.mark.parametrize("subset", ["small", "full"])
def test_benchmark_report(subset: str):
    assert _report_path(subset).read_text() == render_report(_load(f"rcaeval-{subset}"))


def test_rootrank_report():
    text = render_rootrank_report(
        _load("rootrank"), _load("rcaeval-full"), _load("unsupervised"), _load("nameprior")
    )
    assert (RESULTS / "RESULTS-rootrank.md").read_text() == text


def test_ablation_report():
    text = render_ablation_report(_load("ablation"), _load("rcaeval-full"))
    assert (RESULTS / "RESULTS-ablation.md").read_text() == text


def test_unsupervised_report():
    text = render_unsupervised_report(
        _load("unsupervised"), _load("rootrank"), _load("rcaeval-full")
    )
    assert (RESULTS / "RESULTS-unsupervised.md").read_text() == text
