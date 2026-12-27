#!/usr/bin/env python3
"""mark3 bench hub: one page with tabs for every part of the Medicycler system.

Tabs: Overview (live connectivity), Full assembly (end-to-end checklist), Board bench
(the combined carrier + wheel bench), Parent website (built site), Parent backend (API tester),
System tests (runs the project's own test commands), Orchestration (AgentNexus).
Loopback only. Hub actions use the page token and Origin. The provider portal uses its own bearer token.
"""
import argparse, json, mimetypes, os, plistlib, re, secrets, subprocess, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from mark3_senior import TESTS, project_path


SENIOR = project_path()
PORTS = {"bench": int(os.environ.get("MARK3_BENCH_PORT", 8770)),
         "backend": int(os.environ.get("MARK3_BACKEND_PORT", 8787)), "orchestration": 8866}
PROVIDER = os.environ.get("DEMO_PROVIDER_PASSWORD", "demo-provider")
DEVICE = os.environ.get("DEMO_DEVICE_KEY", "demo-device")
RUNNING = {}
LOCK = threading.Lock()


def up(port):
    import socket
    with socket.socket() as s:
        s.settimeout(0.3)
        return s.connect_ex(("127.0.0.1", port)) == 0


def get_json(url, headers=None, timeout=3):
    with urlopen(Request(url, headers=headers or {}), timeout=timeout) as r:
        return json.load(r)


