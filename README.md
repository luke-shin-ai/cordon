# Cordon

A release decision gate for QNX images. Cordon runs a fixed set of verification
scenarios against a QNX 8.0 target and reduces them to one answer per image.

Status 2026-12-01: the target side is cross built with `qcc` from QNX SDP 8.0
and two images are built with `mkqnximage`, one with the intended startup order
and one with a client before the service. Both images boot under QEMU on an
ordinary cloud VM, and the console of each boot is kept in `evidence/` together
with the build logs, the image hashes and the commit they were built from. The
host gate read those two consoles and produced one verdict per scenario, and
those verdicts are published: five of them carry the result their rule requires
and the negative control carries the FAIL it exists to produce, so `cordon gate`
exits 0 on the bundle.

Section 4.6(i) of the QNX Development License Agreement (Non-Commercial) puts
the publication of performance or functional evaluation results behind prior
written approval from BlackBerry. Devpost confirmed that approval in writing on
2026-11-30 for the results of an entrant's own tests against the entrant's own
program, which covers the PASS and FAIL of each scenario, the build output, the
serial console output and the image hashes. Nothing measured is published, and
`tools/number_scan.py` keeps it that way. See `docs/design.md`.

## What it does

Cordon publishes no measurements. It records the result of each of six
scenarios, keeps the raw console as the evidence behind each result, and deletes
from a release note any sentence that claims more than the bundle supports.

The decision is made on the host, not on the target. Each target-side step
prints one `CORDON-OBS` line per observed fact; `cordon run` reads those lines
from the serial console and applies the rule for each scenario to them.

| Command | Input | Output |
|---|---|---|
| `cordon run` | an image directory, or two captured console logs | `scenarios.json` with one result per scenario |
| `cordon gate` | a bundle | exit code 0 or 1, and the name of each scenario that disagreed |
| `cordon bundle` | a run directory | one directory with the five evidence files |
| `cordon note` | a bundle, and optionally a draft | a release note with unsupported sentences removed |
| `cordon claims` | a bundle | the claim ledger with the result each claim earned |

## What the run behind this repository produced

`host/cordon run` judged the two consoles in `evidence/run/` and wrote the six
verdicts to `evidence/gate/scenarios.json`, one row per scenario with the rule
that was applied and the exact `CORDON-OBS` lines the verdict was decided from.

| Claim | Scenario | Result | What the ledger requires |
|---|---|---|---|
| C1 | kill-consumer | PASS | PASS |
| C2 | deny-unprivileged-write | PASS | PASS |
| C3 | allow-privileged-write | PASS | PASS |
| C4 | supervised-restart | PASS | PASS |
| C5 | boot-order-violation | FAIL | FAIL, because this row is the negative control |
| C6 | all-pass | PASS | PASS |

`cordon gate` compares each row with `claims.yaml` and exits 0, so
`evidence/gate/gate.txt` holds the command it ran and the line it printed. C5 is
the row to look at twice. The misordered image was built on purpose, the check
caught it, and FAIL is the result that shows the check can tell one startup
order from the other. A reader who wants to reproduce the table without a QNX
install can run the same command on the same two console files;
`evidence/gate/README.md` carries that line.

## QNX 8.0 pieces and where they are

Every row below is QNX specific: a QNX library, a QNX mechanism, or a QNX build
step. The file and function are named so a reviewer can open them.

| QNX mechanism | File | Function or call |
|---|---|---|
| Resource manager | `target/resmgr/cordon.c` | `main` calls `dispatch_create`, `iofunc_func_init` and `resmgr_attach` for `/dev/cordon`; `cordon_read` and `cordon_write` are the handlers |
| Native message passing | `target/resmgr/cordon.c` | `dispatch_block` and `dispatch_handler` receive the client messages; `resmgr_msgread` reads the write payload from the sender |
| Security policy | `target/secpol/cordon.policy` | types `cordon_t`, `cordon_writer_t`, `cordon_probe_t`, `cordon_view_t`, `cordon_outsider_t`; class `cordon { write status }`; `allow_attach`, `channel connect` |
| Policy enforcement | `target/resmgr/cordon.c` | `secpol_get_type_id`, `secpol_get_permission` and `secpol_check_permission` on every read and write: the status check is at line 144 and the write check at line 192 of `target/resmgr/cordon.c` as committed |
| Policy load at run time | `target/boot/cordon-boot.sh` | `secpolpush`, then `secpol -Q` as the record of the policy id in force |
| Startup and boot customization | `target/boot/buildfile`, `target/boot/cordon-boot.sh` | the startup order contract, and the scenario runner appended to `post_startup.sh` by `target/boot/build-g2-image.sh` |
| Process supervision | `target/supervise/cordon-supervise.c` | `main` calls `posix_spawn` and `waitpid`, records each spawn and exit, and starts the service again under a new sequence number; the service path comes from `-s` |
| Logging | `target/resmgr/cordon.c`, `target/supervise/cordon-supervise.c` | `slog2_register` and `slog2f`, dumped on the target with `slog2info -S` |
| Cross build and image | `Makefile`, `target/boot/build-g2-image.sh` | `qcc` for four binaries, `secpolcompile` for the policy, `mkqnximage` for the image |
| Client side | `target/client/cordon-client.c`, `target/client/cordon-view.c` | `main`, `do_status`, `do_write`, `do_open`; the view is the long lived consumer |

