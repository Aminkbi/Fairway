# Who pays for an earlier dispatch?

This study follows the effects of one legal admission swap through a mixed-output LLM serving queue. It asks whether the promoted request, requests already present, and the full offered workload agree on the direction of the TTFT effect.

In a controlled model with high load and tight KV capacity, the promoted request received its first token sooner while summed TTFT increased at a seed-weighted 29.2% of 189 selected sites. In a separate replay driven by 41 Mooncake ToolAgent windows, the 40-block model reduced aggregate first-token wait at horizon eight and increased it by drain. Future arrivals contributed the increase. The model results characterize the stated workloads and service assumptions.

- [Manuscript](output/pdf/earlier-dispatch.pdf) · [LaTeX](MANUSCRIPT.tex) · [Bibliography](references.bib)
- [Controlled simulation](docs/controlled-simulation.md) · [Mooncake replay](docs/mooncake-replay.md) · [Native RTX 3090 pilot](docs/native-pilot.md) · [Result artifacts](artifacts/admission)
- [Literature and competing directions](docs/literature-review.md) · [Historical evidence audit](docs/fairway-audit.md) · [Independent review and venue fit](docs/peer-review.md) · [Research log](docs/research-log.md)

Run the CPU tests and regenerate the two studies from the repository root.

```sh
python3 -m unittest discover
python3 -m admission.run_dispatch
python3 -m admission.run_trace_dispatch
python3 -m admission.plot_dispatch
python3 -m admission.plot_trace_dispatch
```

The plot commands use ReportLab 4.4.9. The Mooncake command downloads the pinned ToolAgent trace when needed and verifies its SHA-256. To rebuild the paper with TeX Live, run `pdflatex MANUSCRIPT`, `bibtex MANUSCRIPT`, and `pdflatex MANUSCRIPT` twice.

The [Fairway study archive](archive/fairway/README.md) contains the earlier paper and links to its original measurements.
