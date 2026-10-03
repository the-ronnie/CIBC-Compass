"""Lock-contention detection must recognise Linux and Windows DuckDB messages (cross-lane review finding)."""
import pytest

from insight.store import is_lock_error
from llm.gateway import _is_lock_error


@pytest.mark.parametrize("msg", [
    'IO Error: Could not set lock on file "x.duckdb": Conflicting lock is held in python (PID 1)',
    "IO Error: Cannot open file \"C:\\x.duckdb\": The process cannot access the file because it is being used by another process.",
    "IO Error: File is already open in C:\\Python\\python.exe (PID 7)",
])
def test_recognised(msg):
    assert is_lock_error(Exception(msg)) and _is_lock_error(Exception(msg))


def test_other_errors_are_not_lock_errors():
    assert not is_lock_error(Exception("Catalog Error: Table with name x does not exist"))
