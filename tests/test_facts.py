#!/usr/bin/env python3
"""Public surface tests for the claim ledger and the verdicts a text states.

Synthetic bundle and synthetic ledger only, no QNX target needed.

Run: python3 tests/test_facts.py
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FACTS = ROOT / "tools" / "public_facts.py"

ROWS = [
    ("C1", "kill-consumer", "PASS"),
    ("C2", "deny-unprivileged-write", "PASS"),
    ("C3", "allow-privileged-write", "PASS"),
    ("C4", "supervised-restart", "PASS"),
    ("C5", "boot-order-violation", "FAIL"),
    ("C6", "all-pass", "PASS"),
]

BUNDLE_FILES = ["scenarios.json", "console.log", "slog2.txt", "image.json", "sources.json"]


def write_bundle(base: Path, manifest: bool = True) -> Path:
    bundle = base / "bundle"
    bundle.mkdir()
    scenarios = [{"name": name, "verdict": verdict, "rule": "a rule", "evidence": []}
                 for _, name, verdict in ROWS]
    (bundle / "scenarios.json").write_text(json.dumps({"scenarios": scenarios}), encoding="utf-8")
    (bundle / "console.log").write_text(
        "CORDON-OBS client role=order-probe op=status result=OK\nboot-order=PASS\nCORDON-G2-COMPLETE\n",
        encoding="utf-8")
    (bundle / "slog2.txt").write_text("CORDON-SLOG2-BEGIN\ncordon up seq=1\n", encoding="utf-8")
    (bundle / "image.json").write_text(
        json.dumps({"normal": {"booted": {}}, "negative": {"booted": {}}}), encoding="utf-8")
    (bundle / "sources.json").write_text(
        json.dumps({"repo_commit": "0" * 40}), encoding="utf-8")
    if manifest:
        (bundle / "manifest.json").write_text(
            json.dumps({"files": BUNDLE_FILES, "complete": True}), encoding="utf-8")
    return bundle


def write_claims(base: Path, result_of: dict | None = None, status: str = "verified",
                 name: str = "claims.yaml") -> Path:
    lines = ["version: 3", "claims:"]
    for cid, scenario, verdict in ROWS:
        recorded = (result_of or {}).get(scenario, verdict)
        lines += [
            f"  - id: {cid}",
            f"    statement: claim {cid}.",
            f"    scenario: {scenario}",
            f"    status: {status}",
            f"    expected_result: {verdict}",
            f"    result: {recorded}",
        ]
    path = base / name
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def surface(base: Path, name: str, text: str) -> Path:
    path = base / name
    path.write_text(text, encoding="utf-8")
    return path


def facts(bundle: Path, claims: Path, text: Path) -> int:
    return subprocess.run(
        [sys.executable, str(FACTS), "--bundle", str(bundle), "--claims", str(claims), str(text)],
        capture_output=True).returncode


def main() -> int:
    failures = []
    agreeing = (
        "## What the run produced\n\n"
        "| Claim | Scenario | Result |\n|---|---|---|\n"
        "| C1 | kill-consumer | PASS |\n"
        "| C5 | boot-order-violation | FAIL |\n"
    )
    disagreeing = agreeing.replace("| C5 | boot-order-violation | FAIL |", "| C5 | boot-order-violation | PASS |")

    base = Path(tempfile.mkdtemp(prefix="cordon-facts-"))
    bundle = write_bundle(base)
    claims = write_claims(base)

    if facts(bundle, claims, surface(base, "agreeing.md", agreeing)) != 0:
        failures.append("a surface that states the recorded verdict should pass")

    if facts(bundle, claims, surface(base, "disagreeing.md", disagreeing)) != 1:
        failures.append("a surface that states a verdict the run did not produce should fail")

    wrong = write_claims(base, result_of={"boot-order-violation": "PASS"}, name="wrong.yaml")
    if facts(bundle, wrong, surface(base, "wrong-ledger.md", agreeing)) != 1:
        failures.append("a ledger whose result disagrees with the run should fail")

    stale = write_claims(base, status="declared", name="stale.yaml")
    if facts(bundle, stale, surface(base, "stale-ledger.md", agreeing)) != 1:
        failures.append("a ledger that still says declared should fail")

    run_dir = write_bundle(Path(tempfile.mkdtemp(prefix="cordon-run-")), manifest=False)
    if facts(run_dir, claims, surface(base, "run-dir.md", agreeing)) != 0:
        failures.append("a run directory without a manifest should be accepted as a bundle")

    if failures:
        for f in failures:
            print("FAIL:", f)
        return 1
    print("PASS: 5 public surface cases")
    return 0


def test_script() -> None:
    """The public surface rules, as pytest sees them."""
    assert main() == 0


if __name__ == "__main__":
    sys.exit(main())
