"""Test-wide defaults. Services require API keys by default (v1.2.0); the suite runs most tests in the
explicit local-development open mode, and the tests that prove the secure default remove this opt-out."""

from __future__ import annotations

import pytest


@pytest.fixture(autouse=True)
def _local_dev_open_mode(monkeypatch):
    monkeypatch.setenv("AML_RISKIQ_DEV_OPEN_MODE", "1")
