"""No-skip acceptance gate for the vpnd suite."""

import pytest

SKIPPED = []


def pytest_addoption(parser):
    parser.addoption("--fail-on-vpnd-skip", action="store_true", help="Reject skipped vpnd cases")


def pytest_sessionstart(session):
    SKIPPED.clear()


def pytest_runtest_logreport(report):
    if report.outcome == "skipped":
        SKIPPED.append(report.nodeid)


def pytest_sessionfinish(session, exitstatus):
    if SKIPPED and session.config.getoption("--fail-on-vpnd-skip"):
        session.exitstatus = pytest.ExitCode.TESTS_FAILED
