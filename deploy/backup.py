"""Online backup via SQLite's consistent snapshot API. Does not start a worker."""

import argparse
import os
import sqlite3
from contextlib import closing
from pathlib import Path


def backup(source, destination):
    if not source.is_file():
        raise FileNotFoundError(source)
    fd = os.open(destination, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    os.close(fd)
    try:
        with (
            closing(
                sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True)
            ) as live,
            closing(sqlite3.connect(destination)) as copy,
        ):
            live.backup(copy)
            if copy.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
                raise ValueError("integrity check failed")
            if copy.execute("PRAGMA foreign_key_check").fetchall():
                raise ValueError("invalid references")
            copy.execute("SELECT id FROM notices LIMIT 1")
    except BaseException:
        destination.unlink()
        raise


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    backup(args.source, args.destination)
