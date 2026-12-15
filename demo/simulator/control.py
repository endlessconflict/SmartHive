"""What the presenter has set for each node, in /control/state.json: the control panel writes it, the nodes read it.

Hive scenarios end by themselves after a few minutes. Power and link settings stay until changed or reset.
"""

import json
import os
import time
from pathlib import Path

CONTROL = Path(os.environ.get("CONTROL_DIR", "/control")) / "state.json"
NODES = ("sim-0001", "sim-0002", "sim-0003", "sim-0004", "sim-0005")
STARTS_DRY = "sim-0003"  # the hive of the anomaly in the history: its humidity stays low until it is reset
HIVE_SCENARIOS = {"hornet", "varroa"}
ACTIONS = HIVE_SCENARIOS | {"heat", "swarm", "off", "on", "battery", "lowbatt", "poe", "weaklink", "unplug", "ethernet", "reset"}


def default(node: str) -> dict:
    return {"mode": "normal", "until": None, "temp": 0.0, "rh": -14.0 if node == STARTS_DRY else 0.0, "power": True,
            "weight_rate": None, "source": "poe", "soc_set": None, "link": "ethernet"}


def load() -> dict:
    try:
        raw = json.loads(CONTROL.read_text())
    except (OSError, ValueError):
        raw = {}
    state = {n: default(n) for n in NODES}
    for n, s in raw.items():
        if n in state:
            state[n].update(s)
    for n, s in state.items():  # a hive scenario ends by itself; power and link settings stay
        if s["until"] and s["until"] < time.time():
            s.update({k: v for k, v in default(n).items() if k not in ("power", "source", "soc_set", "link")})
    return state


def apply(state: dict, node: str, action: str) -> None:
    s = state[node]
    if action in HIVE_SCENARIOS:
        s.update(mode=action, until=time.time() + 180)
    elif action == "heat":  # the hive overheats, and with it the node's enclosure
        s.update(temp=5.5, rh=-12.0, until=time.time() + 300)
    elif action == "swarm":
        s.update(weight_rate=8.0, until=time.time() + 180)
    elif action in ("off", "on"):
        s["power"] = action == "on"
    elif action == "battery":  # the PoE feed is cut: the pack carries the node
        s["source"] = "battery"
    elif action == "lowbatt":  # the same, as if the feed had been cut most of a night ago
        s.update(source="battery", soc_set={"soc": 0.10, "at": time.time()})
    elif action == "poe":
        s["source"] = "poe"
    elif action in ("weaklink", "unplug", "ethernet"):
        s["link"] = {"weaklink": "field", "unplug": "down"}.get(action, "ethernet")
    elif action == "reset":
        state[node] = default(node) | {"soc_set": {"soc": 1.0, "at": time.time()}}
    else:
        raise ValueError(action)


def update(node: str, action: str) -> None:
    """Read, change one node, write back atomically."""
    if node not in NODES:
        raise KeyError(node)
    state = load()
    apply(state, node, action)
    CONTROL.parent.mkdir(parents=True, exist_ok=True)
    tmp = CONTROL.with_suffix(".tmp")
    tmp.write_text(json.dumps(state))
    os.replace(tmp, CONTROL)