The bonus criterion for QNX-specific technologies names six capabilities, and
each row above is one of them doing work in the gate rather than being named in
a list. The resource manager is where a verdict starts, because a scenario is
decided from the answer a client got on `/dev/cordon`. The policy is the object
under test: C2 and C3 are two rules in `target/secpol/cordon.policy`, asked on
every read and every write, and a client with no rule is refused at the channel
connect. slog2 keeps a second copy of the lines the service and the supervisor
print, so an accepted write and a restart outlive the console scroll. Startup
and boot customization is why a negative control exists: both images are built
from the same sources with the same policy, and only the order in
`post_startup.sh` differs, so C5 rests on the one variable the platform gives
you. The microkernel keeps the scenario honest: the consumer C1 kills is a
process the kernel ended.

## Build and run

Host requirements: Python 3 with PyYAML. The host CLI reads `claims.yaml` with
PyYAML, so install it first:

```bash
python3 -m pip install -r requirements.txt
```

The checks were run with CPython 3.12 and PyYAML 6.0.3.

QNX requirements: QNX SDP 8.0 on a Linux host (the SDP 8.0 host tools do not
run on macOS), `qcc` 12.2.0 with the `gcc_ntox86_64` target, `mkqnximage`,
`secpolcompile`, and `qemu-system-x86_64` on the host. The target is QEMU
x86_64; no board is needed.

```bash
source ~/qnx800/qnxsdp-env.sh
make target          # four binaries with qcc -Wall -Wextra, and the compiled policy
make images          # normal image, and the image with the client before the service
```

`make images` writes both images under `out/`, with a `build-record.txt` beside
them. Boot and judge them:

```bash
CORDON_BOOT_CMD=./boot-image.sh host/cordon run out/g2-normal \
    --negative out/g2-violated --out out/g2-run --gate
```

`CORDON_BOOT_CMD` is a program called as `CMD <imageDir> <consoleLogPath>`; with
none set, `cordon run` uses `qemu-system-x86_64` on the local machine. A console
captured earlier can be judged without booting anything:

```bash
host/cordon run --console-normal out/g2-run/console-normal.log \
    --console-negative out/g2-run/console-negative.log --out out/g2-run --gate
host/cordon bundle out/g2-run out/g2-bundle
host/cordon claims out/g2-bundle
```

`sources.json` in that run names the commit the two images were built from,
taken from `evidence/build/image.json` when the record is there, because the
checkout can be later than the build. `--build-image <file>` names a different
record, and `git rev-parse HEAD` is used only when no record exists.

Then the release note:

```bash
host/cordon note out/g2-bundle --out out/g2-note
```

`cordon note` writes the draft it received, the note that survived, a list of
removed sentences with reasons, and the whole check as JSON, all in the output
directory. A sentence survives only when every checkable claim in it is in the
bundle: a scenario name and its result, a sha256 from `image.json`, the commit
from `sources.json`, an errno from the observation lines, or a count the bundle
can confirm. A sentence with no checkable claim is removed. A sentence that
states a measurement rejects the whole note.

The default drafter is a template and needs no network, so the same bundle
always produces the same note. `--provider proxy` sends the bundle facts to an
OpenAI compatible endpoint named by `CORDON_LLM_URL`, with `CORDON_LLM_KEY` and
`CORDON_LLM_MODEL`; the answer goes through the same verifier. The recorded
evidence for this repository was produced with the template provider, offline.

## Evidence in this repository

`evidence/` holds what a reviewer needs in order to see that the project builds
and runs on QNX 8.0, and what the gate decided about that run:

| Path | Content |
|---|---|
| `evidence/build/environment.txt` | SDP and host toolchain paths, `qcc -V`, and the boot host and emulator that ran the images |
| `evidence/build/qcc.txt` | the four `qcc` cross builds and `secpolcompile`, with arguments and exit codes |
| `evidence/build/mkqnximage-normal.txt`, `-violated.txt` | the two image builds, with the mkqnximage arguments and exit codes |
| `evidence/build/image.json` | sha256 and size of every `ifs.bin` and `disk-qemu`, the QNX version string, and the commit they were built from; `cordon run` cites this commit in `sources.json` |
| `evidence/run/console-normal.log`, `console-violated.log` | the serial console of each image, as captured on the boot host |
| `evidence/run/README.md` | the boot command used, and what the console does and does not show |
| `evidence/gate/` | the bundle built from that run: `scenarios.json` with the six verdicts and the lines behind each one, the combined console, the slog2 dump, the image hashes the boot host recorded, the build commit, and `gate.txt` |

