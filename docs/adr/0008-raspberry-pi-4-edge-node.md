# ADR-0008: Raspberry Pi 4 as the prototype edge node

Status: Accepted
Date: 2026-12-15
Deciders: the team (the supervision meeting forms show the Pi 4 in use for the sensors by sprint 4)
Supersedes: [ADR-0003](0003-raspberry-pi-3b-edge-node.md)

## Context

ADR-0003 chose the Raspberry Pi 3B for Prototype 1 because it was the hardware the team had. The team then moved the prototype to a Raspberry Pi 4 Model B with 2 GB of RAM (1.8 GB usable) and a Logitech C270 USB webcam, running Debian 13.

The sensors were read from the Pi 4 by sprint 4, the detector first ran on it in sprint 6, and Ricardo Villarreal benchmarked it on 9 December, in sprint 8 ([HiveMind_RPi4_Benchmark](https://github.com/Smart-Hive-DSD-20262/HiveMind_RPi4_Benchmark), report `HiveMind_RPi4_Test_Report.pdf`, data in `data/summary.json`). YOLO11n v2 ran on the CPU with PyTorch and 3 threads, over 429 frames per input size:

| Input | p50 | p95 | Frames/s | Detector process RAM | SoC max | Throttling |
|---|---|---|---|---|---|---|
| 640 px | 840.6 ms | 871.3 ms | 1.19 | 448 MB | 78.4 C | none (0x0) |
| 320 px | 249.1 ms | 255.1 ms | 3.99 | 416 MB | 78.9 C | none (0x0) |

The whole system peaked at 667 MB. At 320 px about 27 % of the Varroa detections were lost. In a live webcam test some bees were classified as wasp on single frames.

## Decision

The prototype edge node is the Raspberry Pi 4 Model B 2 GB. The detector runs at 640 px, which meets `T_INF` (1.0 s at the 95th percentile, NFR-10) with p95 871 ms and keeps the Varroa detections that 320 px loses.

The live demo holds each simulated node to this device: a 1800 MB memory limit and the measured time per frame (`demo/simulator/edge.py`, `EDGE_INFER_MS` = 841 with the measured spread).

## Consequences

- NFR-10 is met and measured on the real device, not estimated.
- Memory is no longer the tight limit it was on the 1 GB Pi 3B: the detector and the node services fit in well under half of the RAM.
- Heat: the SoC reached 78.9 C in a 6 minute run, just under the 80 C where the firmware starts to cap the clock. The benchmark report advises active cooling for continuous use; a long run in the sun is not tested (48 h soak test, SCRUM-91).
- Power: the Pi 4 draws more than the Pi 3B. The [power budget](../02-hardware/power-budget.md) was written for the Pi 3B and has to be re-measured with the INA219. Battery-only autonomy (NFR-01) was already out of reach, and PoE stays the design answer.
- The benchmark used PyTorch. The demo runs the same model exported to ONNX with onnxruntime; no ONNX numbers are claimed for the Pi. Exporting to NCNN or ONNX, or INT8, is the report's main recommendation for speed.
