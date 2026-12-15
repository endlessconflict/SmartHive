# Final requirements and their verification

Status: Final for the end-of-course presentation (December 2026). Supersedes the open parameters of the Sprint 2 presentation.

This page closes the loop on the requirements. The Sprint 2 presentation stated the functional and non-functional requirements in EARS syntax (ISO/IEC/IEEE 29148) with parameters still in brackets, such as `[T_AUT]` and `[T_INF]`. Below, each parameter gets the value the project worked with, each requirement gets the method that verified it and the result, and the requirements added during the project are listed at the end. The node requirements in [objectives and requirements](objectives-and-requirements.md) keep their own numbering (FR-01 to FR-13 of the design document); where they overlap, the table says so.

Status values:

- **Verified**: checked by an automated test or by the end-to-end verifier of the demo (`demo/verify`, run in CI on every pull request).
- **Verified (simulated hardware)**: the node's real software passed the check, with the sensor or camera replaced by the simulator. The same check on the Raspberry Pi is still open.
- **Estimated**: the number comes from a model or a published benchmark, not from a measurement on our hardware.
- **Not met**: the design cannot meet it as it stands; the row says what would.

## Parameters

| Parameter | Value used | Where it comes from | Agreed with the customer? |
|---|---|---|---|
| `R_SAMPLE` sampling interval | 60 s on the node (configurable); 10 s in the demo | Node default in `config.example.toml` | Working assumption (EL-05) |
| `R_CAPTURE` image capture | A still every 5 s, two per second while there is motion at the entrance | camd design; demo simulator | Working assumption (EL-06) |
| `T_OFFLINE` maximum time offline without loss | 7 days (outbox retention); about two weeks fit on the SD card | [Storage budget](../05-backend/03-edge-node-software.md#storage-budget) | Working assumption (EL-09) |
| `T_INF` inference time, 95th percentile | 1.0 s per frame | SmartHive-Vision evaluation plan | Team decision |
| `T_AUT` autonomy on battery | Not fixed. The 47 to 66 Wh pack lasts about 11 to 26 h with the Pi always on | [Power budget](../02-hardware/power-budget.md) | Open (EL-13 area). Design answer: PoE over the existing cable, pack as UPS |
| `E_T`, `E_H` sensor error | ±2 °C, ±5 % RH (DHT11 datasheet) | Hardware review notes | Accepted as a known limit of the prototype |
| `IP_MIN` enclosure | IP65 proposed | Sprint 2 presentation | Open: enclosure not built |

## Functional requirements

| ID | Requirement (EARS) | Node FR | Verification | Result |
|---|---|---|---|---|
| FR-01 | When the sampling interval elapses, the node shall measure the hive temperature and record it with its timestamp. | FR-01, FR-08 | Unit tests (`edge/raspberry/tests/test_dht11.py`); verifier: every node sends a fresh, plausible, clock-synced value every ~10 s | Verified (simulated hardware) |
| FR-02 | When the sampling interval elapses, the node shall measure the hive humidity and record it with its timestamp. | FR-02, FR-08 | As FR-01 | Verified (simulated hardware) |
| FR-03 | When the image capture interval elapses, the node shall acquire an image and record it with its timestamp. | FR-03, FR-09 | Verifier: kept frames carry `captured_at` and reach the API | Verified (simulated camera in the demo). The prototype uses a Logitech C270 USB webcam, tested live on the Pi 4; the entrance mounting is open (SCRUM-33) |
| FR-04 | When an image is acquired, the node shall preprocess it and run the pest detection model locally. | FR-04, FR-05 | Pi 4 benchmark: YOLO11n v2 on the node's CPU over 429 frames ([HiveMind_RPi4_Benchmark](https://github.com/Smart-Hive-DSD-20262/HiveMind_RPi4_Benchmark)); demo: the same model (ONNX) runs on every analyzed frame inside each node's container | Verified on the Raspberry Pi 4 and in the demo |
| FR-05 | When a detection result exists, the node shall transmit that result to the gateway instead of the full image. | FR-05 | `edge/scripts/storage_check.py`: 97.6 % of the image volume never leaves the node; only threat, Varroa, periodic and a small random sample are kept | Verified |
| FR-07 | While a connection to the gateway exists, the node shall transmit pending data and mark them as sent only after an acknowledgment. | FR-07 | `test_uplink.py`; MQTT QoS 1, a row is marked sent only after PUBACK | Verified |
| FR-08 | If transmission is unavailable, then the node shall keep storing data locally and retransmit it when the connection returns. | FR-06, FR-13 | Verifier: broker stopped for a minute, the gap fills in afterwards with no duplicates | Verified |
| FR-12 | The node shall report the state of its acquisition, storage and transmission processes. | FR-12 | Verifier: every node's `health` message (SoC temperature, throttling, memory, outbox, battery, inference times) is stored by the server | Verified (simulated hardware) |
| FR-14 | When a detection exceeds the confidence threshold, the system shall send an in-app and an email alert to the beekeeper. | – | Verifier: hornet frame, event, critical alert, WebSocket push, inbox entry and email with the picture inline, with measured latencies | Verified |
| FR-15 | The dashboard shall display the temperature and humidity history of each hive. | – | Verifier in a real browser: charts drawn, values update without a reload | Verified |
| FR-16 (new) | When a node stops reporting or its supply weakens, the system shall warn the beekeeper. | FR-12 | Verifier: power cut opens `node_offline`; a low battery (under 10.2 V) opens `node_power_low`; both close themselves on recovery | Verified |
| FR-17 (new) | When the Varroa index of a hive exceeds 3 % over enough classified bees, the system shall open a warning. | – | Verifier: Varroa outbreak scenario | Verified |
| FR-18 (new) | The system shall flag unusual behavior of a hive compared with its own recent days, without notifying anybody. | – | Verifier: the anomaly of hive 3 is flagged and never notified | Verified |
| FR-19 (new) | The system shall export readings and detections with their provenance, leaving simulated data out unless asked for. | – | Verifier: CSV and JSON Lines exports | Verified |

## Non-functional requirements

| ID | Requirement | Quality (ISO/IEC 25010) | Verification | Result |
|---|---|---|---|---|
| NFR-01 | Powered only by battery, the node shall operate unattended for at least `T_AUT` days. | Performance efficiency | Power budget; demo battery model with the same numbers | **Not met** on battery alone: about half a day to a day by the power budget, which was written for the Pi 3B; the Pi 4 draws more. Met with PoE over the Ethernet cable and the pack as UPS (power budget option B). Solar sizing is future work |
| NFR-05 | The enclosure shall meet at least IP65. | Reliability | – | Not verified: enclosure not built |
| NFR-08 | In communication losses of up to `T_OFFLINE`, the node shall not lose any stored measurement. | Reliability | Verifier (1 min outage, ingestor down, API restart); storage budget for 7 days | Verified for the outages tested; 7 days by calculation |
| NFR-09 | During operation, scheduled measurements not recorded because of node failures shall be at most 1 %. | Availability | SCRUM-91 48 h soak test | Open: soak test not run yet |
| NFR-10 | The node shall complete preprocessing and inference of an image in at most `T_INF` for 95 % of images. | Time behavior | Ricardo Villarreal's benchmark on the Raspberry Pi 4 ([ADR-0008](../adr/0008-raspberry-pi-4-edge-node.md)) | **Met, measured**: at 640 px p50 841 ms and p95 871 ms per frame including decoding, without throttling. At 320 px p95 is 255 ms, but about 27 % of the Varroa detections are lost, so the node stays at 640 px. The run lasted 6 minutes and reached 78.9 C; a long run in the sun is not tested (SCRUM-91) |
| NFR-11 | Temperature and humidity shall be measured within ±`E_T` °C and ±`E_H` % RH. | Functional correctness | DHT11 datasheet | Accepted limit of the prototype sensor |
| NFR-12 | All data between the node and the backend shall be transmitted encrypted. | Security | Verifier: the broker refuses a client without a certificate; a node cannot publish or subscribe on another node's topics | Verified (MQTT over TLS 1.2+ with mutual authentication and per-node ACL) |
| NFR-13 (new) | The node software shall run within the prototype's Raspberry Pi 4: 1.8 GB of usable RAM, four Cortex-A72 cores, a RAM disk for frames. | Resource utilization | Pi 4 benchmark; demo: each node is a container capped at 1800 MB and a 64 MB RAM disk, and the verifier checks the caps and that each node stays inside them | Met: in the benchmark the whole system peaked at 667 MB (detector 448 MB) |
| NFR-14 (new) | When the detector cannot keep up with the camera, the node shall drop frames rather than queue them without bound, and still confirm threats. | Capacity | Verifier: the hornet burst drops frames and the critical alert still opens | Verified |
| NFR-15 (new) | Access to the API shall require authentication, and a beekeeper shall see only their own apiaries. | Security | Verifier: missing, garbage and tampered tokens; refresh rotation and reuse detection; scoping; rate limiting | Verified |

## What is still open

1. `T_AUT`, and with it NFR-01: the customer has to choose between a daily battery swap, PoE over the existing cable or solar.
2. Measurements on the Raspberry Pi 4 still open: power draw (INA219, power budget "How to measure", written for the Pi 3B) and the 48 h soak test (SCRUM-91). Inference time is measured (NFR-10).
3. Camera mounting at the entrance (SCRUM-33), and the enclosure (NFR-05, NFR-07).
4. A small-hive-beetle class: the project's model detects bees, Varroa and wasps or hornets only.
