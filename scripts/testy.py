"""Wszystkie sprawdzenia kodu naraz: testy (najwolniejsze pliki w osobnych procesach), tłumaczenia i typowe pomyłki.

    python scripts/testy.py              cały zestaw, kilkadziesiąt sekund zamiast dwóch minut
    python scripts/testy.py tests/test_core.py tests/test_bot.py

Kończy się kodem 1, gdy cokolwiek nie przeszło. Zwykłe `python -m pytest` działa tak samo, tylko po kolei.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKERS = max(2, min(9, (os.cpu_count() or 2) // 2))  # najwyżej połowa rdzeni, żeby komputer dalej działał płynnie
SLOW = ("test_landing_demo.py", "test_panel_pages.py", "test_panel_server.py", "test_recovery_copy.py", "test_panel_shortcut.py", "test_panel_docs.py",
        "test_panel_forms.py", "test_panel_look.py", "test_panel_auth.py", "test_seed_actions.py")
ENV = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONDONTWRITEBYTECODE": "1"}


def run(name: str, *args: str) -> tuple[str, int, str, float]:
    start = time.perf_counter()
    done = subprocess.run([sys.executable, "-m", *args], cwd=ROOT, env=ENV, capture_output=True, text=True, encoding="utf-8", check=False)
    return name, done.returncode, (done.stdout + done.stderr).strip(), time.perf_counter() - start


def main(files: list[str]) -> int:
    start = time.perf_counter()
    pytest = ("pytest", "-q", "-p", "no:cacheprovider")
    if files:
        jobs = [(Path(f).name, *pytest, f) for f in files]
    else:
        slow = [f"tests/{name}" for name in SLOW if (ROOT / "tests" / name).exists()]  # w publicznej kopii nie ma testu dema
        jobs = [(Path(f).name, *pytest, f) for f in slow] + [("pozostałe pliki", *pytest, *(f"--ignore={f}" for f in slow))]
        jobs += [("tłumaczenia", "app.i18n_check"), ("ruff", "ruff", "check", "--no-cache")]
    with ThreadPoolExecutor(WORKERS) as pool:
        results = list(pool.map(lambda job: run(*job), jobs))
    totals = {"passed": 0, "failed": 0, "skipped": 0, "error": 0}
    failed = False
    for name, code, output, _ in results:
        last = output.splitlines()[-1] if output else ""
        for count, word in re.findall(r"(\d+) (passed|failed|skipped|error)", last):
            totals[word] += int(count)
        if code:
            failed = True
            print(f"--- {name} ---\n{output[-4000:]}\n")
    slowest = ", ".join(f"{name} {seconds:.0f} s" for name, _, _, seconds in sorted(results, key=lambda r: -r[3])[:3])
    print(f"testy: {totals['passed']} zaliczonych, {totals['failed'] + totals['error']} nieudanych, {totals['skipped']} pominiętych"
          f" · {time.perf_counter() - start:.0f} s (najdłużej: {slowest})")
    print("WYNIK: są błędy" if failed else "WYNIK: wszystko w porządku")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(errors="replace")
    sys.exit(main(sys.argv[1:]))
