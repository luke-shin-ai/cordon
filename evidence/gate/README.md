# The gate's verdict on the run in `evidence/run`

This directory is the bundle `cordon bundle` writes out of a run directory, and
the run it came from judged the two serial consoles in `../run/`.

| File | Content |
|---|---|
| `scenarios.json` | one row per scenario: the verdict, the rule applied, and the `CORDON-OBS` lines it was decided from |
| `console.log` | both serial consoles, with the boot host's header lines |
| `slog2.txt` | the slog2 dump the target printed during each boot |
| `image.json` | sha256 of the IFS and the disk that were booted, and the QNX version string |
| `sources.json` | the commit the images were built from, and the toolchain targets |
| `manifest.json` | the five file names, and that all five are present |
| `gate.txt` | the command that produced the bundle, and the exit code it returned |

`scenarios.json` holds five PASS rows and one FAIL row. The FAIL is C5,
`boot-order-violation`, the negative control: the image that row describes was
built with a client before the service, so the startup-order rule is supposed to
catch it. `cordon gate` compares every row with the claim ledger in the
repository root, which expects exactly that combination, and exits 0.

`image.json` names the images through the hashes the boot host wrote into the
console headers, and `sources.json` cites the commit those images were built
from. That commit comes from `../build/image.json` and not from this checkout,
because documents were committed after the images were built.

To recompute a row, both the consoles and the host CLI are in the repository:

```bash
host/cordon run --console-normal evidence/run/console-normal.log \
    --console-negative evidence/run/console-violated.log --out out/run --gate
```

That command is the one in `gate.txt`, run from the repository root.
