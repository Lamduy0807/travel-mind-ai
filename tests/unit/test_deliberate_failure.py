"""Fails on purpose, to show that GitHub refuses the merge (T5.4). Never merge this."""


def test_that_always_fails() -> None:
    assert 1 + 1 == 3, "deliberate failure"
