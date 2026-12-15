# SmartHive live demo

The whole product on one computer that has only Docker: five simulated hive nodes, each in its own container held to the limits of the Raspberry Pi 4 it stands for, the MQTT broker with mutual TLS, the ingestor, the alert worker, the API, the dashboard and a mailbox for the alert emails. One command starts it, one page lets the presenter trigger what goes wrong in a hive, and one command (`docker compose run --rm verify`) proves that every hop of the pipeline works. Nothing has to be installed or configured.

![Dashboard while five scenarios are running](guide/img/06-dashboard-alerts.png)

## What is real and what is simulated

| Part | In the demo |
|---|---|
| Node software (outbox, MQTT uplink, device token, retention filter, threat events, image upload) | **Real**: the same `pi_node` code the Raspberry Pi runs |
| Pest detection | **Real**: the project's YOLO11n v2 detector (`bee`, `varroa`, `wasp`), trained by Diego Alejandro Vásquez in [Pest_Threats_Detection](https://github.com/Smart-Hive-DSD-20262/Pest_Threats_Detection), runs on every frame. See [simulator/model/README.md](simulator/model/README.md) |
| Broker, ingestor, database, alert rules, API, WebSocket, email, dashboard | **Real**: the same images as `infra/docker-compose.yml` |
| The node's hardware limits | **Enforced** by Docker: one container per node with 1 CPU, 1800 MB of RAM (the Pi 4's usable memory), 100 MB of swap, a 64 MB RAM disk for frames, and a network link shaped by the kernel (`tc netem`). See [The node is a Raspberry Pi 4](#the-node-is-a-raspberry-pi-4) |
| Detector speed, power, heat | **Measured, then modelled**: the Pi 4's inference time comes from Ricardo Villarreal's benchmark on the real node; the power budget and battery pack, the SoC temperature and its throttling. Every number is a knob in `simulator/edge.py` |
| Sensors (DHT11, HX711, INA219) | Simulated: values around a brood nest, shifted by the scenarios; the pack voltage and current from the battery model |
| Camera | Simulated: frames come from `simulator/corpus/`, real photographs from the BeeAlarmed BeeDataset (the dataset the model was trained on). The detections on them are the model's, not written by hand |
| History | Seven days of readings, weather and beekeeper log written at the first start (`smarthive demo-bootstrap`) |
| Alert time windows | Shortened for the demo (temperature out of range for 2.4 minutes instead of 2 hours; Varroa needs 100 classified bees instead of 300) |

Say this out loud in the presentation. The reviewers will ask, and the honest answer is a strength: only the hardware is replaced.

Two things to say about the model as well. First, the demo frames are photographs of the same dataset the model was trained on, so the demo proves that the *pipeline* works with the project's model, not how accurate the model is in a real hive (the model's repository lists a small validation set and possible train/validation leakage among its limitations). Second, the model has three classes: it detects bees, Varroa mites and wasps, and wasps and hornets are one class. The node reports its `wasp` as the `hornet` threat, and the model does not detect small hive beetles, so there is no beetle scenario.

## The node is a Raspberry Pi 4

A demo where five nodes share a laptop's sixteen cores and gigabytes of memory proves the software, not the device. So each node runs in its own container, held to what the prototype node on the hive has: a Raspberry Pi 4 Model B with 2 GB and a USB webcam. The team moved to it from the Pi 3B, and the detector first ran on it in sprint 6. Ricardo Villarreal benchmarked the detector on it ([HiveMind_RPi4_Benchmark](https://github.com/Smart-Hive-DSD-20262/HiveMind_RPi4_Benchmark), `data/summary.json`). Docker enforces what it can, the detector's time comes from that benchmark, and heat and power are a model whose numbers can be replaced by measurements.

