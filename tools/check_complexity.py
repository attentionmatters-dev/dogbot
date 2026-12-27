"""Fail if a function is more complex than the quality gate allows.

Cyclomatic complexity per function is limited to 10 (code quality standard of
the software factory). Ruff measures it (rule C901). Functions from before the
gate are listed in ``tools/complexity-exceptions.txt`` with their measured
value and a reason. The list only gets shorter: a listed function must not
become more complex, and an entry that is no longer needed fails the check.
``noqa`` comments have no effect here.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

LIMIT = 10
EXCEPTIONS_FILE = Path("tools/complexity-exceptions.txt")
ENTRY = re.compile(r"(?P<function>\S+::\S+)\s+(?P<value>\d+)\s+#\s*\S.*")
MESSAGE = re.compile(r"`(?P<name>.+)` is too complex \((?P<value>\d+) > \d+\)")


def read_exceptions(text: str) -> dict[str, int]:
    """Parse ``path::function value  # reason`` lines; anything else is an error."""
    exceptions: dict[str, int] = {}
    for number, raw in enumerate(text.splitlines(), start=1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        entry = ENTRY.fullmatch(line)
        if entry is None:
            raise ValueError(
                f"{EXCEPTIONS_FILE}:{number}: expected 'path::function value  # reason': {line}"
            )
        exceptions[entry["function"]] = int(entry["value"])
    return exceptions


def problems(measured: dict[str, int], exceptions: dict[str, int]) -> list[str]:
    """Compare the functions above the limit with the exceptions."""
    found = []
    for function, value in sorted(measured.items()):
        allowed = exceptions.get(function, LIMIT)
        if value > allowed:
            found.append(f"{function}: complexity {value} (allowed {allowed}); split it")
    for function, value in sorted(exceptions.items()):
        now = measured.get(function)
        if now is None:
            found.append(f"{function}: no longer above {LIMIT}; remove it from {EXCEPTIONS_FILE}")
        elif now < value:
            found.append(f"{function}: now {now}; lower its value in {EXCEPTIONS_FILE}")
    return found


def parse(report: str, root: Path) -> dict[str, int]:
    """Functions above the limit from Ruff's JSON report.

    A further function of the same name in a file gets a number (``run#2``), so
    that an exception never covers more than one function.
    """
    measured: dict[str, int] = {}
    for item in json.loads(report):
        match = MESSAGE.fullmatch(item["message"])
        if match is None:
            raise ValueError(f"unexpected Ruff message: {item['message']}")
        function = f"{Path(item['filename']).relative_to(root).as_posix()}::{match['name']}"
        name, number = function, 1
        while name in measured:
            number += 1
            name = f"{function}#{number}"
        measured[name] = int(match["value"])
    return measured


def measure(root: Path) -> dict[str, int]:
    command = ["ruff", "check", "--isolated", "--ignore-noqa", "--no-cache", "--exit-zero"]
    command += ["--select", "C901", "--config", f"lint.mccabe.max-complexity={LIMIT}"]
    command += ["--output-format", "json", str(root)]
    return parse(subprocess.run(command, capture_output=True, text=True, check=True).stdout, root)


def main() -> int:
    text = EXCEPTIONS_FILE.read_text(encoding="utf-8") if EXCEPTIONS_FILE.exists() else ""
    try:
        exceptions = read_exceptions(text)
    except ValueError as error:
        print(error)
        return 1
    found = problems(measure(Path.cwd()), exceptions)
    for problem in found:
        print(problem)
    if found:
        return 1
    print(f"Complexity is at most {LIMIT}, except for {len(exceptions)} listed function(s).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
