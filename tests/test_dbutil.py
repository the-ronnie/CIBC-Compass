"""Unit tests for app/dbutil.py: waiting for another process that has the DuckDB file open.

The platform difference is the point: on Windows DuckDB's message is "File is already open in <exe> (PID n)",
which has no word "lock" in it, so a retry loop that only looks for "lock" never retries there.
"""
import os
import subprocess
import sys
import time

import duckdb
import pytest

from app import dbutil

LINUX = "IO Error: Could not set lock on file \"x.duckdb\": Conflicting lock is held in /usr/bin/python3 (PID 41)"
WINDOWS = "IO Error: File is already open in " + chr(10) + "C:/Python311/python.exe (PID 24552)"


@pytest.mark.parametrize("message", [LINUX, WINDOWS, "The process cannot access the file because it is being used by another process"])
def test_both_platforms_messages_are_lock_errors(message):
    assert dbutil.is_lock_error(duckdb.IOException(message))


@pytest.mark.parametrize("message", ["IO Error: No space left on device", "IO Error: Cannot open file: No such file", "boom"])
def test_other_io_errors_are_not(message):
    assert not dbutil.is_lock_error(duckdb.IOException(message))


def test_retries_a_windows_style_error_then_connects():
    calls = []

    def flaky(path, read_only):
        calls.append(path)
        if len(calls) < 3:
            raise duckdb.IOException(WINDOWS)
        return "connection"

    slept = []
    assert dbutil.connect_read_only("x", connect=flaky, sleep=slept.append) == "connection"
    assert len(calls) == 3 and len(slept) == 2


def test_gives_up_with_a_plain_message():
    def always(path, read_only):
        raise duckdb.IOException(LINUX)

    with pytest.raises(dbutil.DatabaseBusy, match="being updated by another process"):
        dbutil.connect_read_only("x", attempts=3, connect=always, sleep=lambda s: None)


def test_other_errors_are_raised_at_once():
    calls = []

    def broken(path, read_only):
        calls.append(1)
        raise duckdb.IOException("IO Error: No space left on device")

    with pytest.raises(duckdb.IOException, match="No space"):
        dbutil.connect_read_only("x", connect=broken, sleep=lambda s: None)
    assert len(calls) == 1


def test_against_a_real_second_process(tmp_path):
    """The real thing, on whatever platform this runs on: a separate process holds the write lock."""
    path = str(tmp_path / "held.duckdb")
    duckdb.connect(path).close()
    holder = subprocess.Popen([sys.executable, "-c", f"import duckdb,time; c=duckdb.connect(r'{path}'); time.sleep(30)"])
    try:
        time.sleep(1.5)  # let it take the lock
        with pytest.raises(dbutil.DatabaseBusy):
            dbutil.connect_read_only(path, attempts=2, delay=0.1)
    finally:
        holder.kill()
        holder.wait()
    deadline = time.time() + 10
    while True:  # the lock is released a moment after the process dies
        try:
            dbutil.connect_read_only(path, attempts=1).close()
            break
        except dbutil.DatabaseBusy:
            assert time.time() < deadline, "lock never released"
            time.sleep(0.2)
