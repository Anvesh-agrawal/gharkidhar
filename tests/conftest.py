"""Shared test setup: Mumbai time is pinned to 12:00 noon, so the night-time closing on
the demo route (Market gali, 11 pm - 6 am) doesn't change results when tests run at night.
Tests about night closings set the demo clock or pass now_min themselves."""
import pytest

from app import hours


@pytest.fixture(autouse=True)
def _noon():
    old = hours.FIXED_NOW
    hours.FIXED_NOW = 12 * 60
    yield
    hours.FIXED_NOW = old
