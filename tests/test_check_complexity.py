from pathlib import Path

import pytest

from tools.check_complexity import LIMIT, main, measure, problems, read_exceptions


def branches(count: int) -> str:
    """A function of complexity count + 1."""
    lines = "".join(f"    if x == {n}:\n        return {n}\n" for n in range(count))
    return f"def f(x):  # noqa: C901\n{lines}    return -1\n"


def test_measures_functions_above_the_limit_despite_noqa(tmp_path: Path) -> None:
    (tmp_path / "a.py").write_text(branches(LIMIT))
    (tmp_path / "b.py").write_text(branches(LIMIT - 1))
    assert measure(tmp_path) == {"a.py::f": LIMIT + 1}


def test_an_unlisted_function_above_the_limit_fails() -> None:
    assert problems({"a.py::f": 11}, {}) == ["a.py::f: complexity 11 (allowed 10); split it"]


def test_a_listed_function_passes_but_must_not_grow() -> None:
    assert problems({"a.py::f": 13}, {"a.py::f": 13}) == []
    assert problems({"a.py::f": 14}, {"a.py::f": 13}) != []


def test_an_outdated_entry_fails() -> None:
    assert "remove it" in problems({}, {"a.py::f": 13})[0]
    assert "lower its value" in problems({"a.py::f": 12}, {"a.py::f": 13})[0]


def test_reads_entries_and_rejects_one_without_a_reason() -> None:
    assert read_exceptions("# note\n\na.py::f 13  # parser\n") == {"a.py::f": 13}
    with pytest.raises(ValueError):
        read_exceptions("a.py::f 13\n")


def test_the_command_fails_for_new_complex_code(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "a.py").write_text(branches(LIMIT))
    assert main() == 1
    (tmp_path / "tools").mkdir()
    exceptions = tmp_path / "tools" / "complexity-exceptions.txt"
    exceptions.write_text(f"a.py::f {LIMIT + 1}  # from before the gate\n")
    assert main() == 0
    exceptions.write_text("a.py::f\n")
    assert main() == 1
    assert "expected" in capsys.readouterr().out


def test_a_second_function_of_the_same_name_is_not_covered(tmp_path: Path) -> None:
    (tmp_path / "a.py").write_text(branches(LIMIT) + "\n\n" + branches(LIMIT))
    measured = measure(tmp_path)
    assert measured == {"a.py::f": LIMIT + 1, "a.py::f#2": LIMIT + 1}
    assert len(problems(measured, {"a.py::f": LIMIT + 1})) == 1
