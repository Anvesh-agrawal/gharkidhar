"""The keys file is committed to the private repo; the public Vercel preview must never read it."""
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CODE = "from app import config; print(int(bool(config.GROQ_API_KEY or config.ELEVENLABS_API_KEY or config.DEMO_ADMIN_CODE)))"


def _keys_loaded(extra: dict) -> str:
    env = {k: v for k, v in os.environ.items() if not k.startswith(("GROQ", "ELEVEN", "DEMO_ADMIN", "VERCEL", "AWS_LAMBDA"))}
    r = subprocess.run([sys.executable, "-c", CODE], cwd=ROOT, env={**env, **extra}, capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr[-300:]
    return r.stdout.strip()


def test_vercel_never_reads_key_files():
    assert _keys_loaded({"VERCEL": "1"}) == "0"


def test_aws_lambda_never_reads_key_files():
    assert _keys_loaded({"AWS_LAMBDA_FUNCTION_NAME": "x"}) == "0"
