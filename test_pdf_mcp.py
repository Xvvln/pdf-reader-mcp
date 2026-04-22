"""Run the automated test suite."""

from __future__ import annotations

import sys

import pytest


if __name__ == "__main__":
    raise SystemExit(pytest.main(["tests", *sys.argv[1:]]))
