# Conversion runner

Use `run` on a POSIX system to execute the same local converter once for
each item in a validated corpus. Supply the converter's name and version
for the run ledger. Use an empty or new directory for each run.

```sh
reflowbench run corpus/manifest.jsonl --out before --name converter --version 1.2 \
  --timeout 120 -- converter --format epub '{input}' '{output}'
reflowbench run corpus/manifest.jsonl --out after --name converter --version 1.3 \
  --timeout 120 -- converter --format epub '{input}' '{output}'
reflowbench registry pair corpus/manifest.jsonl before after --out reports/pairs.jsonl
```

The arguments after `--` form the converter's argument vector. The runner
executes it directly without a shell. It substitutes absolute file paths
for `{input}` and `{output}` and sets a separate temporary working
directory for each item. Supply absolute paths for any other converter
files. The converter should finish all writes before exiting. Standard
output and error are inherited from the caller. On timeout, the runner
kills the converter's process group. The timeout applies per item and
defaults to 120 seconds.

Run only trusted local commands. The temporary working directory provides
workspace isolation. The command inherits the caller's environment and
permissions and runs without an operating system sandbox.

A zero exit code requires an EPUB the scorer can read. If the converter
has a documented exit code for intentional refusals, supply it with
`--refusal-code`. A refusal must leave the output path empty. A timed-out
command, unsuccessful exit, missing EPUB, unreadable EPUB, or refusal
accompanied by an EPUB is a failed conversion. The runner attempts the
remaining items after a conversion failure and exits with status 1 if any
item failed. Invalid arguments and setup errors exit with status 2.

The output directory contains a `run.jsonl` ledger and the per-item EPUBs
or explicit refusal records. Each ledger row records the document ID,
converter name and version, source SHA-256, elapsed seconds, and outcome.
Emitted EPUBs also carry an output SHA-256 in the ledger. When the child
exits before the timeout, its exit code appears on the row. Failed and
timed-out items have only a ledger row. Pairing requires an EPUB or a
refusal record for each item on each side.
