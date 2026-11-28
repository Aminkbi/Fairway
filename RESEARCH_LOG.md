# Fairway measurement study log

| Stage | Decision or observation | Record |
| --- | --- | --- |
| Prior pilot | Three historical Mooncake windows showed two reservations. Archived head-step counts lacked elapsed intervals. | [Raw pilot](results/t4-mooncake/colab-t4-mooncake-results.zip) |
| Nov 27, before new GPU outcomes | Fixed offsets 4,000 and 12,000, original and doubled offered rates, 48 measured IDs after eight warmups, five policies and two order-reversed repeats. Source, model, trace and per-window input hashes were recorded. | [Primary protocol](fairway_paired_config.json) |
| Nov 27, collection | Colab refused a second session. An idle T4 allocated to the previous study ran the paired experiment in a separate directory. Each five-policy block was exported and checked locally. | [Primary run](results/t4-paired/manifest.json) |
| Nov 27, measurement audit | Verified scheduler decisions and request-level elapsed time. The offline queue audit recovers pre-head host gaps left in the live logger’s residual time. | [Clock conventions](TIMING.md) |
| Nov 27, after the first primary blocks | Chose all three historical pilot windows for a separate two-policy, two-repeat remeasurement at original rate. Their prior positive and negative outcomes were known at selection. | [Supplemental protocol](fairway_pilot_timing_config.json) |
| Nov 28, research-direction check | Examined the history of running requests in the saved batches. Validated reconstructed running-set occupancy, earlier overtakes and the FCFS negative control. Reviewed displacement accounting against published scheduling work and the native vLLM v0.34.0 option. | [Analysis](analyze_displacement.py) · [Related work](RELATED_WORK.md) |
| Nov 28, recovery | Five supplemental blocks were on disk. Reran only offset 0, repeat 2 (both policies), on a fresh free Colab T4. The new runtime ID had the same recorded hardware/software profile. Validated all 12 supplemental cases together and kept the original five exports. | [Recovered block](results/t4-pilot-timing/fairway-pilot-timing-block-06.zip) · [Merged manifest](results/t4-pilot-timing/manifest.json) |
