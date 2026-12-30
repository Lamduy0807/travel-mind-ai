import asyncio
from pathlib import Path
from typing import Any

import pytest

from tests.unit.test_extraction import draft
from tests.unit.test_research_agent import FakeSearch
from travelmind.evaluation import (
    Case,
    CaseResult,
    Services,
    load_dataset,
    percentile,
    run_case,
    save_report,
    summarise,
)
from travelmind.llm import FakeLLMClient, LLMError, UsageLog

DATASET = load_dataset(Path("evals/milestone1.json"))


def evaluate(answer: Any, **expect: Any) -> CaseResult:
    services = Services(FakeLLMClient([answer]), FakeSearch(), UsageLog())
    case = Case(id="X", category="c", type="extraction", text="t", expect=expect)
    return asyncio.run(run_case(case, services, DATASET.today))


def test_dataset_is_well_formed() -> None:
    ids = [case.id for case in DATASET.cases]

    assert len(ids) == len(set(ids)) == 15
    for case in DATASET.cases:
        assert case.text if case.type == "extraction" else case.destination, case.id


def test_passes_when_expectations_are_met() -> None:
    result = evaluate(draft().model_dump(), guest_count=5, start_date="2027-01-15", missing=[])

    assert result.passed, result.failures


def test_reports_each_unmet_expectation() -> None:
    result = evaluate(draft(guest_count=None).model_dump(), guest_count=5, missing=[])

    assert not result.passed
    assert len(result.failures) == 4
    assert result.failures[-1].startswith("draft: ")
    assert result.failures[-2] == "no trip because of missing=['guest_count'] invalid=[]"


def test_a_misspelled_expectation_cannot_pass_silently() -> None:
    with pytest.raises(ValueError, match="unknown expectation"):
        evaluate(draft().model_dump(), guests=5)


def test_model_error_fails_the_case() -> None:
    result = evaluate(LLMError("down"), missing=[])

    assert result.failures == ("error: down",)


def test_percentile() -> None:
    assert percentile([5, 1, 3], 0.5) == 3
    assert percentile([1, 2, 3, 4], 0.95) == 4


def result(id_: str, passed: bool, cost: str | None = "0.001") -> CaseResult:
    return CaseResult(id_, "normal", "extraction", passed, () if passed else ("bad",), 100, cost)


def test_report_is_saved_and_compared(tmp_path: Path) -> None:
    first = summarise([result("A", True)], model="m", dataset="d")
    second = summarise([result("A", False), result("B", True, None)], model="m", dataset="d")

    save_report(first, tmp_path, "20261201-0900")
    path, text = save_report(second, tmp_path, "20261201-1000")

    assert path.exists()
    assert "Passed 1 of 2 (50%)" in text
    assert "Newly failing: A." in text
    assert "1 case(s) of unknown cost" in text
