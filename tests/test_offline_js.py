"""Runs the offline step-choice test (tests/js/offline_test.js) with Node, if installed."""
import shutil
import subprocess
from pathlib import Path

import pytest


@pytest.mark.skipif(not shutil.which("node"), reason="node not installed")
def test_offline_step_choice_matches_the_server():
    r = subprocess.run(["node", str(Path(__file__).parent / "js" / "offline_test.js")], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stdout + r.stderr