| Limit | Raspberry Pi 4 | In the demo | How |
|---|---|---|---|
| CPU | 4 x Cortex-A72, 1.8 GHz | 1 host core, a calibration knob; the time per frame comes from the benchmark | `cpus: 1.0` (enforced) |
| Memory | 1.8 GB usable; in the benchmark the detector process used at most 448 MB and the whole system 667 MB | 1800 MB, 100 MB swap; going over kills the node, as on the Pi | `mem_limit`, `memswap_limit` (enforced) |
| Frames | RAM disk at `/run/smarthive` | 64 MB tmpfs; a frame that does not fit is lost | `tmpfs` (enforced) |
| Network | Gigabit Ethernet | 1 Gbit/s; **Weak link** button: 512 kbit/s, 150 ms, 2 % loss | `tc netem` in the node (enforced) |
| Detector time | YOLO11n v2 at 640 px, measured: p50 841 ms, p95 871 ms, 1.19 frames/s (320 px: p50 249 ms, p95 255 ms) | The ONNX model runs for real (about 80 ms here), then the node waits until the Pi 4's time has passed | Measured, `EDGE_INFER_MS` |
| Camera | A still every 5 s, two a second while something moves | The same; when the detector falls behind, new frames are dropped, as camd does | Enforced by the queue (4 frames) |
| Heat | 78.9 C at most in a 6 minute run, never throttled; the firmware caps the clock from 80 C | SoC temperature from enclosure temperature and load (11.5 K per watt); over 80 C inference takes twice as long. In the **Overheating** scenario the enclosure reaches about 55 C, an assumed value for a closed box in the tropical sun (not measured) | Model |
| Power | PoE with a 3S2P pack (47 Wh usable) as UPS | Pack charges on PoE, runs down without it; the node reports volts and mA like an INA219 and shuts itself down at 3 % | Model with the power budget written for the Pi 3B, not yet re-measured on the Pi 4; battery time runs 20 times faster than the clock |

The control panel shows each node's device: power source, battery, SoC temperature, memory against its limit, detector load, the model's real time on this computer next to the Pi 4's time, p50 and p95 against the 1 s budget, frames analyzed and dropped, outbox and link. The same numbers go to the server every 15 s in the node's `health` message, stored in `node_health`, as `agentd` will do on the Pi.

What the audience should take from it:

- **Hornet attack**: the camera goes to two stills a second and the Pi 4 analyzes about 1.2, so roughly 40 % of the frames are dropped. The threat is still confirmed (3 positive frames out of 10) and the alert still opens. The design works within the Pi's budget, not because the laptop is fast.
- **Overheating**: the hive heats up and so does the node's enclosure. The SoC passes 80 C, the Pi throttles, inference slows down, and the health message says so. The benchmark never got there at room temperature, which is why the report advises active cooling for continuous use in the sun.
- **Low battery**: the PoE feed is cut as if most of a night ago. The pack voltage drops under 10.2 V, the server opens a power warning, the node shuts down cleanly at 3 % and goes offline. After **Restore PoE** it boots, charges, and the warning closes itself.
- **Weak link**: the same node over a slow, lossy link. Telemetry and events still arrive, only later, while images wait in the outbox and go out behind them.

At 640 px the Pi 4 meets the 1 s budget of NFR-10 with p95 871 ms. At 320 px it takes 255 ms, but the benchmark loses about 27 % of the Varroa detections, so the node stays at 640 px.

## Requirements

- Docker Desktop 4.30 or later (Windows, macOS) or Docker Engine with the Compose plugin (Linux). Nothing else.
- 6 GB of memory given to Docker, 10 GB of free disk, an internet connection for the first build.
- Free ports: 8080 (dashboard), 8090 (control panel), 8025 (mailbox), 8883 (broker).

## Start from scratch

1. Get the code and open a terminal in the `demo` folder.

   ```bash
   git clone https://github.com/endlessconflict/SmartHive.git
   cd SmartHive/demo
   ```

2. Build and start everything. The first time takes 5 to 10 minutes (it downloads the base images and builds the frontend, the backend and the simulator); later starts take seconds.

   ```bash
   docker compose up -d --build
   ```

3. Wait until the stack is healthy, about a minute after the build. The `bootstrap`, `migrate` and `pki` containers end with `Exited (0)`: that is correct, they are one-time jobs.

   ```bash
   docker compose ps
   ```

   You should see `api` as `healthy` and `simulator`, `ingest`, `worker`, `mosquitto`, `db`, `caddy`, `frontend` and `mailpit` as `running`.

4. Open <http://localhost:8080> and sign in with `demo@smarthive.dev` and `SmartHive-Demo-2026`.

   ![Sign-in page](guide/img/01-login.png)

