#!/usr/bin/env python3
"""Provenance tests: sources.json cites the commit the images were built from.

A run judged from a captured console happens after the build, so the checkout
HEAD is usually later than the commit the images came from. The record written
beside a run must name the build commit, and the release note verifier must then
drop a sentence that claims any other commit. The regression below is the one
that mattered: a note that cited the judging checkout instead of the build.

Run: python3 tests/test_sources.py
"""

from __future__ import annotations

import importlib.machinery
import importlib.util
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "host"))

import cordon_notes as notes  # noqa: E402


def load() -> Any:
    loader = importlib.machinery.SourceFileLoader("cordon_cli", str(ROOT / "host" / "cordon"))
    spec = importlib.util.spec_from_loader("cordon_cli", loader)
    if spec is None:
        raise RuntimeError("host/cordon cannot be loaded as a module")
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


CORDON = load()

BUILD_COMMIT = "e5b0a825925b97e53d88bb458306f6ed31d3e251"
LATER_COMMIT = "bee3d6dc299ba92e09701c6f6d8cfef5b435c699"
IFS = "a" * 64
NEG = "b" * 64


def write_build_record(root: Path, commit: str) -> Path:
    record = root / "evidence" / "build" / "image.json"
    record.parent.mkdir(parents=True)
    record.write_text(json.dumps({
        "recorded": "2026-11-26T09:53:51Z",
        "sources": {"repo_commit": commit},
        "images": {"normal": {"ifs.bin": {"sha256": IFS, "bytes": 11054096}},
                   "violated": {"ifs.bin": {"sha256": NEG, "bytes": 11054100}}},
    }), encoding="utf-8")
    return record


def make_bundle(root: Path, sources: dict) -> Path:
    d = root / "bundle"
    d.mkdir()
    scenarios = {"scenarios": [
        {"name": "kill-consumer", "verdict": "PASS", "rule": "the consumer is terminated",
         "evidence": ["kill target=view pid=300 result=OK"]},
        {"name": "deny-unprivileged-write", "verdict": "PASS", "rule": "the write is refused",
         "evidence": ["client role=probe op=write result=ERR errno=13(Permission denied)"]},
        {"name": "allow-privileged-write", "verdict": "PASS", "rule": "the writer is accepted",
         "evidence": ["client role=writer op=write result=OK bytes=22"]},
        {"name": "supervised-restart", "verdict": "PASS", "rule": "the service is started again",
         "evidence": ["supervise respawn kind=respawn next_seq=2"]},
        {"name": "boot-order-violation", "verdict": "FAIL", "rule": "the image earned FAIL",
         "evidence": ["client role=order-probe op=status result=ERR errno=2(No such file)"]},
        {"name": "all-pass", "verdict": "PASS", "rule": "all five pass",
         "evidence": ["kill-consumer=PASS"]},
    ]}
    image = {"qnx_version": "QNX test 8.0.0 2026/10/30 x86pc x86_64",
             "normal": {"booted": {"normal-ifs.bin": {"sha256": IFS}}},
             "negative": {"booted": {"violated-ifs.bin": {"sha256": NEG}}}}
    (d / "scenarios.json").write_text(json.dumps(scenarios), encoding="utf-8")
    (d / "image.json").write_text(json.dumps(image), encoding="utf-8")
    (d / "sources.json").write_text(json.dumps(sources), encoding="utf-8")
    (d / "console.log").write_text(
        "QNX test 8.0.0 2026/10/30-09:10:05EDT x86pc x86_64\nCORDON-G2-COMPLETE mode=normal\n",
        encoding="utf-8")
    (d / "slog2.txt").write_text("cordon respawn kind=respawn next_seq=2\n", encoding="utf-8")
    return d


def sentence_is_kept(report: dict, text: str) -> bool:
    for row in report["units"]:
        if row["text"] == text:
            return row["kept"]
    return False


def codes_for(report: dict, text: str) -> list:
    for row in report["units"]:
        if row["text"] == text:
            return [d["code"] for d in row["defects"]]
    return []


def main() -> int:
    failures = []
    tmp = Path(tempfile.mkdtemp(prefix="cordon-sources-"))

    # The build record beats HEAD, on a checkout that has one.
    record = write_build_record(tmp / "checkout", BUILD_COMMIT)
    rec = CORDON.sources_record(root=tmp / "checkout")
    if rec.get("repo_commit") != BUILD_COMMIT:
        failures.append("sources.json should cite the commit in evidence/build/image.json")
    if not str(rec.get("repo_commit_source", "")).endswith("evidence/build/image.json"):
        failures.append("sources.json should name the build record it took the commit from")

    # An explicitly named build record is used as given.
    other = write_build_record(tmp / "named", LATER_COMMIT)
    rec = CORDON.sources_record(build_image=other, root=tmp / "checkout")
    if rec.get("repo_commit") != LATER_COMMIT:
        failures.append("an explicitly named build record should win over the default one")

    # No build record: git HEAD is the fallback, and it is labelled as such.
    if shutil.which("git"):
        repo = tmp / "git-only"
        repo.mkdir()
        (repo / "README.md").write_text("plain checkout\n", encoding="utf-8")
        for args in (("init", "-q"), ("add", "README.md"),
                     ("-c", "user.name=test", "-c", "user.email=test@example.invalid",
                      "commit", "-q", "-m", "one")):
            subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)
        head = subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"],
                              check=True, capture_output=True, text=True).stdout.strip()
        rec = CORDON.sources_record(root=repo)
        if rec.get("repo_commit") != head:
            failures.append("a checkout without a build record should fall back to git HEAD")
        if rec.get("repo_commit_source") != "git rev-parse HEAD":
            failures.append("the fallback should say it came from git rev-parse HEAD")

    # The repository itself ships a build record, and the record is what the run cites.
    shipped = ROOT / "evidence" / "build" / "image.json"
    if shipped.exists():
        want = json.loads(shipped.read_text(encoding="utf-8"))["sources"]["repo_commit"]
        rec = CORDON.sources_record()
        if rec.get("repo_commit") != want:
            failures.append("the run in this repository should cite the shipped build commit")

    # A note that claims a later commit is dropped; the build commit is kept.
    sources = CORDON.sources_record(root=tmp / "checkout")
    bundle = notes.load_bundle(make_bundle(tmp / "checkout", sources), ROOT / "claims.yaml")
    if bundle.commit != BUILD_COMMIT:
        failures.append("the bundle should carry the build commit from sources.json")

    draft = notes.draft(bundle)
    if BUILD_COMMIT not in draft:
        failures.append("the draft should name the build commit")
    if LATER_COMMIT in draft:
        failures.append("the draft should not name a commit the images were not built from")

    good = f"The run was built from commit {BUILD_COMMIT}. [sources]"
    if not sentence_is_kept(notes.verify(draft + "\n" + good + "\n", bundle), good):
        failures.append("a sentence with the build commit should be kept")

    stale = f"The run was built from commit {LATER_COMMIT}. [sources]"
    report = notes.verify(draft + "\n" + stale + "\n", bundle)
    if sentence_is_kept(report, stale):
        failures.append("a sentence with a later commit should be dropped")
    if "unverified-commit" not in codes_for(report, stale):
        failures.append("a later commit should be reported as unverified-commit")

    if failures:
        for f in failures:
            print("FAIL:", f)
        return 1
    print("PASS: 8 provenance cases")
    return 0


def test_script() -> None:
    """The provenance rule, as pytest sees them."""
    assert main() == 0


if __name__ == "__main__":
    sys.exit(main())
