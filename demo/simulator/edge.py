"""The Raspberry Pi 4 a node container stands for: its limits, its power, its heat and its link.

The prototype node is a Raspberry Pi 4 Model B with 2 GB (1.8 GB usable) and a USB webcam. The team moved to it
from the Pi 3B; the detector first ran on it in sprint 6. Ricardo Villarreal benchmarked the project's detector on it (HiveMind_RPi4_Test_Report,
github.com/Smart-Hive-DSD-20262/HiveMind_RPi4_Benchmark, data/summary.json): YOLO11n v2, PyTorch, 3 threads,
429 frames per size. At 640 px: p50 840.6 ms, p95 871.3 ms, 1.19 frames/s. At 320 px: p50 249.1 ms, p95 255.1 ms.
Detector process at most 448 MB, whole system 667 MB, SoC at most 78.9 C in a 6 minute run, never throttled.

Docker enforces what a container can enforce, set in docker-compose.yml (the `x-pi4` block):

* memory  1800 MB, the Pi 4's usable RAM, and 100 MB of swap. Going over it gets the node killed, as on the Pi.
* CPU     one host core: a calibration knob. The detector's time per frame comes from the benchmark, not from
          the host's speed (see inference below).
* frames  a 64 MB tmpfs at /run/smarthive, like the RAM disk visiond writes its frames to.
* link    the kernel shapes the node's network (tc netem): the Pi 4's gigabit Ethernet, or a weak field link.

What a container cannot become is an ARM chip, so the rest is a model, each number a knob (environment variable):

* inference  the detector runs for real, then the node waits until the time the Pi 4 needed in the benchmark
             (EDGE_INFER_MS = 841 at 640 px, with the measured spread). Over 80 C the firmware caps the clock and
             the time doubles; the benchmark never got there.
* power      docs/02-hardware/power-budget.md (written for the Pi 3B, not yet re-measured on the Pi 4 with the
             INA219): 1.4 W idle, camera 0.6 W, motion 0.15 W, detector +2.3 W at full duty, MP1584 buck 86 %,
             3S2P pack with 47 Wh usable (the low case), fed over PoE with the pack as UPS.
* heat       the SoC sits about 11.5 K above the enclosure per watt, so a busy detector peaks near the 78.9 C of
             the benchmark; only a hot enclosure pushes it past 80 C. The heat scenario puts the enclosure at about
             55 C. That number is an assumption, not a measurement: docs/02-hardware/hardware-review-notes.md
             (section 7) only says that throttling is reachable in a closed enclosure in the tropical sun.
* time       the battery runs EDGE_TIME_SCALE times faster than the wall clock (20: one demo minute is twenty
             minutes of battery), or a demo would need a day to empty it. Said out loud in demo/README.md.

`python edge.py` checks the arithmetic.
"""

import os
import random
import subprocess
from pathlib import Path

INFER_MS = float(os.environ.get("EDGE_INFER_MS", "841"))  # Pi 4, YOLO11n v2 640 px, p50 measured (320 px: 249)
INFER_SIGMA = float(os.environ.get("EDGE_INFER_SIGMA", "0.022"))  # lognormal spread: p95/p50 = 871/841
THROTTLE_C = 80.0  # the Pi 4 firmware starts capping the ARM clock here
TIME_SCALE = float(os.environ.get("EDGE_TIME_SCALE", "20"))
PACK_WH = float(os.environ.get("EDGE_PACK_WH", "47"))  # usable energy of the 3S2P pack, low case
SHUTDOWN_SOC = 0.03  # the node powers itself down here so a dying pack cannot corrupt the SD card
CHARGE_W = 10.0  # what the charger puts into the pack while PoE is up
RAM_MB = 1800  # Pi 4 Model B 2 GB: 1.8 GB usable
SD_MB = 28 * 1024  # 32 GB card, about 4 GB taken by the OS
K_PER_W = 11.5  # SoC temperature rise over the enclosure per watt on the 5 V side
TAU_S = 60.0  # how fast the SoC temperature follows the load

# 3S Li-ion pack: open-circuit voltage by state of charge (three cells of the usual 18650 curve)
_OCV = [(0.0, 9.0), (0.05, 9.9), (0.10, 10.35), (0.20, 10.65), (0.40, 11.04), (0.60, 11.4), (0.80, 11.85), (1.0, 12.6)]
_R_PACK = 0.15  # ohm: sag under load

LINKS = {
    # the Pi 4's gigabit Ethernet
    "ethernet": ["rate", "1000mbit", "delay", "1ms"],
    # a weak field link (long cable run, LTE-M or a busy mesh): slow, late and lossy
    "field": ["rate", "512kbit", "delay", "150ms", "50ms", "distribution", "normal", "loss", "2%"],
    # the cable pulled out: nothing gets through until it is back
    "down": ["loss", "100%"],
}


def ocv(soc: float) -> float:
    soc = min(1.0, max(0.0, soc))
    for (s0, v0), (s1, v1) in zip(_OCV, _OCV[1:]):
        if soc <= s1:
            return v0 + (v1 - v0) * (soc - s0) / (s1 - s0)
    return _OCV[-1][1]


def load_5v_w(duty: float, camera_on: bool = True) -> float:
    """Watts on the 5 V side: Pi idle, camera, motion detection, the detector at `duty` (0..1)."""
    return 1.4 + (0.6 + 0.15 if camera_on else 0.0) + 2.3 * min(1.0, max(0.0, duty))


def battery_side_w(w5: float) -> float:
    return w5 / 0.86 + 0.12  # buck efficiency, then the SS34 diode


