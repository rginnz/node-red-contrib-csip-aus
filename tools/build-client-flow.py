# Builds nodered/csip-aus-client-flow.json: CSIP-AUS client tab (v0).
# Covers: discovery (POST /edev), time sync (GET /tm, 10 s limit), DERControl poll, event log.
# Telemetry is NOT included yet (needs MirrorUsagePoint paths confirmed from TS5573).
import json, sys
BASE = "http://192.168.1.14:1880"   # OMV simulator; change to ANU CACTUS later
TAB = "csipclient"
nodes = []

def add(n):
    n.setdefault("z", TAB)
    n.setdefault("x", 0); n.setdefault("y", 0)
    nodes.append(n); return n["id"]

add({"id": TAB, "type": "tab", "label": "CSIP-AUS Client", "disabled": False, "info": "v0: discovery, time sync, DERControl poll, event log"})

# --- discovery ---
inj_start = add({"id": "c-inj-start", "type": "inject", "name": "start", "props": [{"p": "payload"}],
    "repeat": "", "crontab": "", "once": True, "onceDelay": 2, "topic": "", "payload": "", "payloadType": "date",
    "x": 120, "y": 80, "wires": [["c-build-disc"]]})
add({"id": "c-build-disc", "type": "function", "name": "build EndDevice", "outputs": 1,
    "func": "// sFDI is derived from the device certificate; placeholder until confirmed.\n"
            "const SFDI = flow.get('sfdi') || '0';\n"
            "msg.headers = {'Content-Type': 'application/sep+xml'};\n"
            "msg.payload = '<EndDevice xmlns=\"urn:ieee:std:2030.5:ns\"><sFDI>' + SFDI + '</sFDI><deviceCategory>0</deviceCategory></EndDevice>';\n"
            "msg.method = 'POST';\nmsg.url = '" + BASE + "/edev';\nreturn msg;",
    "x": 330, "y": 80, "wires": [["c-post-edev"]]})
add({"id": "c-post-edev", "type": "http request", "name": "POST /edev", "method": "use", "ret": "txt",
    "paytoqs": "ignore", "url": "", "tls": "", "persist": False, "proxy": "", "insecureHTTPParser": False,
    "authType": "", "senderr": False, "headers": [], "x": 530, "y": 80, "wires": [["c-parse-disc"]]})
add({"id": "c-parse-disc", "type": "function", "name": "store EndDevice href", "outputs": 1,
    "func": "const loc = msg.headers && (msg.headers.location || msg.headers.Location);\n"
            "if (loc) flow.set('edevHref', loc);\n"
            "msg.event = loc ? ('discovery OK, href ' + loc) : 'discovery reply had no Location header';\n"
            "return msg;",
    "x": 730, "y": 80, "wires": [["c-log"]]})

# --- time sync ---
add({"id": "c-inj-time", "type": "inject", "name": "time sync (start + hourly)", "props": [{"p": "payload"}],
    "repeat": "3600", "crontab": "", "once": True, "onceDelay": 5, "topic": "", "payload": "", "payloadType": "date",
    "x": 120, "y": 220, "wires": [["c-get-tm"]]})
add({"id": "c-get-tm", "type": "http request", "name": "GET /tm", "method": "GET", "ret": "txt",
    "paytoqs": "ignore", "url": BASE + "/tm", "tls": "", "persist": False, "proxy": "",
    "insecureHTTPParser": False, "authType": "", "senderr": False, "headers": [],
    "x": 330, "y": 220, "wires": [["c-check-tm"]]})
add({"id": "c-check-tm", "type": "function", "name": "check drift (10 s)", "outputs": 1,
    "func": "const m = /<currentTime>(\\d+)<\\/currentTime>/.exec(String(msg.payload));\n"
            "if (!m) { msg.event = 'time: no currentTime in /tm reply'; return msg; }\n"
            "const drift = Number(m[1]) - Math.floor(Date.now() / 1000);\n"
            "flow.set('timeDriftS', drift);\n"
            "msg.event = Math.abs(drift) > 10 ? ('time ERROR: drift ' + drift + ' s (limit 10 s)') : ('time OK: drift ' + drift + ' s');\n"
            "return msg;",
    "x": 530, "y": 220, "wires": [["c-log"]]})

# --- DERControl polling ---
add({"id": "c-inj-poll", "type": "inject", "name": "poll DERControl (10 s)", "props": [{"p": "payload"}],
    "repeat": "10", "crontab": "", "once": True, "onceDelay": 8, "topic": "", "payload": "", "payloadType": "date",
    "x": 120, "y": 360, "wires": [["c-get-derc"]]})
add({"id": "c-get-derc", "type": "http request", "name": "GET DERControl", "method": "GET", "ret": "txt",
    "paytoqs": "ignore", "url": BASE + "/edev/1/derp/1/derc", "tls": "", "persist": False, "proxy": "",
    "insecureHTTPParser": False, "authType": "", "senderr": False, "headers": [],
    "x": 340, "y": 360, "wires": [["c-parse-derc"]]})
add({"id": "c-parse-derc", "type": "function", "name": "parse export limit", "outputs": 1,
    "func": "const s = String(msg.payload);\n"
            "const prev = flow.get('exportLimitW');\n"
            "if (!/<DERControlList[\\s>\\/]/.test(s)) { msg.event = 'DERControl: unexpected reply, keeping export limit ' + prev + ' W'; return msg; }\n"
            "const m = /<opModExpLimW>[\\s\\S]*?<value>(-?\\d+)<\\/value>/.exec(s);\n"
            "const limit = m ? Number(m[1]) : (/<DERControl[\\s>\\/]/.test(s) ? prev : null);\n"
            "flow.set('exportLimitW', limit);\n"
            "if (limit === prev) return null;\n"
            "msg.event = 'export limit ' + (limit === null ? 'cleared' : limit + ' W');\n"
            "return msg;",
    "x": 540, "y": 360, "wires": [["c-log"]]})

# --- event log + errors ---
add({"id": "c-log", "type": "function", "name": "event log", "outputs": 1,
    "func": "const log = flow.get('eventLog') || [];\n"
            "log.push(new Date().toISOString() + ' ' + (msg.event || ''));\n"
            "if (log.length > 200) log.splice(0, log.length - 200);\n"
            "flow.set('eventLog', log);\n"
            "node.warn(msg.event || '');\n"
            "return null;",
    "x": 930, "y": 220, "wires": [[]]})
add({"id": "c-catch", "type": "catch", "name": "errors", "scope": None, "uncaught": False,
    "x": 120, "y": 480, "wires": [["c-catch-log"]]})
add({"id": "c-catch-log", "type": "function", "name": "log error", "outputs": 1,
    "func": "msg.event = 'ERROR ' + (msg.error && msg.error.message ? msg.error.message : 'unknown');\nreturn msg;",
    "x": 330, "y": 480, "wires": [["c-log"]]})

# Wire http response of simple sources into c-log where not already wired: parse nodes already feed c-log.
out = sys.argv[1] if len(sys.argv) > 1 else "nodered/csip-aus-client-flow.json"
with open(out, "w") as f:
    json.dump(nodes, f, indent=2)
print("wrote", out, len(nodes), "nodes")
