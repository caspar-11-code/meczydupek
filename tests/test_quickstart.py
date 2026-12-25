"""Szybki start (QUICKSTART.md): config/config.demo.yaml musi się wczytać, a w kopii z przykładowym planem
podgląd ma działać bez Jiry, Discorda i tokenów. W tym repozytorium plik leży w eksport/config/."""
import json
import os
import subprocess
import sys

import pytest

from app.config import ROOT, load_config

DEMO = next((p for p in (ROOT / "config" / "config.demo.yaml", ROOT / "eksport" / "config" / "config.demo.yaml")
             if p.exists()), None)
needs_demo = pytest.mark.skipif(DEMO is None, reason="brak config.demo.yaml")


@needs_demo
def test_demo_config_loads():
    cfg = load_config(DEMO)
    assert cfg.language == "en"
    assert cfg.mode == "shadow"
    assert not cfg.ai.enabled


@needs_demo
def test_demo_preview_runs_without_jira(tmp_path):
    plan = json.loads((ROOT / "data" / "plan_seed.json").read_text(encoding="utf-8"))
    cfg = load_config(DEMO)
    if not {o["imie"] for o in plan["osoby"]} <= set(cfg.people):
        pytest.skip("plan zespołu, nie przykładowy – test działa w publicznej kopii")
    out = tmp_path / "podglad.md"
    env = {**os.environ, "MECZYDUPEK_CONFIG": str(DEMO), "PYTHONIOENCODING": "utf-8"}
    run = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "preview.py"), "--od", "04/01/2027", "--dni", "14", "--wyjscie", str(out)],
        env=env, capture_output=True, text=True, encoding="utf-8", cwd=ROOT,
    )
    assert run.returncode == 0, run.stderr
    text = out.read_text(encoding="utf-8")
    assert "starts sending reminders" in text
    assert "example.atlassian.net" in text