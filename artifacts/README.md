# Reproducibility data

The archives contain measured scheduler and request records, study configurations, and derived tables. Analysis of the saved runs needs Python 3.10 or later and works on a CPU. The trace and model used for new runs are pinned in the study configurations.

| Directory | Contents |
| --- | --- |
| [Admission study](admission/) | Controlled and Mooncake-driven simulation, a CUDA microbenchmark, and the native adjacent-swap pilot. |
| [weight-sweep](weight-sweep/) | Controlled CPU and T4 flood summaries, T4 step records, and prior trace simulator summary. |
| [t4-mooncake](t4-mooncake/) | Archived T4 pilot, 18 cases in one ZIP. |
| [t4-paired](t4-paired/) | Primary timing study, 40 cases in eight ZIPs, with queue, displacement and paired analyses and the wait-component figure. |
| [t4-pilot-timing](t4-pilot-timing/) | Retrospective timing study, 12 cases in six ZIPs, with queue, displacement and paired analyses. |
| [feasibility](feasibility/) | Frozen window features, two simulator archives, eight complete T4 archives including development, the partial block 8, and paired analyses. The collection manifest records the remaining blocks and stopping condition. |

The T4 archives retain software and hardware profiles, input and source hashes, request records, scheduler decisions and relative timing. Runtime IDs use anonymous allocation numbers to preserve same-runtime grouping. File and checkpoint hashes reflect the portable archives. The simulator block payloads are unchanged, and their portable manifests link to the rebased historical manifests. Device UUIDs, absolute runtime clocks, host metadata, complete package inventories, console logs and screenshots are excluded.

The admission study has its own [checksums](admission/SHA256SUMS) and [experiment guide](../README.md). Both RTX 3090 datasets include per-request token times, matched scheduler records and model fingerprints.

When generating fresh Fairway archives with `build_reproducibility_artifacts.py`, set `--out` to a new directory. The builder makes its checksum inventory from everything in the output directory.

## Verify and rebuild the analyses

Run from the repository root. The output directory is temporary and can be set to any local path.

```sh
(cd artifacts && sha256sum -c SHA256SUMS)
work=$(mktemp -d)

python analyze_fairway.py artifacts/t4-mooncake/colab-t4-mooncake-results.zip \
  --out "$work/t4-mooncake.md"
for study in t4-paired t4-pilot-timing; do
  mkdir -p "$work/$study"
  python analyze_fairway.py artifacts/"$study"/fairway-*-block-*.zip \
    --out "$work/$study/paired-analysis.md"
  python audit_fairway_wait.py artifacts/"$study"/fairway-*-block-*.zip \
    --out "$work/$study/queue-residence.csv"
  python analyze_displacement.py artifacts/"$study"/fairway-*-block-*.zip \
    --out "$work/$study"
done

python analyze_feasibility.py artifacts/feasibility/t4/fairway-feasibility-block-*.zip \
  --out "$work/feasibility-t4"
python analyze_feasibility.py --partial artifacts/feasibility/t4/fairway-feasibility-partial-08.zip \
  --out "$work/feasibility-t4-partial-08"
for cohort in development holdout; do
  python -m zipfile -e artifacts/feasibility/simulator-"$cohort"/blocks.zip \
    "$work/simulator-$cohort"
  python analyze_feasibility.py "$work/simulator-$cohort"/cases/*/block.json \
    --out "$work/feasibility-$cohort"
done
python audit_feasibility_development.py --results artifacts --out "$work/archived-t4-agreement.csv"
```

The figure can be regenerated with Matplotlib installed.

```sh
python plot_fairway_wait.py artifacts/t4-paired/queue-residence.csv "$work/wait-components.png"
```

For a fresh simulator replay, place the two archived manifests at their default `results/` paths if the files do not exist. The runner fetches and verifies the public trace if absent. Use fresh output paths for replay runs.

```sh
for study in t4-paired t4-pilot-timing; do
  mkdir -p "results/$study"
  test -e "results/$study/manifest.json" || cp "artifacts/$study/manifest.json" "results/$study/manifest.json"
done
python fairway_reservation_sim.py --development --out "$work/simulator-development-replay"
python fairway_reservation_sim.py --out "$work/simulator-holdout-replay"
```
