"""One simulated hive node: one container standing for one Raspberry Pi 4 on one hive.

The node runs the real Raspberry Pi node code (`pi_node`): the outbox, the MQTT uplink with mutual TLS, the
device-token request, the retention filter, threat events and the image upload. The hardware is replaced, and
the hardware's limits are kept (edge.py, and the `x-pi3b` block of docker-compose.yml):

* sensors  -> temperature, humidity and weight generated around values the presenter can shift,
* camera   -> frames from `corpus/` (photographs from the BeeAlarmed BeeDataset, see build_corpus.py), one every
              5 s, two a second while something moves at the entrance (a hornet, a Varroa outbreak),
* vision   -> the project's detector (YOLO11n v2, Pest_Threats_Detection) run on every frame it can keep up
              with, as slowly as the Pi 4 runs it (measured); frames it cannot keep up with are dropped, as camd does,
* power    -> PoE with the battery pack as UPS; cut the feed and the pack runs down, the node reports the
              voltage over its INA219 and shuts itself down before the SD card is at risk,
* health   -> the agentd health message every HEALTH_S: SoC temperature, throttling, memory, SD card,
              outbox, battery, inference times, the link.

The presenter changes what the node does from the control panel (panel.py), which writes /control/state.json.
Port 8091 answers GET /metrics for the panel.
"""

import json
import logging
import os
import queue
import random
import sqlite3
import threading
import time
import uuid
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import cv2
import edge
import numpy as np
from control import load
from detector import PestDetector

from pi_node import main as node
from pi_node import payload
from pi_node.dht11 import Measurement
from pi_node.hx711 import Weight
from pi_node.outbox import Outbox
from pi_node.retention import RetentionRule

log = logging.getLogger("sim")
NODE = os.environ.get("NODE_ID", "sim-0001")
DATA = Path(os.environ.get("DATA_DIR", "/data")) / NODE  # the SD card
FRAMES = Path(os.environ.get("FRAMES_DIR", "/run/smarthive/frames"))  # the RAM disk
PKI = Path(os.environ.get("PKI_DIR", "/pki"))
CORPUS = Path(os.environ.get("CORPUS_DIR", "/corpus"))
MODEL = Path(os.environ.get("MODEL", "/app/model/yolo11n_v2.onnx"))
API = os.environ.get("API_URL", "http://caddy")
BROKER = os.environ.get("MQTT_HOST", "mosquitto")
SAMPLE_S = float(os.environ.get("SAMPLE_S", "10"))
WEIGHT_S = float(os.environ.get("WEIGHT_S", "30"))
FRAME_S = float(os.environ.get("FRAME_S", "5"))  # a calm entrance: a still now and then
BURST_S = float(os.environ.get("BURST_S", "0.5"))  # motion at the entrance: two stills a second
QUEUE = int(os.environ.get("FRAME_QUEUE", "4"))  # frames waiting for the detector before camd drops new ones
HEALTH_S = float(os.environ.get("HEALTH_S", "15"))  # 60 s on a real node
SUMMARY_S = float(os.environ.get("SUMMARY_S", "60"))  # ten minutes on a real node; the demo cannot wait
MITE_CONF = 0.60  # the node counts a Varroa box only at or above this, the same threshold its filter uses
# node -> (baseline weight in kg, weight change in kg per hour while nothing else is set)
FLEET = {"sim-0001": (41.0, 0.12), "sim-0002": (38.5, 0.05), "sim-0003": (44.2, 0.08), "sim-0004": (36.8, 0.03),
         "sim-0005": (39.9, 0.10)}
# what the camera shows while a scenario runs: scene folder, and the share of frames that show it
MODES = {"hornet": ("hornet", 0.75), "varroa": ("varroa", 0.80)}


class State:
    """This node's entry of the control file, read at most once a second."""

    def __init__(self) -> None:
        self.s, self.read_at, self.lock = load()[NODE], 0.0, threading.Lock()

    def get(self) -> dict:
        with self.lock:
            if time.monotonic() - self.read_at > 1:
                self.s, self.read_at = load()[NODE], time.monotonic()
            return self.s


