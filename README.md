<div align="center">

# SmartHive

**IoT and edge AI monitoring of honeybee colonies. Six students, three universities, built entirely on free and open-source software.**

![backend](https://github.com/endlessconflict/SmartHive/actions/workflows/backend.yml/badge.svg)
![edge](https://github.com/endlessconflict/SmartHive/actions/workflows/edge.yml/badge.svg)
![docs](https://github.com/endlessconflict/SmartHive/actions/workflows/docs.yml/badge.svg)
![node](https://img.shields.io/badge/node-Raspberry%20Pi%204-c51a4a)
![stack](https://img.shields.io/badge/stack-100%25%20FOSS-brightgreen)
![license](https://img.shields.io/badge/license-AGPL--3.0-blue)

[Live demo](demo/README.md) ·
[Requirements and results](docs/01-requirements/final-requirements.md) ·
[Architecture](docs/05-backend/01-architecture-overview.md) ·
[Decisions](docs/adr/README.md) ·
[Documentation](docs/README.md)

</div>

---

## What it does

Beekeepers usually learn about a problem by opening the hive. Every opening costs time and disturbs the colony. Often it also comes too late, because by the time Varroa mites are visible on the frames or a hornet has hunted at the entrance for days, the damage is done.

SmartHive watches the hive between inspections. A node on the hive measures temperature, humidity and weight and photographs the entrance. It runs the pest detector on the device itself and sends small messages to a server. The server stores the history, raises alerts and feeds a dashboard. When the detector sees a hornet attack, the beekeeper gets an alert in the app and by email, with the picture and the detector's boxes on it.

The project was built for ESRI and a beekeepers' association in the SUCCESS Globally Distributed Software Development course 2026 (Mälardalen University with Universidad Tecnológica de Panamá and Universidad de Antioquia).

![Dashboard while five scenarios are running](demo/guide/img/06-dashboard-alerts.png)

## What is in the product

| Part | What it does | Where |
|---|---|---|
| **Hive node** (Raspberry Pi 4, 2 GB) | DHT11, load cell and USB camera. Runs YOLO11n v2 (bee, Varroa, wasp or hornet) on every analyzed frame and keeps only the frames that matter. A local outbox keeps all data through network outages and sends it when the link returns | [`edge/raspberry`](edge/raspberry/README.md) |
| **Detector** | YOLO11n v2, trained by the team in [Pest_Threats_Detection](https://github.com/Smart-Hive-DSD-20262/Pest_Threats_Detection). A hornet alert needs 3 positive frames out of 10, so one bad frame never raises an alert | [`demo/simulator/model`](demo/simulator/model/README.md) |
| **Broker** | Mosquitto with mutual TLS, a certificate per node, and an ACL that keeps each node on its own topics | [`infra`](infra) |
| **Backend** | Python modular monolith on PostgreSQL + TimescaleDB: ingestion without duplicates, alert rules, REST and WebSocket API, email delivery with retries, exports, backups | [`backend`](backend/README.md) |
| **Dashboard** | React web app: hive status, live charts, alert inbox, the alert picture with the detector's boxes, alert handling | [`frontend`](frontend/README.md) |
| **Live demo and verifier** | The whole product on one computer, with five nodes held to the Pi 4's limits, a control panel that triggers what goes wrong in a hive, and a verifier that checks every hop | [`demo`](demo/README.md) |

## Measured on the real node

The figures come from Ricardo Villarreal's benchmark on the prototype node ([HiveMind_RPi4_Benchmark](https://github.com/Smart-Hive-DSD-20262/HiveMind_RPi4_Benchmark)):

| Measure | Result | Target |
|---|---|---|
| Inference per 640 px frame | p50 841 ms, p95 871 ms | p95 ≤ 1 s (NFR-10): met |
| Memory | whole system 667 MB at most, detector 448 MB | 1.8 GB usable (NFR-13): met |
| SoC temperature | 78.9 °C at most in a 6-minute run, never throttled | throttling starts at 80 °C |
| Images kept | 97.6 % of the image volume never leaves the node | only results travel (FR-05): met |

The full list of functional and non-functional requirements is in [final-requirements.md](docs/01-requirements/final-requirements.md), written in EARS. Each requirement has its verification and its result, including what is not met and why: days on battery alone (NFR-01), the IP65 enclosure (NFR-05), the 48 h soak test (NFR-09), and a small-hive-beetle class.

## Run it

Docker is the only requirement. Run:

```bash
cd demo
docker compose up -d --build                # first build takes a few minutes
docker compose run --rm verify              # 167 end-to-end checks, report in demo/report/
```

Then open the dashboard at http://localhost:8080, the control panel at http://localhost:8090 and the mailbox at http://localhost:8025. Logins, scenarios and a 7-minute walkthrough are in [demo/README.md](demo/README.md) and [demo/SCRIPT.md](demo/SCRIPT.md).

## How it is tested

Every pull request runs the tests for the part it touches, and the protected `main` branch takes changes only through pull requests.

- **Backend:** 66 unit and 121 integration tests against a real PostgreSQL and a real Mosquitto. Includes ruff and mypy.
- **Node:** 87 tests for the sensors, the outbox, the uplink and the retention filter.
- **End to end:** the demo verifier, with 167 checks across the node, the broker, ingestion, alerts, the API, the WebSocket, email, the browser (desktop and phone) and the node's resource limits. It also covers outages: broker down, ingestor down, API restart, cable pulled.

## Team

| Member | Role | University |
|---|---|---|
| Adrien Cubilla | AI vision, Product Owner | Universidad Tecnológica de Panamá |
| Diego Alejandro Vásquez Aguilar | AI data and detector training, Scrum Master | Universidad de Antioquia |
| Ricardo Villarreal | Embedded systems, the Pi 4 node and its benchmark | Universidad Tecnológica de Panamá |
| Karen Michelle Jiménez Castro | Communications: MQTT, certificates, offline storage | Universidad de Antioquia |
| James Tack | Backend, data and the live demo | Universidad Tecnológica de Panamá |
| María de los Ángeles Agudelo Agudelo | Frontend and DevOps | Universidad de Antioquia |

Supervisors: Danny Múnera (Universidad de Antioquia) and Javier Sánchez Galán (Universidad Tecnológica de Panamá). We worked in eight Scrum sprints; see [way of working](docs/00-project/way-of-working.md).

## Repository map

```text
SmartHive/
├── backend/     Ingestor, alert worker, REST and WebSocket API, email
├── edge/        Software for the Raspberry Pi node (pi_node) and hardware scripts
├── frontend/    Dashboard (React, TypeScript)
├── infra/       Docker Compose, Mosquitto configuration, certificates
├── demo/        The live demo, its control panel and the end-to-end verifier
├── simulation/  Synthetic hive telemetry used for development and tests
├── docs/        Requirements, hardware, data, backend design, ADRs
└── scripts/     Repository tooling
```

An earlier research line, a detector trained on synthetic scenes, lives in [SmartHive-Vision](https://github.com/endlessconflict/SmartHive-Vision). The product uses the team's YOLO11n v2 instead.

## Ground rules

- **Free and open source only.** Every tool in the stack has an OSI-approved license ([stack](docs/05-backend/02-tech-stack.md)).
- **English for everything written:** code, commits, issues and documentation.
- **Decisions recorded.** Anything expensive to reverse gets an [ADR](docs/adr/README.md).
- **Sources for every number.** Every figure says where it comes from: measured, estimated or simulated.

## License

Code: [GNU AGPL-3.0](LICENSE). The detector is trained with Ultralytics YOLO, which is AGPL-3.0, so the project uses the same license. Anyone may use, study and change SmartHive. Anyone who runs a modified version as a service must publish their changes.
