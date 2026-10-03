"""Opening the shared DuckDB file safely from the app. No Streamlit, so it is testable.

DuckDB lets one process write at a time. While a pipeline step (`make score`, `make features`, an import)
holds the file, anyone else's connection fails. The error text differs by platform:

    Linux / macOS   "Could not set lock on file ... Conflicting lock is held in ..."
    Windows         "File is already open in <python.exe> (PID n)"      <- no word "lock" in it

so matching only on "lock" never retries on Windows. `is_lock_error` matches both.
"""

from __future__ import annotations

import time

import duckdb

_LOCK_MARKERS = ("lock", "already open", "being used by another process")


class DatabaseBusy(RuntimeError):
    """Another process has held the database for the whole time we were willing to wait."""


def is_lock_error(error: BaseException) -> bool:
    text = str(error).lower()
    return any(marker in text for marker in _LOCK_MARKERS)


def connect_read_only(
    path: str, attempts: int = 20, delay: float = 0.5, *, connect=None, sleep=time.sleep
) -> duckdb.DuckDBPyConnection:
    """A read-only connection, waiting up to roughly attempts x delay seconds for a writer to finish.
    Raises DatabaseBusy if the lock never clears; any other error is raised as it is."""
    connect = connect or duckdb.connect
    last: Exception | None = None
    for _ in range(attempts):
        try:
            return connect(path, read_only=True)
        except duckdb.IOException as e:
            if not is_lock_error(e):
                raise
            last = e
            sleep(delay)
    raise DatabaseBusy(
        "The database is being updated by another process (for example a scoring or feature job). "
        "Wait a moment and reload the page."
    ) from last
