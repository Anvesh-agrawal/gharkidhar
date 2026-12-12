"""Runs the hands-free state machine test (tests/js/handsfree_test.js) with Node, if installed."""
import shutil
import subprocess
from pathlib import Path

import pytest


@pytest.mark.skipif(not shutil.which("node"), reason="node not installed")
def test_handsfree_state_machine():
    r = subprocess.run(["node", str(Path(__file__).parent / "js" / "handsfree_test.js")], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stdout + r.stderr