5. Open the control panel <http://localhost:8090> in a second window, and the mailbox <http://localhost:8025> in a third. Put the dashboard and the control panel side by side: the presenter clicks in one and the audience watches the other.

If something looks wrong, see [Troubleshooting](#troubleshooting).

## The tour (about 12 minutes)

### 1. A working apiary (2 min)

The dashboard shows five hives of one apiary, each with its node, temperature, humidity, weight and the time of the last message. Everything is live: a node sends a sample every 10 seconds.

![Calm dashboard](guide/img/02-dashboard-calm.png)

Open **Hive 3 - Orchard**. The humidity chart has a shaded band: the anomaly detector (US17) compared the hive with its own previous days and found the last four hours unlike them. It is a warning to review, never an alarm, and nobody is notified. The temperature and weight charts show a normal day: the brood nest holds 35 °C and the hive gains weight while the bees forage.

![Hive 3 with its anomaly](guide/img/03-hive-anomaly.png)

### 2. Hornet attack (3 min)

In the control panel, press **Hornet attack** on `sim-0002`.

![Control panel](guide/img/04-control-panel.png)

What happens, in order, and what to say:

1. The camera of node 2 starts to see a wasp or hornet. Every frame goes through the detector on the node.
2. The node's retention filter keeps the frames that matter (a threat above its threshold) and discards the rest. Only kept frames are stored and uploaded.
3. After three positive frames out of ten the node raises a `threat_detected` event over MQTT with mutual TLS.
4. The ingestor stores it, the alert worker opens a **critical** alert within 15 seconds, and the WebSocket pushes it to the dashboard without a refresh.
5. **Hive 2 - Riverside** turns red. Open it: the alert image shows the frame with the detector's box and confidence.

![Hive 2 with the hornet picture](guide/img/07-hive-hornet.png)

6. A critical alert is also emailed. Open the mailbox: the message carries the picture inline.

![Mailbox](guide/img/10-mailpit.png)

![The alert email](guide/img/11-email.png)

7. In the dashboard open **Alerts**, then the alert: its log shows who saw it and when. Acknowledge it and resolve it with a note, as a beekeeper would after closing the entrance.

The header has an inbox button with the number of unread notifications. Every alert that reaches the beekeeper lands there, and opening one marks it read and goes to the alert.

![Inbox](guide/img/14-inbox.png)

![Alert list](guide/img/08-alerts.png)

![One alert and its log](guide/img/09-alert-detail.png)

### 3. More things going wrong (3 min)

Press these in the control panel; each one lasts a few minutes by itself.

| Button | Node | What the audience sees |
|---|---|---|
| Varroa outbreak | `sim-0001` | Frames of bees with a mite, each mite boxed by the detector. After about two minutes the Varroa index (mites per bee seen) rises above 3 % and a warning opens. |
| Overheating | `sim-0005` | Temperature climbs to 40 °C. After 2.4 minutes (2 hours in production) the temperature rule opens a warning. |
| Cut power | `sim-0004` | The node stops. It announces `offline` and the hive card shows **Offline** with a node-offline warning. **Restore power** brings it back and the alert closes itself. |

![Control panel with scenarios running](guide/img/05-control-panel-running.png)

### 4. The node is a Raspberry Pi 4 (2 min)

In the control panel, look at the device lines under each node while the hornet runs on `sim-0002`: detector near 100 % busy, frames dropped, the model's real time here next to the Pi 4's 841 ms. Then press **Low battery** on `sim-0004` and keep talking: about a minute and a half later the dashboard shows a power warning for Hive 4, and a minute after that the node shuts itself down. Press **Restore PoE** and it comes back. See [The node is a Raspberry Pi 4](#the-node-is-a-raspberry-pi-4) for what to say.

### 5. The network breaks and nothing is lost (2 min)

This is the part the reviewers remember. In a terminal:

```bash
docker compose stop mosquitto        # the field network is gone
```

Wait 60 seconds. The nodes keep measuring and keep every message in their local outbox (SQLite, survives a power cut). The dashboard stops updating. Then:

```bash
docker compose start mosquitto
```

Within seconds the nodes reconnect and send what they kept, oldest first. Open any hive: the charts have no hole. Each message carries its own id, so a message sent twice is stored once.

### 6. Behind the curtain (2 min, optional)

Security: the broker accepts only clients with a certificate signed by the project's own authority, and a node can publish only on its own topics.

```bash
# no certificate: refused
docker compose exec mosquitto mosquitto_sub -h localhost -p 8883 --cafile /mosquitto/certs/ca.crt -t '#' -W 3
#   Error: The connection was lost

# the backend's certificate: allowed to read what the nodes send
docker compose exec mosquitto mosquitto_sub -h localhost -p 8883 --cafile /mosquitto/certs/ca.crt \
  --cert /mosquitto/certs/backend.crt --key /mosquitto/certs/backend.key \
  -t 'smarthive/v1/nodes/sim-0001/telemetry' -v -C 1
```

On Windows with Git Bash, put `MSYS_NO_PATHCONV=1` before `docker`.

API: <http://localhost:8080/api/v1/docs> has the OpenAPI description of every endpoint.

![API documentation](guide/img/13-api-docs.png)

Setup: <http://localhost:8080/gestion> is where an administrator creates apiaries and hives and attaches a node to a hive. Detaching and attaching keeps the history of both.

![Setup page](guide/img/12-setup.png)

Backups: `docker compose exec api smarthive backup` writes a database dump now and prunes old ones. The nightly job does the same.

What the nodes are doing:

```bash
docker compose logs -f sim-0002     # one node: kept frames, uploads, events
docker compose logs -f worker       # alert evaluation every 15 s
```

## Command line for the presenter

The control panel does the same as these commands.

```bash
docker compose exec simulator demo-ctl hornet sim-0002      # hornet | varroa | heat | swarm
docker compose exec simulator demo-ctl lowbatt sim-0004     # battery | lowbatt | poe | off | on
docker compose exec simulator demo-ctl weaklink sim-0001    # weaklink | ethernet
docker compose exec simulator demo-ctl reset all            # back to normal
```

`swarm` is a honey flow: the node's weight rises fast for three minutes.

## Prove that everything works

```bash
docker compose run --rm verify            # about 10 minutes
docker compose run --rm verify --quick    # about 6 minutes: skips the outage and restart tests
```

The verifier drives the running stack as a beekeeper, a node and an attacker would, and checks every hop of the pipeline with what it actually observes. It prints PASS or FAIL for each check, writes `demo/report/report.html` (checks by area, measured latencies, browser screenshots) and `report.json`, and exits with status 1 if anything failed, so a CI job can gate on it. Run it on a fresh stack (`docker compose down -v && docker compose up -d`).

| Area | What is checked |
|---|---|
| Platform | Every service running, one-shot jobs finished with exit 0, health and readiness, dashboard behind the proxy, OpenAPI |
| Security | No, garbage and tampered tokens; wrong password; refresh cookie flags, rotation and reuse detection; a beekeeper without hives sees nothing and cannot reach admin endpoints; upload without a device token; the broker refuses a client without a certificate; a node cannot publish or subscribe on another node's topics |
| Capture | Every node sends fresh, plausible, clock-synced values every ~10 s; a week of history is queryable |
| Pipeline | Four failures at once. For the hornet: the frame with the detector's box reaches the API, the event reaches the database through MQTT, a critical alert opens, it is pushed over the WebSocket, it lands unread in the inbox, the email arrives with the picture inline. For the others: the Varroa alert from the node summaries, the overheating alert, the power-cut alert and the offline status, the anomaly that never notifies, the weight rising with the honey flow. Latencies are measured |
| Dashboard | A real browser: wrong and right sign-in, five hive cards with the right status, values updating without a reload, charts drawn, the alert picture, the anomaly banner, the alert list and detail, the setup page, sign-out, and no JavaScript errors |
| Operations | Acknowledge and resolve with a note, the alert log, cooldown after resolving, inbox paging and read state, notification preferences, an inspection in the log, predictions and weather, tuning a threshold, CSV and JSON Lines exports with and without simulated data, image integrity by SHA-256, thumbnails, creating a hive and registering, attaching and detaching a node, cursor paging |
| Recovery | Power restored: the node comes back and its alert closes itself |
| Edge | Every node container is capped at 1 CPU, 1800 MB and a 64 MB RAM disk; the detector runs at the Pi's pace inside its memory on a shaped link; the hornet burst drops frames; the hot enclosure throttles the Pi and the server stores it; the weak link still delivers; a low battery opens a power warning, the node shuts down, comes back on PoE and the warning closes |
| Resilience | Broker down for a minute: the gap fills in afterwards with no duplicates; ingestor down: nothing lost; API restarted; a backup is taken and restored into a scratch database and the row counts match |
| Abuse | Repeated failed logins are rate limited; oversized uploads are cut off at the proxy |

The verifier mounts the Docker socket to stop and start services for the resilience tests. That is acceptable on a demo machine and is the reason it is not part of the default stack.

## Reset, stop, start again

```bash
docker compose down        # stop; the data stays for the next start
docker compose down -v     # forget everything, the next start rebuilds the week of history
docker compose up -d       # start again, no build needed
```

Resetting right before a presentation is the safest way to start: the alert list is empty, so every alert on screen is one the audience saw happen.

## Troubleshooting

| Symptom | What to do |
|---|---|
| `port is already allocated` | Another program uses 8080, 8090, 8025 or 8883. Stop it, or change the left side of the port in `docker-compose.yml`. |
| The build stops with `rpc error: EOF` | Docker Desktop was still starting. Run the command again. |
| Dashboard shows no hives | `bootstrap` has not finished. `docker compose logs bootstrap` should end with `demo apiary written`. |
| `verify` says it expected the five demo hives | It must run on a fresh stack: `docker compose down -v && docker compose up -d --build`, wait a minute, then run it. |
| Every hive says **Offline** | The nodes are still starting. Wait a minute, or `docker compose logs sim-0001`. |
| No email arrives | Only critical alerts are emailed (hornet, and a node offline for 24 h). In the demo this includes simulated nodes; see `SMARTHIVE_NOTIFY_SIMULATED` in `docker-compose.yml`. |
| A node restarts in a loop | `docker compose logs sim-0001`. Usually the broker or the API was not ready; `docker compose restart sim-0001`. |
| The panel says the link is "unshaped" | The kernel has no `netem` (some older Linux hosts). Everything else works; the Weak link button then does nothing. |
| Slow on a small machine | The five nodes can use up to five cores and about 800 MB together. With fewer than 6 cores the nodes still keep the Pi's pace, the laptop just has less to spare. |

## What is in this folder

```text
demo/
├── docker-compose.yml        the whole stack
├── pki/                      one-shot job that creates the certificates (the same script as infra/pki)
├── simulator/
│   ├── sim.py                one node per container: the real pi_node code, simulated sensors and camera, the real detector
│   ├── edge.py               the Raspberry Pi 4: measured inference time, power and battery, heat, link profiles (python edge.py checks it)
│   ├── panel.py              the presenter's control panel (port 8090) with each node's device metrics
│   ├── control.py            the settings the panel writes and the nodes read
│   ├── detector.py           runs the YOLO11n v2 model with onnxruntime (letterbox, confidence 0.25, IoU 0.45)
│   ├── model/                the model as ONNX, with its source, checksum and the export recipe
│   ├── demo-ctl              change what a node does (the control panel calls the same code path)
│   ├── build_corpus.py       how corpus/ was made, and why every frame in it is one the detector agrees with
│   └── corpus/               32 frames of BeeDataset photographs: calm, hornet (wasp), Varroa, with a manifest
├── verify/                   the end-to-end verifier (docker compose run --rm verify)
└── guide/                    screenshots of this guide and the script that retakes them (capture.sh)
```

The backend side of the demo is `backend/src/smarthive/demo_bootstrap.py` (the account, the apiary, the week of history), tested in `backend/tests/integration/test_demo_bootstrap.py`.

To retake the screenshots after a change, with the stack running: `guide/capture.sh`. The verifier also saves its own screenshots in `report/img/`. It runs a headless browser in a container, so it needs nothing but Docker too.

The demo uses fixed passwords and certificates readable by every container. It is for demonstrations only; the real stack is `infra/docker-compose.yml`.