The console logs contain the boot, the target's own `CORDON-OBS` lines and the
slog2 dump. They carry no verdict, because the target records only what it
observed. The verdict is computed on the host, and `evidence/gate/` is that
computation, kept beside the consoles it came from so a reader can check a row
against the console without running anything.

## What a gate result covers, and what it does not

A bundle carries one result per scenario, the observation lines each result was
decided from, the hashes of the image that was booted, and the commit the image
was built from. The negative control is part of the design: an image whose
first client starts before the service must be caught by the startup-order rule,
and the gate expects that image to fail the rule. If such an image ever
satisfied it, the gate would fail, because then the control would say nothing
about startup order. The gate trusts the console it is given: it does not yet
sign a bundle or prove cryptographically that a console came from the image
named in `image.json`.

A bundle says nothing about whether the image is correct outside these six
scenarios, whether it meets any safety certification, or anything about speed,
rate or resource use. Section 4.6(i) of the QNX Development License Agreement
(Non-Commercial) restricts publishing the results of performance or functional
evaluation, so no measurement of speed, time, load or runtime memory appears in
this repository, in the submission text or in the video. The one number of that
kind a reader will find is the guest RAM size in the QEMU command that boots the
image, `-m 384`: it is a setting of the emulated machine, not a result from the
run. The six verdicts are published under the written approval noted at the top,
and they are the only evaluation result this repository carries. Timestamps in a
slog2 dump are event labels, not measurements.

Two substitutions are recorded here rather than hidden in a caption:

- **HAM.** QNX 8.0 ships the High Availability Manager as an optional package
  (`com.qnx.qnx800.target.os_services.ham`), and the installed baseline does
  not include it: there is no `ham` binary, no `libham` and no header under
  `$QNX_TARGET`, and the software center install path for it needs myQNX
  credentials. Restart is therefore implemented by `cordon-supervise` with
  `posix_spawn`, `waitpid` and slog2, which are the primitives a HAM rule would
  drive. Claim C4 names the supervisor, and the scenario is named
  `supervised-restart`. Enabling the real HAM is one package install and one
  entity file.
- **Screen process.** The image is built with `--graphics=no`, so there is no
  QNX Screen. The kill-consumer scenario terminates `cordon-view`, the long
  lived status consumer, which is the same kind of death: the process that
  consumes the service is gone and the service must keep answering.

## Layout

| Path | Contents |
|---|---|
| `host/cordon` | host CLI: `claims`, `run`, `gate`, `bundle`, `note` |
| `host/cordon_notes.py` | note drafter and the deterministic claim verifier |
| `target/resmgr/cordon.c` | resource manager that owns `/dev/cordon` |
| `target/secpol/cordon.policy` | security policy for the path and the custom class |
| `target/supervise/cordon-supervise.c` | starts the guarded service and starts it again after it dies |
| `target/client/cordon-client.c` | one operation per run, one observation line |
| `target/client/cordon-view.c` | the long lived status consumer that kill-consumer terminates |
| `target/boot/cordon-boot.sh` | the scenario runner that runs at the end of startup |
| `target/boot/build-g2-image.sh` | builds the normal and the misordered image with mkqnximage |
| `codelab/markdown/cordon-release-gate/` | the codelab source in the QNX codelabs metadata format |
| `codelab/render.py` | validates the codelab and renders it to static HTML for GitHub Pages |
| `evidence/` | build logs, image hashes and serial consoles of both images, and the gate's verdict on that run |
| `tools/` | style, secret, number and public fact checks used before a release |
| `requirements.txt` | the host side dependency list (PyYAML); the target side needs the QNX SDP instead |
| `claims.yaml` | the six claims, each with its scenario and the rule the scenario applies |
| `docs/design.md` | scenario contract, gate and verifier rules, and what the first run changed |

## Tests

Host tests need no QNX target and no network:

```bash
make host-test     # gate rules, judging rules, note and verifier, provenance, public surfaces, codelab format
python3 codelab/render.py --check
```

The same tests run without make:

```bash
python3 tests/test_gate.py
python3 tests/test_run.py
python3 tests/test_note.py
python3 tests/test_sources.py
python3 tests/test_facts.py
python3 tests/test_codelab.py
```

Each file also exposes one pytest entry point, so the whole set runs under
pytest as well:

```bash
python3 -m pytest tests
```

## Codelab

`codelab/markdown/cordon-release-gate/` builds a guarded device node from an
empty project, step by step, and takes its program and policy listings from the
files in this repository, so the listing and the repository cannot drift. `codelab/render.py
--out site` validates it and turns it into a static site that can be published
as it is. The rendered copy is at
https://luke-shin-ai.github.io/cordon/cordon-release-gate.html and the same
source is what the submission entry uses.

## Scope line

Fixed on purpose, so it stays finishable: one resource manager, six scenarios,
one security policy file, one supervisor, five CLI commands, one codelab.
Nothing beyond this line is added before the hackathon submission.

## License

Apache License 2.0, see `LICENSE`.