class Dht11Sim:
    def __init__(self, st: State) -> None:
        self.st, self.rng = st, random.Random()

    def read(self) -> Measurement:
        s = self.st.get()
        return Measurement(round(self.rng.gauss(35 + s["temp"], 0.35), 1), round(self.rng.gauss(58 + s["rh"], 1.5), 1))


class ScaleSim:
    def __init__(self, st: State) -> None:
        self.st, self.rng = st, random.Random()
        self.kg, self.last = FLEET[NODE][0], time.monotonic()

    def read(self) -> Weight:
        s = self.st.get()
        rate = s["weight_rate"] if s["weight_rate"] is not None else FLEET[NODE][1]
        now = time.monotonic()
        self.kg += rate * (now - self.last) / 3600
        self.last = now
        return Weight(self.rng.gauss(self.kg, 0.02), "ok")


class Stats:
    """Counters the health message and the panel report. Everything here is measured, except `pi_ms`."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.captured = self.analyzed = self.dropped = 0
        self.pi_ms: list[float] = []  # the Pi 4's time per frame (measured p50 and spread), last 200
        self.host_ms: list[float] = []  # what the detector really took here, last 200
        self.busy_s = 0.0  # detector time since the power loop last looked

    def infer(self, pi_s: float, host_s: float) -> None:
        with self.lock:
            self.analyzed += 1
            self.busy_s += pi_s
            self.pi_ms = (self.pi_ms + [pi_s * 1000])[-200:]
            self.host_ms = (self.host_ms + [host_s * 1000])[-200:]

    def take_busy(self) -> float:
        with self.lock:
            b, self.busy_s = self.busy_s, 0.0
            return b


def pct(xs: list[float], q: float) -> float | None:
    return round(sorted(xs)[min(len(xs) - 1, int(q * len(xs)))]) if xs else None


class Node:
    def __init__(self) -> None:
        DATA.mkdir(parents=True, exist_ok=True)
        FRAMES.mkdir(parents=True, exist_ok=True)
        for old in FRAMES.glob("*"):  # a RAM disk: empty at every boot
            old.unlink(missing_ok=True)
        self.st = State()
        self.outbox_path = DATA / "outbox.db"
        self.cfg = node.Config(
            NODE, SAMPLE_S, BROKER, 8883, True, str(PKI / "ca.crt"), str(PKI / f"{NODE}.crt"), str(PKI / f"{NODE}.key"),
            node.ScaleConfig(0, 0, 0, 1.0, WEIGHT_S, ""), self.outbox_path,
            images=node.ImagesConfig(
                api_url=API, device_token_file=DATA / "token.txt", frames_dir=FRAMES, image_dir=DATA / "images",
                rule=RetentionRule(sample_rate=0.12, periodic_every_s=20 * 60), raise_events=True,
            ),
        )
        self.dht, self.scale = Dht11Sim(self.st), ScaleSim(self.st)
        self.det = PestDetector(MODEL, threads=int(os.environ.get("DET_THREADS", "1")))
        self.rng = random.Random()
        self.pool = {d.name: sorted(d.glob("*.jpg")) for d in CORPUS.iterdir() if d.is_dir()}
        self.frames: queue.Queue = queue.Queue(maxsize=QUEUE)
        self.stats = Stats()
        self.battery, self.thermal = edge.Battery(), edge.Thermal()
        self.soc_applied = None  # the last one-shot battery level the presenter set
        self.battery_off = False  # the node shut itself down on a flat pack; PoE brings it back
        self.link, self.shaped = None, False
        self.duty = 0.0
        self.boot_id, self.booted = str(uuid.uuid4()), time.monotonic()
        self.acc = {"frames": 0, "counts": {}, "classified": 0, "positive": 0}
        self.acc_lock = threading.Lock()
        self.window_start = datetime.now(UTC)
        self.stop = threading.Event()
        self.thread: threading.Thread | None = None

    # ------------------------------------------------------------------ power

    def wants_power(self) -> bool:
        return self.st.get()["power"] and not self.battery_off

    def powered(self) -> bool:
        return self.thread is not None and self.thread.is_alive()

    def power_on(self) -> None:
        self.stop = threading.Event()
        self.boot_id, self.booted = str(uuid.uuid4()), time.monotonic()

        def run() -> None:
            outbox = Outbox(self.outbox_path)  # sqlite connections stay in the thread that made them
            try:
                node.run(self.cfg, self.dht, self.scale, outbox, self.stop)
            finally:
                outbox.close()

        self.thread = threading.Thread(target=run, name=NODE, daemon=True)
        self.thread.start()
        log.info("%s powered on", NODE)

    def power_off(self, why: str) -> None:
        self.stop.set()  # a clean stop publishes "offline" before the thread ends
        if self.thread:
            self.thread.join(timeout=15)
        log.info("%s powered off: %s", NODE, why)

    # ------------------------------------------------------------------ camera and vision

    def capture_loop(self) -> None:
        """camd: a still every FRAME_S, every BURST_S while something moves; dropped when visiond is behind."""
        while True:
            s = self.st.get()
            busy = s["mode"] in MODES
            time.sleep(BURST_S if busy else FRAME_S)
            if not self.powered():
                continue
            kind = "calm"
            if busy and self.rng.random() < MODES[s["mode"]][1]:
                kind = MODES[s["mode"]][0]
            with self.stats.lock:
                self.stats.captured += 1
            try:
                self.frames.put_nowait((kind, self.rng.choice(self.pool[kind])))
            except queue.Full:
                with self.stats.lock:
                    self.stats.dropped += 1

    def vision_loop(self) -> None:
        """visiond: one frame at a time, at the Pi 4's pace, left in the RAM disk for the retention filter."""
        while True:
            _kind, path = self.frames.get()
            try:
                self.analyze(path)
            except OSError:  # the RAM disk is full: the frame is lost, the node goes on
                with self.stats.lock:
                    self.stats.dropped += 1
                log.warning("frame not written: RAM disk full")
            except Exception:  # a bad frame must not stop the node
                log.exception("frame failed")

    def analyze(self, path: Path) -> None:
        data = path.read_bytes()
        frame = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
        t0 = time.monotonic()
        found = self.det(frame)
        host_s = time.monotonic() - t0
        pi_s = edge.inference_s(self.rng, self.thermal.throttled)
        time.sleep(max(0.0, pi_s - host_s))  # the Pi would still be working on it
        self.stats.infer(max(pi_s, host_s), host_s)
        # the detector's `wasp` class (wasps and hornets) is the contract's `hornet` threat
        objects = [{"cls": "hornet" if o["cls"] == "wasp" else o["cls"], "conf": o["conf"], "box": o["box"]} for o in found]
        bees = sum(o["cls"] == "bee" for o in objects)
        mites = sum(o["cls"] == "varroa" and o["conf"] >= MITE_CONF for o in objects)
        with self.acc_lock:
            self.acc["frames"] += 1
            for o in objects:
                self.acc["counts"][o["cls"]] = self.acc["counts"].get(o["cls"], 0) + 1
            self.acc["classified"] += max(bees, mites)  # a mite is never counted without a bee
            self.acc["positive"] += mites
        if not self.powered():
            return
        frame_id = payload.uuid7()
        (FRAMES / f"{frame_id}.jpg").write_bytes(data)
        info = {"captured_at": payload.iso(datetime.now(UTC)), "clock_synced": True, "width": frame.shape[1],
                "height": frame.shape[0], "objects": objects}
        tmp = FRAMES / f"{frame_id}.json.tmp"
        tmp.write_text(json.dumps(info))
        os.replace(tmp, FRAMES / f"{frame_id}.json")

    def take_summary(self) -> bytes:
        """The vision summary of the window since the last call (docs/05-backend/04-messaging-contract.md)."""
        with self.acc_lock:
            acc, self.acc = self.acc, {"frames": 0, "counts": {}, "classified": 0, "positive": 0}
        start, self.window_start = self.window_start, datetime.now(UTC)
        return self.doc("summary", {
            "window": {"start": payload.iso(start), "end": payload.iso(self.window_start), "clock_synced": True},
            "frames_analyzed": acc["frames"], "counts": acc["counts"],
            "varroa": {"bees_classified": acc["classified"], "positive": acc["positive"]},
        })

    # ------------------------------------------------------------------ what the node reports about itself

    def doc(self, kind: str, body: dict) -> bytes:
        head = {"schema": f"smarthive.{kind}/1.0", "msg_id": payload.uuid7(), "node_id": NODE, "boot_id": self.boot_id,
                "sent_at": payload.iso(datetime.now(UTC))}
        return json.dumps(head | body, separators=(",", ":")).encode()

    def battery_reading(self) -> bytes:
        common = {"ts": payload.iso(datetime.now(UTC)), "mono_ms": time.monotonic_ns() // 1_000_000,
                  "clock_synced": True, "sensor": "ina219-0", "quality": "ok"}
        return self.doc("telemetry", {"readings": [
            {**common, "quantity": "battery_v", "value": self.battery.volts(), "unit": "V"},
            {**common, "quantity": "battery_i", "value": self.battery.milliamps(), "unit": "mA"},
        ]})

    def pending(self) -> tuple[int, int]:
        try:
            db = sqlite3.connect(f"file:{self.outbox_path}?mode=ro", uri=True, timeout=1)
            try:
                rows = db.execute("SELECT count(*) FROM outbox WHERE sent_at IS NULL").fetchone()[0]
                imgs = db.execute("SELECT count(*) FROM images WHERE uploaded_at IS NULL AND rejected IS NULL").fetchone()[0]
                return rows, imgs
            finally:
                db.close()
        except sqlite3.Error:
            return 0, 0

    def metrics(self) -> dict:
        with self.stats.lock:
            pi_ms, host_ms = list(self.stats.pi_ms), list(self.stats.host_ms)
            captured, analyzed, dropped = self.stats.captured, self.stats.analyzed, self.stats.dropped
        rows, imgs = self.pending()
        sd_used = edge.dir_mb(DATA)
        s = self.st.get()
        return {
            "node_id": NODE, "powered": self.powered(), "uptime_s": round(time.monotonic() - self.booted),
            "power": {"source": self.battery.source, "soc_pct": round(self.battery.soc * 100, 1),
                      "battery_v": self.battery.volts(), "battery_ma": self.battery.milliamps(),
                      "load_w": round(self.battery.load_w, 2), "hours_left": self.battery.hours_left(),
                      "shut_down_on_battery": self.battery_off, "time_scale": edge.TIME_SCALE},
            "soc_temp_c": round(self.thermal.soc_c, 1),
            "throttled": {"under_voltage": False, "freq_capped": self.thermal.throttled,
                          "throttled": self.thermal.throttled, "soft_temp_limit": self.thermal.throttled,
                          "throttled_since_boot": self.thermal.ever_throttled},
            "cpu_load": round(min(4.0, 0.15 + 4 * self.duty), 2),  # Pi load average: the detector uses all four cores
            "detector_duty_pct": round(self.duty * 100),
            "mem_used_mb": edge.container_mem_mb(), "mem_limit_mb": edge.RAM_MB,
            "frames_ram_disk_mb": edge.dir_mb(FRAMES),
            "disk_used_mb": sd_used, "disk_free_mb": round(edge.SD_MB - sd_used),
            "outbox_pending": rows, "images_pending": imgs, "dropped_total": dropped,
            "vision": {"frames_captured": captured, "frames_analyzed": analyzed, "frames_dropped": dropped,
                       "infer_ms_p50": pct(pi_ms, 0.5), "infer_ms_p95": pct(pi_ms, 0.95),
                       "infer_budget_ms": 1000, "pi_model_ms": edge.INFER_MS,
                       "host_ms_p50": pct(host_ms, 0.5), "queue": self.frames.qsize()},
            "link": {"profile": s["link"], "shaped": self.shaped},
            "versions": {"node": "pi_node", "model": "yolo11n_v2.onnx"},
            "device": "Raspberry Pi 4 2 GB (simulated: 1 CPU, 1800 MB, 64 MB RAM disk)",
        }

    def power_loop(self) -> None:
        """Once a second: power source, battery, heat, link; telemetry of the pack, health, vision summary."""
        last = time.monotonic()
        next_battery = next_health = next_summary = last + 5
        outbox = Outbox(self.outbox_path)
        while True:
            time.sleep(1)
            now = time.monotonic()
            dt, last = now - last, now
            s = self.st.get()
            # power
            if s["soc_set"] and s["soc_set"]["at"] != self.soc_applied:
                self.soc_applied, self.battery.soc = s["soc_set"]["at"], s["soc_set"]["soc"]
            self.battery.source = s["source"]
            if self.battery.source == "poe":
                self.battery_off = False
            elif self.powered() and self.battery.soc <= edge.SHUTDOWN_SOC:
                self.battery_off = True
            if self.wants_power() and not self.powered():
                self.power_on()
            elif not self.wants_power() and self.powered():
                self.power_off("battery flat" if self.battery_off else "power cut")
            on = self.powered()
            busy = self.stats.take_busy()
            self.duty += (min(1.0, busy / dt) - self.duty) * min(1.0, dt / 10)
            w5 = edge.load_5v_w(self.duty) if on else 0.0
            self.battery.step(dt, w5)
            self.thermal.step(dt, 28 + 5 * s["temp"], w5)  # the enclosure heats up with the hive; in the heat scenario it reaches 55 C, an assumption (see edge.py)
            if s["link"] != self.link:
                self.link, self.shaped = s["link"], edge.shape_link(s["link"])
                log.info("link %s%s", self.link, "" if self.shaped else " (not shaped: no NET_ADMIN or no netem)")
            if not on:
                continue
            try:
                if now >= next_battery:
                    next_battery = now + SAMPLE_S
                    outbox.add(payload.topic(NODE, "telemetry"), self.battery_reading(), datetime.now(UTC), True)
                if now >= next_summary:
                    next_summary = now + SUMMARY_S
                    outbox.add(payload.topic(NODE, "summary"), self.take_summary(), datetime.now(UTC), True)
                if now >= next_health:
                    next_health = now + HEALTH_S
                    m = self.metrics()
                    body = {k: m[k] for k in ("uptime_s", "soc_temp_c", "throttled", "cpu_load", "mem_used_mb",
                                              "disk_free_mb", "outbox_pending", "images_pending", "dropped_total",
                                              "vision", "link", "versions")}
                    body |= {"clock_synced": True, "battery_v": m["power"]["battery_v"],
                             "battery_ma": m["power"]["battery_ma"], "power_source": m["power"]["source"]}
                    outbox.add(payload.topic(NODE, "health"), self.doc("health", body), datetime.now(UTC), True)
            except sqlite3.Error:
                log.exception("outbox write failed")


class Metrics(BaseHTTPRequestHandler):
    node: Node

    def log_message(self, *_args) -> None:
        pass

    def do_GET(self) -> None:
        body = json.dumps(self.node.metrics()).encode()
        self.send_response(200)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    node.clock_synced = lambda: True  # the container shares the host clock; there is no timedatectl in it
    n = Node()
    Metrics.node = n
    threading.Thread(target=ThreadingHTTPServer(("0.0.0.0", 8091), Metrics).serve_forever, daemon=True).start()
    for target in (n.capture_loop, n.vision_loop):
        threading.Thread(target=target, daemon=True).start()
    log.info("%s up: Pi 4 profile, inference %.0f ms, battery time x%.0f", NODE, edge.INFER_MS, edge.TIME_SCALE)
    n.power_loop()


if __name__ == "__main__":
    main()