def backend(path, method="GET", body=None, role="provider"):
    key = PROVIDER if role == "provider" else DEVICE
    data = json.dumps(body).encode() if body is not None else None
    req = Request(f"http://127.0.0.1:{PORTS['backend']}/api/{path}", data=data, method=method,
                  headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"})
    with urlopen(req, timeout=5) as r:
        return json.load(r)


def usb():
    try:
        tree = plistlib.loads(subprocess.run(["/usr/sbin/ioreg", "-a", "-p", "IOUSB"], capture_output=True,
                                             timeout=5).stdout)
    except Exception:
        return []
    found = []

    def walk(nodes):
        for n in nodes:
            if "USB Product Name" in n:
                found.append({"name": n["USB Product Name"], "vid": n.get("idVendor", 0), "pid": n.get("idProduct", 0)})
            walk(n.get("IORegistryEntryChildren", []))
    walk(tree if isinstance(tree, list) else [tree])
    return found


def status():
    out = {"time": time.time(), "services": {k: up(v) for k, v in PORTS.items()}}
    devices = usb()
    out["usb"] = devices
    out["stlink"] = any("st-link" in d["name"].lower() or "stlink" in d["name"].lower() for d in devices)
    out["carrier_usb"] = any(d["vid"] == 0x1A86 for d in devices)
    out["serial_ports"] = sorted(str(p) for p in Path("/dev").glob("cu.usb*")) + sorted(
        str(p) for p in Path("/dev").glob("cu.wch*"))
    if out["services"]["bench"]:
        try:
            st = get_json(f"http://127.0.0.1:{PORTS['bench']}/api/state", {"Host": f"127.0.0.1:{PORTS['bench']}"})
            out["carrier"], out["wheel"], out["sim"] = st.get("carrier"), st.get("wheel"), st.get("sim")
            out["events"] = st.get("events", [])[-15:]
        except Exception as e:
            out["bench_error"] = str(e)
    if out["services"]["backend"]:
        try:
            out["backend"] = backend("state")
        except Exception as e:
            out["backend_error"] = str(e)
    return out


def run_test(name):
    label, cmd = TESTS[name]
    with LOCK:
        if RUNNING.get(name, {}).get("state") == "running":
            return
        RUNNING[name] = {"state": "running", "started": time.time(), "label": label}
    try:
        p = subprocess.run(cmd, cwd=SENIOR, capture_output=True, text=True, timeout=600)
        res = {"state": "pass" if p.returncode == 0 else "fail", "rc": p.returncode,
               "output": (p.stdout + p.stderr)[-6000:]}
    except FileNotFoundError as e:
        res = {"state": "fail", "rc": None, "output": f"Missing tool: {e}"}
    except subprocess.TimeoutExpired:
        res = {"state": "fail", "rc": None, "output": "Timed out after 10 minutes"}
    with LOCK:
        RUNNING[name].update(res, finished=time.time())


class Hub(ThreadingHTTPServer):
    def __init__(self, port):
        super().__init__(("127.0.0.1", port), H)
        self.origin = f"http://127.0.0.1:{self.server_port}"
        self.token = secrets.token_urlsafe(24)


class H(BaseHTTPRequestHandler):
    def send(self, code, ctype, body):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def js(self, code, obj):
        self.send(code, "application/json", json.dumps(obj).encode())

    def provider_api(self, data=None):
        """Forward the provider portal's own bearer token and return the demo API response."""
        req = Request(f"http://127.0.0.1:{PORTS['backend']}{self.path}", data=data, method=self.command,
                      headers={"Authorization": self.headers.get("Authorization", ""),
                               "Content-Type": "application/json"})
        try:
            with urlopen(req, timeout=5) as response:
                self.send(response.status, "application/json", response.read())
        except HTTPError as error:
            with error:
                self.send(error.code, "application/json", error.read())
        except (URLError, TimeoutError):
            self.js(502, {"error": "Senior Design backend unavailable"})

    def do_GET(self):
        if self.headers.get("Host") != self.server.origin[7:]:
            return self.js(403, {"error": "use the exact loopback URL"})
        path = self.path.split("?")[0]
        if path == "/":
            page = PAGE.replace("__TOKEN__", self.server.token).replace("__PORTS__", json.dumps(PORTS))
            return self.send(200, "text/html; charset=utf-8", page.encode())
        if path == "/health":
            return self.js(200, {"service": "mark3-senior-bench", "board_port": PORTS["bench"]})
        if path == "/api/state":
            return self.provider_api()
        if path == "/api/status":
            return self.js(200, status())
        if path == "/api/tests":
            with LOCK:
                return self.js(200, {k: {"label": v[0], "cmd": " ".join(v[1]), **RUNNING.get(k, {"state": "idle"})}
                                     for k, v in TESTS.items()})
        if path.startswith(("/site/", "/assets/")):
            root = (SENIOR / "dist").resolve()
            relative = (path[6:] or "index.html") if path.startswith("/site/") else path[1:]
            f = (root / relative).resolve()
            if root in f.parents and f.is_file():
                return self.send(200, mimetypes.guess_type(f.name)[0] or "application/octet-stream", f.read_bytes())
            return self.js(404, {"error": "site not built (run npm run build in seniordesign)"})
        return self.js(404, {"error": "not found"})

    def do_POST(self):
        if (self.headers.get("Host") != self.server.origin[7:]
                or self.headers.get("Origin") != self.server.origin):
            return self.js(403, {"error": "request did not come from the hub page"})
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            return self.js(400, {"error": "invalid request length"})
        if not 0 <= n <= 4096:
            return self.js(413, {"error": "request too large"})
        path = self.path
        if path in ("/api/request", "/api/schedule", "/api/plan", "/api/pair", "/api/login", "/api/logout", "/api/alerts/seen"):
            return self.provider_api(self.rfile.read(n) or b"{}")
        if not secrets.compare_digest(self.headers.get("X-Hub-Token", ""), self.server.token):
            return self.js(403, {"error": "request did not come from the hub page"})
        try:
            body = json.loads(self.rfile.read(n) or b"{}")
        except ValueError:
            return self.js(400, {"error": "invalid JSON"})
        try:
            if path.startswith("/api/test/"):
                name = path[10:]
                if name not in TESTS:
                    return self.js(404, {"error": "unknown test"})
                threading.Thread(target=run_test, args=(name,), daemon=True).start()
                return self.js(200, {"started": name})
            if path == "/api/backend/request":
                return self.js(200, backend("request", "POST", {"wheel": int(body.get("wheel", 1))}))
            if path == "/api/backend/schedule":
                return self.js(200, backend("schedule", "POST", {"wheel": int(body.get("wheel", 1)),
                                                                 "time": str(body.get("time", ""))}))
            if path == "/api/backend/simulate-device":
                polled = backend("device/poll", role="device")
                report = {"device": {"state": "idle", "simulatedBy": "mark3 bench"}}
                return self.js(200, {"polled": polled, "reported": backend("device/report", "POST", report, "device")})
        except Exception as e:
            return self.js(502, {"error": str(e)})
        return self.js(404, {"error": "not found"})

    def log_message(self, *a):
        pass


PAGE = r"""<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Medicycler test bench</title>
<meta name="viewport" content="width=device-width,initial-scale=1">
<style>
:root{color-scheme:dark;--bg:#101719;--p:#172125;--l:#304044;--t:#ecf4f2;--m:#a3b8b9;--ok:#80edd0;--bad:#ff9a8a;--warn:#ffd394;font:15px/1.45 system-ui,sans-serif}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--t)}
header{position:sticky;top:0;background:#121c1f;border-bottom:1px solid var(--l);z-index:5}
.top{display:flex;align-items:center;gap:16px;padding:12px 20px}.top h1{font-size:1.15rem;margin:0}
nav{display:flex;gap:2px;padding:0 14px;overflow-x:auto}
nav button{background:none;border:0;border-bottom:3px solid transparent;color:var(--m);padding:10px 14px;font:inherit;font-weight:650;cursor:pointer;white-space:nowrap}
nav button.on{color:var(--t);border-color:var(--ok)}
main{padding:18px 20px;max-width:1400px;margin:auto}section{display:none}section.on{display:block}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:12px}
.card{background:var(--p);border:1px solid var(--l);border-radius:10px;padding:14px 16px}
.card h3{margin:0 0 6px;font-size:.95rem}.s{font-weight:700}.ok{color:var(--ok)}.bad{color:var(--bad)}.warn{color:var(--warn)}.m{color:var(--m)}
button.b{background:#233337;color:var(--t);border:1px solid #405356;border-radius:8px;padding:7px 12px;font:inherit;font-weight:650;cursor:pointer}
button.b:hover{border-color:var(--ok)}pre{background:#0c1214;border:1px solid var(--l);border-radius:8px;padding:10px;max-height:320px;overflow:auto;white-space:pre-wrap;font-size:.8rem}
iframe{width:100%;height:calc(100vh - 150px);border:1px solid var(--l);border-radius:10px;background:#fff}
table{width:100%;border-collapse:collapse}td,th{text-align:left;padding:7px 8px;border-top:1px solid var(--l);vertical-align:top}
ol li{margin:8px 0}input,select{background:#0c1214;color:var(--t);border:1px solid var(--l);border-radius:6px;padding:6px}
</style></head><body>
<header><div class="top"><h1>Medicycler test bench</h1><span class="m" id="clock"></span></div>
<nav id="tabs"></nav></header><main>
<section id="overview"><div class="grid" id="cards"></div><h3>Recent bench events</h3><pre id="events">—</pre></section>
<section id="assembly"><div class="card"><h3>Full assembly check</h3>
<p class="m">Work down the list. Each line updates live. Hardware steps that move parts happen in the Board bench tab, with its own safety confirmations.</p>
<ol id="steps"></ol>
<div style="display:flex;gap:8px;flex-wrap:wrap"><button class="b" onclick="req(1)">Send dispense request · wheel 1</button>
<button class="b" onclick="req(2)">Send dispense request · wheel 2</button>
<button class="b" onclick="simDev()">Simulate device poll + report</button></div>
<pre id="asmlog">No actions yet.</pre></div></section>
<section id="bench"><div class="card"><h3>Board bench (carrier + wheel)</h3>
<p class="m">The combined bench has its own tabs: Carrier, Wheel, Optical &amp; Hall, I²C / I³C, Session events. It only runs in its own window for safety (it refuses to be embedded). Stop move and Solenoid off stay in its header.</p>
<button class="b" onclick="window.open('http://127.0.0.1:'+P.bench+'/','bench')">Open board bench</button>
<span id="benchstate" class="m"></span></div></section>
<section id="site"><iframe src="/site/index.html" title="Parent website"></iframe></section>
<section id="api"><div class="card"><h3>Parent backend · port <span id="bp"></span></h3>
<p>Wheel <select id="w"><option>1</option><option>2</option></select> time <input id="t" value="20:30" size="6">
<button class="b" onclick="req(+w.value)">Request dispense</button> <button class="b" onclick="sched()">Add schedule</button>
<button class="b" onclick="simDev()">Simulate device</button></p>
<table><tbody id="dev"></tbody></table><h3>Commands</h3><pre id="cmds">—</pre><h3>Events</h3><pre id="bev">—</pre></div></section>
<section id="tests"><div class="card"><h3>System tests</h3><p class="m">Runs the project's own test commands in seniordesign. Tests that touch hardware are in the Board bench tab.</p>
<button class="b" onclick="runAll()">Run all</button><table><tbody id="tlist"></tbody></table><pre id="tout">Select a result to see its output.</pre></div></section>
<section id="orch"><div class="card" style="margin-bottom:10px"><button class="b" onclick="window.open('http://127.0.0.1:'+P.orchestration+'/','orch')">Open in its own window</button>
<span class="m"> If the frame below is blank, use this button.</span></div><iframe id="orchf" title="Orchestration"></iframe></section>
</main><script>
const TOKEN="__TOKEN__",P=__PORTS__;const $=id=>document.getElementById(id);
const TABS=[["overview","Overview"],["assembly","Full assembly"],["bench","Board bench"],["site","Parent website"],["api","Parent backend"],["tests","System tests"],["orch","Orchestration"]];
$("tabs").innerHTML=TABS.map(([id,n])=>`<button data-t="${id}">${n}</button>`).join("");
function show(id){document.querySelectorAll("section").forEach(s=>s.classList.toggle("on",s.id==id));document.querySelectorAll("nav button").forEach(b=>b.classList.toggle("on",b.dataset.t==id));
 if(id=="orch"&&!$("orchf").src)$("orchf").src="http://127.0.0.1:"+P.orchestration+"/";location.hash=id}
$("tabs").onclick=e=>e.target.dataset.t&&show(e.target.dataset.t);show((location.hash||"#overview").slice(1));$("bp").textContent=P.backend;
const esc=s=>String(s??"").replace(/[&<>]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;"})[c]);
const yes=(v,a,b)=>`<span class="s ${v?"ok":"bad"}">${v?a:b}</span>`;
async function post(p,b){const r=await fetch(p,{method:"POST",headers:{"Content-Type":"application/json","X-Hub-Token":TOKEN},body:JSON.stringify(b||{})});const j=await r.json();if(!r.ok)throw Error(j.error);return j}
function logA(t){$("asmlog").textContent=new Date().toLocaleTimeString()+"  "+t+"\n"+$("asmlog").textContent}
async function req(w){try{const j=await post("/api/backend/request",{wheel:w});logA("Request sent for wheel "+w+": "+JSON.stringify(j))}catch(e){logA("Request failed: "+e.message)}tick()}
async function sched(){try{logA("Schedule: "+JSON.stringify(await post("/api/backend/schedule",{wheel:+$("w").value,time:$("t").value})))}catch(e){logA("Schedule failed: "+e.message)}tick()}
async function simDev(){try{const j=await post("/api/backend/simulate-device");logA("Simulated device polled "+(j.polled.commands||[]).length+" command(s) and reported idle")}catch(e){logA("Simulate failed: "+e.message)}tick()}
let S={};
function phase(b){if(!b)return'<span class="bad s">bench not running</span>';const p=b.phase||"—";return`<span class="s ${/live|connected|bound/.test(p)?"ok":/lost|error/.test(p)?"bad":"warn"}">${esc(p)}</span>${b.simulated?' <span class="warn">SIMULATED</span>':""}`}
function render(){const s=S,sv=s.services||{},be=s.backend||{},d=be.device||{};
 $("clock").textContent="updated "+new Date().toLocaleTimeString();
 $("cards").innerHTML=[
 ["Board bench server",yes(sv.bench,"running · "+P.bench,"not running")],
 ["Parent backend",yes(sv.backend,"running · "+P.backend,"not running")],
 ["Orchestration",yes(sv.orchestration,"running · "+P.orchestration,"not running")],
 ["ST-LINK (wheel probe)",yes(s.stlink,"on USB","not on USB")],
 ["Carrier USB-UART (CH343)",yes(s.carrier_usb,"on USB","not on USB")],
 ["ESP32-P4 carrier link",phase(s.carrier)+`<div class="m">${esc(s.carrier&&(s.carrier.port||""))}</div>`],
 ["Wheel module link",phase(s.wheel)+`<div class="m">${esc(s.wheel&&s.wheel.identity?JSON.stringify(s.wheel.identity):"")}</div>`],
 ["Device seen by backend",yes(d.online,"online · "+esc(d.lastSeen),"never reported")],
 ["Serial ports",`<span class="m">${esc((s.serial_ports||[]).join(", ")||"none")}</span>`]
 ].map(([h,v])=>`<div class="card"><h3>${h}</h3>${v}</div>`).join("");
 $("events").textContent=(s.events||[]).map(e=>new Date(e.t*1000).toLocaleTimeString()+"  "+(e.board||e.source||"")+"  "+(e.msg||e.message||JSON.stringify(e))).join("\n")||"—";
 $("benchstate").innerHTML=" carrier "+phase(s.carrier)+" · wheel "+phase(s.wheel);
 const steps=[[sv.bench&&sv.backend,"Bench server and parent backend are running"],[s.carrier_usb,"ESP32-P4 carrier is plugged in (CH343 USB-UART)"],
 [s.carrier&&/live|connected/.test(s.carrier.phase),"Carrier is live in the bench (rails and telemetry streaming)"],[s.stlink,"ST-LINK is plugged in for the wheel module"],
 [s.wheel&&s.wheel.live,"Wheel module answers over SWD (identity and diagnostic version read)"],[s.wheel&&s.wheel.tmc_verified,"Stepper driver preflight passed (Board bench → Wheel → Read TMC2226, 12 V on)"],
 [d.online&&!d.simulatedBy,"The real dispenser has reported to the parent backend (simulated reports do not count)"],[(be.commands||[]).some(c=>c.status&&c.status!="pending"),"A dispense request made it from the backend to the device and back"]];
 $("steps").innerHTML=steps.map(([v,t])=>`<li>${v?'<span class="ok s">✓</span>':'<span class="m">○</span>'} ${t}</li>`).join("");
 $("dev").innerHTML=Object.entries(d).map(([k,v])=>`<tr><th>${esc(k)}</th><td>${esc(typeof v=="object"?JSON.stringify(v):v)}</td></tr>`).join("")||`<tr><td class="bad">${esc(s.backend_error||"backend not running")}</td></tr>`;
 $("cmds").textContent=JSON.stringify(be.commands||[],null,1);$("bev").textContent=JSON.stringify(be.events||[],null,1)}
async function tick(){try{S=await (await fetch("/api/status")).json();render()}catch(e){$("clock").textContent="hub unreachable"}}
let T={};async function tests(){T=await (await fetch("/api/tests")).json();
 $("tlist").innerHTML=Object.entries(T).map(([k,t])=>`<tr><td>${esc(t.label)}<div class="m"><code>${esc(t.cmd)}</code></div></td><td class="s ${t.state=="pass"?"ok":t.state=="fail"?"bad":"warn"}">${t.state}</td><td><button class="b" onclick="runT('${k}')">Run</button> <button class="b" onclick="outT('${k}')">Output</button></td></tr>`).join("")}
async function runT(k){await post("/api/test/"+k);tests()}function outT(k){$("tout").textContent=T[k].output||"No output yet."}
async function runAll(){for(const k of Object.keys(T))await post("/api/test/"+k);tests()}
tick();tests();setInterval(tick,3000);setInterval(tests,2500);
</script></body></html>"""

if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--port", type=int, default=8780)
    a = ap.parse_args()
    with Hub(a.port) as hub:
        print(f"Medicycler test bench at {hub.origin}", flush=True)
        hub.serve_forever()