class Battery:
    def __init__(self, soc: float = 1.0) -> None:
        self.soc = soc
        self.source = "poe"  # "poe": the cable feeds the node and charges the pack; "battery": the pack alone
        self.load_w = 0.0

    def step(self, dt_s: float, w5: float) -> None:
        self.load_w = battery_side_w(w5)
        hours = dt_s * TIME_SCALE / 3600
        if self.source == "poe":
            self.soc = min(1.0, self.soc + CHARGE_W * hours / PACK_WH)
        else:
            self.soc = max(0.0, self.soc - self.load_w * hours / PACK_WH)

    def volts(self) -> float:
        v = ocv(self.soc)
        return round(v - _R_PACK * self.load_w / v if self.source == "battery" else v, 2)

    def milliamps(self) -> float:
        """Positive while discharging, negative while charging, as an INA219 on the pack would read."""
        v = ocv(self.soc)
        return round(1000 * (self.load_w / v if self.source == "battery" else -CHARGE_W / v if self.soc < 1 else 0))

    def hours_left(self) -> float | None:
        if self.source != "battery" or self.load_w <= 0:
            return None
        return round(max(0.0, self.soc - SHUTDOWN_SOC) * PACK_WH / self.load_w, 1)


class Thermal:
    def __init__(self, enclosure_c: float = 28.0) -> None:
        self.soc_c = enclosure_c + K_PER_W * load_5v_w(0.0)
        self.ever_throttled = False

    def step(self, dt_s: float, enclosure_c: float, w5: float) -> None:
        target = enclosure_c + K_PER_W * w5
        self.soc_c += (target - self.soc_c) * min(1.0, dt_s / TAU_S)
        self.soc_c = min(self.soc_c, 85.0)  # past 80 C the firmware keeps cutting the clock; 85 C is its hard limit
        self.ever_throttled |= self.throttled

    @property
    def throttled(self) -> bool:
        return self.soc_c >= THROTTLE_C


def inference_s(rng: random.Random, throttled: bool) -> float:
    """How long the Pi 4 needs for one frame: the measured time and spread, doubled when throttled."""
    return INFER_MS / 1000 * rng.lognormvariate(0, INFER_SIGMA) * (2.0 if throttled else 1.0)


def shape_link(profile: str, dev: str = "eth0") -> bool:
    """Apply a link profile with tc netem. False when the kernel or the container does not allow it."""
    try:
        r = subprocess.run(["tc", "qdisc", "replace", "dev", dev, "root", "netem", *LINKS[profile]],
                           capture_output=True, text=True, timeout=5)
        return r.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def _read(path: str) -> str | None:
    try:
        return Path(path).read_text().strip()
    except OSError:
        return None


def container_mem_mb() -> float | None:
    """What the container really uses (cgroup v2), page cache and tmpfs included, as the OOM killer counts it."""
    v = _read("/sys/fs/cgroup/memory.current")
    return round(int(v) / 2**20, 1) if v else None


def container_cpu_s() -> float | None:
    v = _read("/sys/fs/cgroup/cpu.stat")
    if not v:
        return None
    usage = dict(line.split() for line in v.splitlines()).get("usage_usec")
    return int(usage) / 1e6 if usage else None


def dir_mb(path: Path) -> float:
    total = 0
    for p in path.rglob("*"):
        try:
            if p.is_file():
                total += p.stat().st_size
        except OSError:
            pass
    return round(total / 2**20, 1)


if __name__ == "__main__":
    assert ocv(1.0) == 12.6 and ocv(0.0) == 9.0 and 10.2 < ocv(0.10) < 10.5 and ocv(0.05) < 10.2
    # power-budget.md: light day load about 2.5 W, heavy about 4.4 W from the battery
    assert 2.3 < battery_side_w(load_5v_w(0.05)) < 2.8 and 4.0 < battery_side_w(load_5v_w(0.7)) < 5.5
    b = Battery()
    b.source = "battery"
    hours = 0.0
    while b.soc > SHUTDOWN_SOC:  # one real second at a time
        b.step(1.0, load_5v_w(0.2))
        hours += TIME_SCALE / 3600
    assert 12 < hours < 19, hours  # a full pack: about half a day to a day, as the power budget says
    t = Thermal(28)
    for _ in range(600):
        t.step(1.0, 28, load_5v_w(0.2))
    assert 55 < t.soc_c < THROTTLE_C and not t.throttled, t.soc_c  # a normal day: warm, not throttled
    busy = Thermal(28)
    for _ in range(600):
        busy.step(1.0, 28, load_5v_w(1.0))
    assert 75 < busy.soc_c < THROTTLE_C, busy.soc_c  # detector flat out in a mild enclosure: near the benchmark's 78.9 C
    for _ in range(600):
        t.step(1.0, 44.5, load_5v_w(1.0))
    assert t.throttled and t.ever_throttled, t.soc_c  # a hot enclosure and a busy detector: the clock is capped
    rng = random.Random(1)
    p = sorted(inference_s(rng, False) for _ in range(2000))
    assert 0.82 < p[1000] < 0.86 and 0.85 < p[1900] < 0.89, (p[1000], p[1900])  # p50 841, p95 871 ms
    assert 1.5 < sum(inference_s(rng, True) for _ in range(200)) / 200 / (INFER_MS / 1000) < 2.5
    print("edge model ok:", f"{hours:.1f} h on a full pack at duty 0.2, SoC {t.soc_c:.0f} C when hot and busy")
