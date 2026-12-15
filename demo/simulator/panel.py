"""The presenter's control panel (port 8090): what goes wrong in each hive, and what each node's Raspberry Pi 4 is going through.

POST /act {"node", "action"} changes a node (control.py), GET /state returns the settings, GET /devices returns
each node's live metrics (CPU, memory, SoC temperature, battery, inference times, outbox, link), read from the
node containers on port 8091.
"""

import json
import logging
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from control import NODES, load, update

PAGE = """<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">
<title>SmartHive demo control</title>
<style>
:root{color-scheme:light dark;--bg:#fffaf0;--fg:#2b2113;--card:#fff;--line:#e6d9bf;--acc:#c47f00;--bad:#b3261e;--ok:#2e7d32;--bar:#efe3c8}
@media(prefers-color-scheme:dark){:root{--bg:#17130c;--fg:#f3e9d2;--card:#221c11;--line:#3a3020;--acc:#f2b13a;--bad:#ff8a80;--ok:#81c784;--bar:#3a3020}}
body{font:15px/1.4 system-ui,sans-serif;margin:0;padding:16px;background:var(--bg);color:var(--fg)}
h1{font-size:20px;margin:0 0 4px}p{margin:0 0 14px;opacity:.75}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(290px,1fr));gap:12px}
.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:14px}
.card h2{font-size:16px;margin:0 0 2px;display:flex;justify-content:space-between}.st{font-size:13px;opacity:.8;margin-bottom:8px;min-height:18px}
.dev{font:12px/1.5 ui-monospace,monospace;border-top:1px solid var(--line);padding-top:8px;margin-top:8px}
.row{display:flex;justify-content:space-between;gap:8px}.bar{height:6px;background:var(--bar);border-radius:3px;margin:1px 0 4px}
.bar i{display:block;height:6px;border-radius:3px;background:var(--acc)}.warn{color:var(--bad);font-weight:600}.good{color:var(--ok)}
button{font:inherit;font-size:13px;margin:3px 3px 3px 0;padding:6px 8px;border-radius:8px;border:1px solid var(--line);background:transparent;color:inherit;cursor:pointer}
button:hover{border-color:var(--acc)}button.bad{color:var(--bad)}small{opacity:.65}
</style>
<h1>SmartHive demo control</h1>
<p>Hive scenarios end by themselves after 3 minutes. Every node is its own container shaped like the prototype's Raspberry Pi 4:
1 CPU, 1800 MB of RAM, a 64 MB RAM disk, a shaped network link, a battery pack behind PoE. Battery time runs <span id=ts>20</span>&times; faster.</p>
<div class=grid id=g></div>
<script>
async function act(n,a){await fetch('/act',{method:'POST',body:JSON.stringify({node:n,action:a})});load()}
const bar=(v,max)=>`<div class=bar><i style="width:${Math.max(0,Math.min(100,100*v/max))}%"></i></div>`;
function dev(d){
 if(!d)return '<div class=dev><small>no answer from the node container</small></div>';
 if(!d.powered)return `<div class=dev><span class=warn>powered off${d.power.shut_down_on_battery?' (battery flat, waiting for PoE)':''}</span><br>battery ${d.power.soc_pct}% · ${d.power.battery_v} V</div>`;
 const v=d.vision,p=d.power,hot=d.throttled.throttled,slow=v.infer_ms_p95>v.infer_budget_ms;
 return `<div class=dev>
 <div class=row><span>power</span><span class=${p.source==='poe'?'good':'warn'}>${p.source==='poe'?'PoE, pack charging':'on battery'} · ${p.load_w} W</span></div>
 <div class=row><span>battery ${p.soc_pct}%</span><span>${p.battery_v} V · ${p.battery_ma} mA${p.hours_left!=null?' · '+p.hours_left+' h left':''}</span></div>${bar(p.soc_pct,100)}
 <div class=row><span>SoC temperature</span><span class=${hot?'warn':''}>${d.soc_temp_c} &deg;C${hot?' · THROTTLED':''}</span></div>${bar(d.soc_temp_c,85)}
 <div class=row><span>RAM</span><span>${d.mem_used_mb} / ${d.mem_limit_mb} MB</span></div>${bar(d.mem_used_mb,d.mem_limit_mb)}
 <div class=row><span>detector</span><span>${d.detector_duty_pct}% busy · load ${d.cpu_load}</span></div>${bar(d.detector_duty_pct,100)}
 <div class=row><span>YOLO11n v2 (ONNX)</span><span>here ${v.host_ms_p50??'-'} ms · Pi 4 ${v.infer_ms_p50??'-'} ms</span></div>
 <div class=row><span>Pi 4 p50/p95</span><span class=${slow?'warn':''}>${v.infer_ms_p50??'-'} / ${v.infer_ms_p95??'-'} ms (budget ${v.infer_budget_ms})</span></div>
 <div class=row><span>frames</span><span>${v.frames_analyzed} analyzed · <span class=${v.frames_dropped?'warn':''}>${v.frames_dropped} dropped</span></span></div>
 <div class=row><span>outbox</span><span>${d.outbox_pending} msgs · ${d.images_pending} images waiting</span></div>
 <div class=row><span>SD card</span><span>${d.disk_used_mb} MB used</span></div>
 <div class=row><span>link</span><span class=${d.link.profile!=='ethernet'?'warn':''}>${{field:'weak field link',down:'cable unplugged'}[d.link.profile]||'Ethernet 1 Gbit/s'}${d.link.shaped?'':' (unshaped)'}</span></div></div>`}
async function load(){
 const [s,d]=await Promise.all([(await fetch('/state')).json(),(await fetch('/devices')).json()]);
 const any=Object.values(d).find(x=>x);if(any)ts.textContent=any.power.time_scale;
 g.innerHTML=Object.entries(s).map(([n,v])=>`<div class=card><h2><span>${n}</span><small>${d[n]&&d[n].powered?'up '+Math.round(d[n].uptime_s/60)+' min':''}</small></h2>
 <div class=st>${v.power?'':'power cut · '}${v.mode!=='normal'?v.mode+' scenario · ':''}${v.temp?'temp '+(v.temp>0?'+':'')+v.temp+' &deg;C · ':''}${v.power&&v.mode==='normal'&&!v.temp?'normal hive':''}</div>
 <button onclick="act('${n}','hornet')">Hornet attack</button><button onclick="act('${n}','varroa')">Varroa outbreak</button>
 <button onclick="act('${n}','heat')">Overheating</button><button onclick="act('${n}','swarm')">Honey flow</button><br>
 ${v.source==='poe'?`<button onclick="act('${n}','battery')">Cut PoE (battery)</button><button onclick="act('${n}','lowbatt')">Low battery</button>`:`<button onclick="act('${n}','poe')">Restore PoE</button>`}
 <button onclick="act('${n}','${v.link==='field'?'ethernet':'weaklink'}')">${v.link==='field'?'Ethernet back':'Weak link'}</button> <button onclick="act('${n}','${v.link==='down'?'ethernet':'unplug'}')">${v.link==='down'?'Plug cable back':'Unplug cable'}</button>
 <button class=bad onclick="act('${n}','${v.power?'off':'on'}')">${v.power?'Cut all power':'Restore power'}</button>
 <button onclick="act('${n}','reset')">Reset</button>${dev(d[n])}</div>`).join('')}
load();setInterval(load,3000)
</script>"""


def fetch(node: str) -> dict | None:
    try:
        with urllib.request.urlopen(f"http://{node}:8091/metrics", timeout=2) as r:
            return json.loads(r.read())
    except (OSError, ValueError):
        return None


POOL = ThreadPoolExecutor(len(NODES))


class Panel(BaseHTTPRequestHandler):
    def log_message(self, *_args) -> None:
        pass

    def reply(self, body: bytes, kind: str) -> None:
        self.send_response(200)
        self.send_header("content-type", kind)
        self.send_header("content-length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        if self.path == "/state":
            self.reply(json.dumps(load()).encode(), "application/json")
        elif self.path == "/devices":
            self.reply(json.dumps(dict(zip(NODES, POOL.map(fetch, NODES)))).encode(), "application/json")
        else:
            self.reply(PAGE.encode(), "text/html; charset=utf-8")

    def do_POST(self) -> None:
        body = json.loads(self.rfile.read(int(self.headers.get("content-length", 0))) or b"{}")
        try:
            update(body["node"], body["action"])
        except (KeyError, ValueError):
            self.send_error(400)
            return
        self.reply(b"{}", "application/json")


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    ThreadingHTTPServer(("0.0.0.0", 8090), Panel).serve_forever()
