# Builds nodered/csip-aus-client-flow.json: CSIP-AUS client tab (v0).
# Covers: discovery (POST /edev), time sync (GET /tm, 10 s limit), DERControl poll, event log.
# Telemetry is NOT included yet (needs MirrorUsagePoint paths confirmed from TS5573).
import json, os, sys
# Set CSIP_BASE and CSIP_PEN in the environment to target CACTUS or use the real PEN; defaults are the OMV simulator and the placeholder.
BASE = os.environ.get("CSIP_BASE", "http://192.168.1.14:1880")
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
add({"id": "c-parse-derc", "type": "function", "name": "parse export/import/gen/load limits", "outputs": 1,
    "func": "const s = String(msg.payload);\n"
            "if (!/<DERControlList[\\s>\\/]/.test(s)) { msg.event = 'DERControl: unexpected reply, keeping limits'; return msg; }\n"
            "const lim = (tag, key) => {\n"
            "  const prev = flow.get(key);\n"
            "  const m = new RegExp('<' + tag + '>[\\\\s\\\\S]*?<value>(-?\\\\d+)</value>').exec(s);\n"
            "  const v = m ? Math.max(0, Number(m[1])) : (/<DERControl[\\s>\\/]/.test(s) ? prev : null);\n"  # TS5573 negative limit: rule (a), treat as 0
            "  flow.set(key, v);\n"
            "  return v === prev ? null : (tag + ' ' + (v === null ? 'cleared' : v + ' W'));\n"
            "};\n"
            "const ev = [lim('opModExpLimW', 'exportLimitW'), lim('opModImpLimW', 'importLimitW'),\n"
            "  lim('opModGenLimW', 'genLimitW'), lim('opModLoadLimW', 'loadLimitW')].filter(Boolean);\n"
            "if (!ev.length) return null;\n"
            "msg.event = ev.join('; ');\n"
            "return msg;",
    "x": 540, "y": 360, "wires": [["c-log"]]})

# --- event log + errors ---
add({"id": "c-log", "type": "function", "name": "event log", "outputs": 1,
    "func": "if (!msg.event) return null;\n"
            "const log = flow.get('eventLog') || [];\n"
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

# --- telemetry (TS5573 Table 8.1 default readings, clause 13.3.2) ---
# Roleflags: site 0x03 (isMirror + isPremisesAggregationPoint), DER 0x49 (isMirror + isDER + isSubmeter).
# UOM: W=38, VAr=63, V=29. Kind 37. Data qualifier 2 = average. Load convention: site + = import.
# UNVERIFIED: PEN (last 8 digits of mRID) and the MirrorUsagePoint/MirrorMeterReading paths (the router v2 in
# the OMV simulator now serves /mup and /mup/1/mr). Plant fields importW, exportW, pvW come from the router.
# Confirm before any witnessed test.
PEN = os.environ.get("CSIP_PEN", "68239")   # RG Energy PEN, IANA assignment 2026-12-24 (override with CSIP_PEN)
add({"id": "c-inj-mup", "type": "inject", "name": "register MirrorUsagePoint (start)", "props": [{"p": "payload"}],
    "repeat": "", "crontab": "", "once": True, "onceDelay": 12, "topic": "", "payload": "", "payloadType": "date",
    "x": 120, "y": 600, "wires": [["c-build-mup"]]})
add({"id": "c-build-mup", "type": "function", "name": "build MirrorUsagePoint", "outputs": 1,
    "func": "msg.headers = {'Content-Type': 'application/sep+xml'};\n"
            "msg.payload = '<MirrorUsagePoint xmlns=\"urn:ieee:std:2030.5:ns\"><deviceLFDI>0</deviceLFDI>'\n"
            "  + '<mRID>' + '" + PEN + "' + '</mRID>'\n"
            "  + '<serviceCategoryKind>0</serviceCategoryKind><postRate>60</postRate></MirrorUsagePoint>';\n"
            "msg.method = 'POST';\nmsg.url = '" + BASE + "/mup';\nreturn msg;",
    "x": 330, "y": 600, "wires": [["c-post-mup"]]})
add({"id": "c-post-mup", "type": "http request", "name": "POST /mup", "method": "use", "ret": "txt",
    "paytoqs": "ignore", "url": "", "tls": "", "persist": False, "proxy": "", "insecureHTTPParser": False,
    "authType": "", "senderr": False, "headers": [], "x": 530, "y": 600, "wires": [["c-parse-mup"]]})
add({"id": "c-parse-mup", "type": "function", "name": "store MUP href", "outputs": 1,
    "func": "const loc = msg.headers && (msg.headers.location || msg.headers.Location);\n"
            "if (loc) flow.set('mupHref', loc);\n"
            "msg.event = loc ? ('MirrorUsagePoint OK, href ' + loc) : 'MirrorUsagePoint reply had no Location header';\n"
            "return msg;",
    "x": 730, "y": 600, "wires": [["c-log"]]})

add({"id": "c-inj-telem", "type": "inject", "name": "telemetry tick (10 s)", "props": [{"p": "payload"}],
    "repeat": "10", "crontab": "", "once": True, "onceDelay": 15, "topic": "", "payload": "", "payloadType": "date",
    "x": 120, "y": 720, "wires": [["c-telem-gate"]]})
add({"id": "c-telem-gate", "type": "function", "name": "post at postRate (ALL-10)", "outputs": 1,
    "func": "const rate = (flow.get('postRate') || 60) * 1000;\n"
            "const last = flow.get('lastTelemPost') || 0;\n"
            "if (Date.now() - last < rate - 1000) return null;\n"
            "flow.set('lastTelemPost', Date.now());\n"
            "return msg;",
    "x": 280, "y": 720, "wires": [["c-get-state"]]})
add({"id": "c-inj-mupget", "type": "inject", "name": "read postRate (60 s)", "props": [{"p": "payload"}],
    "repeat": "60", "crontab": "", "once": True, "onceDelay": 20, "topic": "", "payload": "", "payloadType": "date",
    "x": 120, "y": 800, "wires": [["c-get-mupl"]]})
add({"id": "c-get-mupl", "type": "http request", "name": "GET MirrorUsagePointList", "method": "GET", "ret": "txt",
    "paytoqs": "ignore", "url": BASE + "/mup", "tls": "", "persist": False, "proxy": "",
    "insecureHTTPParser": False, "authType": "", "senderr": False, "headers": [],
    "x": 330, "y": 800, "wires": [["c-parse-postrate"]]})
add({"id": "c-parse-postrate", "type": "function", "name": "store postRate (ALL-10)", "outputs": 1,
    "func": "const s = String(msg.payload);\n"
            "if (!/<MirrorUsagePointList[\\s>]/.test(s)) return null;  // error reply: keep postRate\n"
            "const mup = flow.get('mupHref');\n"
            "if (!mup || s.indexOf(mup) < 0) { msg.event = 'postRate: MirrorUsagePoint not in list'; return msg; }\n"
            "const m = /<postRate>(\\d+)<\\/postRate>/.exec(s);\n"
            "if (!m) { msg.event = 'postRate: no postRate in list'; return msg; }\n"
            "const old = flow.get('postRate');\n"
            "flow.set('postRate', Number(m[1]));\n"
            "msg.event = old !== Number(m[1]) ? ('postRate set to ' + m[1] + ' s') : null;\n"
            "return msg;",
    "x": 530, "y": 800, "wires": [["c-log"]]})
add({"id": "c-get-state", "type": "http request", "name": "GET plant state", "method": "GET", "ret": "obj",
    "paytoqs": "ignore", "url": BASE + "/csip/state", "tls": "", "persist": False, "proxy": "",
    "insecureHTTPParser": False, "authType": "", "senderr": False, "headers": [],
    "x": 330, "y": 720, "wires": [["c-build-mr"]]})
add({"id": "c-build-mr", "type": "function", "name": "build MirrorMeterReadingList", "outputs": 1,
    "func": "const mup = flow.get('mupHref');\n"
            "if (!mup) { msg.event = 'telemetry skipped: no MirrorUsagePoint yet'; return msg; }\n"
            "const st = msg.payload || {};\n"
            "const p = st.plant || st;\n"
            "const t = Math.floor(Date.now() / 60000) * 60;\n"              # minute-aligned (clause 8.1)
            "const rd = (mrid, v, uom, roleflags, phase) => '<MirrorMeterReading><mRID>' + mrid + '</mRID>'\n"
            "  + '<ReadingType><accumulationBehaviour>12</accumulationBehaviour><commodity>1</commodity>'\n"
            "  + '<dataQualifier>2</dataQualifier><flowDirection>1</flowDirection><kind>37</kind>'\n"
            "  + '<phase>' + phase + '</phase><powerOfTenMultiplier>0</powerOfTenMultiplier>'\n"
            "  + '<roleFlags>' + roleflags + '</roleFlags><uom>' + uom + '</uom></ReadingType>'\n"
            "  + '<Reading><timePeriod><duration>60</duration><start>' + t + '</start></timePeriod>'\n"
            "  + '<value>' + Math.round(Number(v) || 0) + '</value></Reading></MirrorMeterReading>';\n"
            "const site = (Number(p.importW) || 0) - (Number(p.exportW) || 0);\n"   # import positive (Table 8.1 note a); fields from router plant model
            "const der = Number(p.pvW) || 0;\n"         # DER generation positive
            "msg.headers = {'Content-Type': 'application/sep+xml'};\n"
            "msg.payload = '<MirrorMeterReadingList xmlns=\"urn:ieee:std:2030.5:ns\">'\n"
            "  + rd('1' + '" + PEN + "', site, 38, 3, 128)\n"
            "  + rd('2' + '" + PEN + "', der, 38, 73, 128)\n"
            "  + '</MirrorMeterReadingList>';\n"
            "msg.method = 'POST';\nmsg.url = '" + BASE + "' + mup + '/mr';\nmsg.event = 'telemetry POST';\nreturn msg;",
    "x": 530, "y": 720, "wires": [["c-post-mr"]]})
add({"id": "c-post-mr", "type": "http request", "name": "POST MirrorMeterReadings", "method": "use", "ret": "txt",
    "paytoqs": "ignore", "url": "", "tls": "", "persist": False, "proxy": "", "insecureHTTPParser": False,
    "authType": "", "senderr": False, "headers": [], "x": 730, "y": 720, "wires": [["c-log"]]})

# --- ALL-07 / ALL-08: DER connection and operational-mode status (posted on change) ---
# ALL-07: genConnectStatus bit 0 = connected (0 on disconnect, 1 on reconnect); bit 2 = operating.
# ALL-08: operationalModeStatus 1 when stopped, 2 when operating (never 0 or 3).
# Source: plant state from GET /csip/state (plant.disconnected, plant.mode). Posted only when the status changes.
add({"id": "c-inj-der", "type": "inject", "name": "DER status poll (5 s)", "props": [{"p": "payload"}],
    "repeat": "5", "crontab": "", "once": True, "onceDelay": 25, "topic": "", "payload": "", "payloadType": "date",
    "x": 120, "y": 900, "wires": [["c-get-der-state"]]})
add({"id": "c-get-der-state", "type": "http request", "name": "GET plant state (DER)", "method": "GET", "ret": "obj",
    "paytoqs": "ignore", "url": BASE + "/csip/state", "tls": "", "persist": False, "proxy": "",
    "insecureHTTPParser": False, "authType": "", "senderr": False, "headers": [],
    "x": 330, "y": 900, "wires": [["c-build-ders"]]})
add({"id": "c-build-ders", "type": "function", "name": "DERStatus on change (ALL-07/08)", "outputs": 1,
    "func": "if (!msg.payload || !msg.payload.plant) return null;  // error reply: send nothing\n"
            "const p = msg.payload.plant;\n"
            "const connected = !p.disconnected;\n"
            "const operating = connected && p.mode === 'Inverting';\n"
            "const gcs = (connected ? 1 : 0) | (operating ? 4 : 0);\n"
            "const oms = operating ? 2 : 1;\n"
            "const key = gcs + ':' + oms;\n"
            "if (flow.get('lastDerKey') === key) return null;\n"
            "msg.derKey = key;  // stored only after the POST is accepted\n"
            "const t = Math.floor(Date.now() / 1000);\n"
            "msg.event = 'DERStatus: connected=' + connected + ' operating=' + operating\n"
            "  + ' (genConnectStatus ' + gcs + ', operationalModeStatus ' + oms + ')';\n"
            "msg.headers = {'Content-Type': 'application/sep+xml'};\n"
            "msg.payload = '<DERStatus xmlns=\"urn:ieee:std:2030.5:ns\"><readingTime>' + t + '</readingTime>'\n"
            "  + '<genConnectStatus><dateTime>' + t + '</dateTime><value>' + gcs + '</value></genConnectStatus>'\n"
            "  + '<operationalModeStatus><dateTime>' + t + '</dateTime><value>' + oms + '</value></operationalModeStatus>'\n"
            "  + '</DERStatus>';\n"
            "msg.method = 'POST';\nmsg.url = '" + BASE + "/edev/1/der/1/ders';\nreturn msg;",
    "x": 530, "y": 900, "wires": [["c-post-ders"]]})
add({"id": "c-post-ders", "type": "http request", "name": "POST DERStatus", "method": "use", "ret": "txt",
    "paytoqs": "ignore", "url": "", "tls": "", "persist": False, "proxy": "", "insecureHTTPParser": False,
    "authType": "", "senderr": False, "headers": [], "x": 730, "y": 900, "wires": [["c-der-ok"]]})
add({"id": "c-der-ok", "type": "function", "name": "DERStatus accepted?", "outputs": 1,
    "func": "if (msg.statusCode >= 200 && msg.statusCode < 300) {\n"
            "  flow.set('lastDerKey', msg.derKey);\n"
            "  msg.event = 'DERStatus accepted (' + msg.statusCode + ')';\n"
            "  return msg;\n"
            "}\n"
            "if (msg.statusCode) { msg.event = 'DERStatus rejected (' + msg.statusCode + ')'; return msg; }\n"
            "return null;  // network failure: caught by the errors node; sent again on the next poll\n",
    "x": 930, "y": 900, "wires": [["c-log"]]})

# --- ALL-09: DERCapability on connection, DERSettings on change ---
# NAMEPLATE values are PLACEHOLDERS until the real Victron figures are confirmed (W, VA, var; PF as displacement x 1000).
NAMEPLATE = {"chargeW": 5000, "dischargeW": 5000, "maxW": 5000, "maxVA": 5000, "maxVar": 5000, "maxVarNeg": 5000, "pfDisp": 950}
# doeModesSupported bits (TS5573 Table 9.1.1): 0 opModExpLimW, 1 opModImpLimW, 2 opModGenLimW, 3 opModLoadLimW. All four supported.
DOE_SUPPORTED = 15
NS_CSIPAUS = 'xmlns:csipaus="https://csipaus.org.au/ns"'
add({"id": "c-inj-cap", "type": "inject", "name": "DERCapability on connection (ALL-09)", "props": [{"p": "payload"}],
    "repeat": "", "crontab": "", "once": True, "onceDelay": 30, "topic": "", "payload": "", "payloadType": "date",
    "x": 120, "y": 1020, "wires": [["c-build-cap"]]})
add({"id": "c-build-cap", "type": "function", "name": "build DERCapability", "outputs": 1,
    "func": "if (flow.get('capPosted')) return null;  // post on connection, once until accepted\n"
            "const N = " + json.dumps(NAMEPLATE) + ";\n"
            "const av = (tag, v) => '<' + tag + '><value>' + v + '</value><multiplier>0</multiplier></' + tag + '>';\n"
            "msg.headers = {'Content-Type': 'application/sep+xml'};\n"
            "msg.payload = '<DERCapability xmlns=\"urn:ieee:std:2030.5:ns\" " + NS_CSIPAUS + ">'\n"
            "  + av('rtgMaxChargeRateW', N.chargeW) + av('rtgMaxDischargeRateW', N.dischargeW)\n"
            "  + av('rtgMaxVA', N.maxVA) + av('rtgMaxVar', N.maxVar) + av('rtgMaxVarNeg', N.maxVarNeg)\n"
            "  + av('rtgMaxW', N.maxW)\n"
            "  + '<rtgMinPFSetPos><displacement>' + N.pfDisp + '</displacement><multiplier>-3</multiplier></rtgMinPFSetPos>'\n"
            "  + '<csipaus:doeModesSupported>" + str(DOE_SUPPORTED) + "</csipaus:doeModesSupported>'\n"
            "  + '</DERCapability>';\n"
            "msg.method = 'POST';\nmsg.url = '" + BASE + "/edev/1/der/1/dercap';\n"
            "return msg;",
    "x": 330, "y": 1020, "wires": [["c-post-cap"]]})
add({"id": "c-post-cap", "type": "http request", "name": "POST DERCapability", "method": "use", "ret": "txt",
    "paytoqs": "ignore", "url": "", "tls": "", "persist": False, "proxy": "", "insecureHTTPParser": False,
    "authType": "", "senderr": False, "headers": [], "x": 530, "y": 1020, "wires": [["c-cap-ok"]]})
add({"id": "c-cap-ok", "type": "function", "name": "DERCapability accepted?", "outputs": 1,
    "func": "if (msg.statusCode >= 200 && msg.statusCode < 300) {\n"
            "  flow.set('capPosted', true);\n"
            "  msg.event = 'DERCapability accepted (' + msg.statusCode + ')';\n"
            "  return msg;\n"
            "}\n"
            "if (msg.statusCode) { msg.event = 'DERCapability rejected (' + msg.statusCode + ')'; return msg; }\n"
            "return null;  // network failure: retried by the next DERCapability post\n",
    "x": 730, "y": 1020, "wires": [["c-log"]]})

add({"id": "c-inj-set", "type": "inject", "name": "DERSettings on change (ALL-09)", "props": [{"p": "payload"}],
    "repeat": "10", "crontab": "", "once": True, "onceDelay": 35, "topic": "", "payload": "", "payloadType": "date",
    "x": 120, "y": 1100, "wires": [["c-build-set"]]})
add({"id": "c-build-set", "type": "function", "name": "build DERSettings (on change)", "outputs": 1,
    "func": "const on = (k) => flow.get(k) !== null && flow.get(k) !== undefined;\n"
            "const bits = (on('exportLimitW') ? 1 : 0) | (on('importLimitW') ? 2 : 0)\n"
            "  | (on('genLimitW') ? 4 : 0) | (on('loadLimitW') ? 8 : 0);\n"
            "const key = String(bits);\n"
            "if (flow.get('lastSetKey') === key) return null;  // post on change only\n"
            "msg.setKey = key;\n"
            "msg.headers = {'Content-Type': 'application/sep+xml'};\n"
            "msg.payload = '<DERSettings xmlns=\"urn:ieee:std:2030.5:ns\" " + NS_CSIPAUS + ">'\n"
            "  + '<setMaxW><value>" + str(NAMEPLATE['maxW']) + "</value><multiplier>0</multiplier></setMaxW>'\n"
            "  + '<csipaus:doeModesEnabled>' + bits + '</csipaus:doeModesEnabled>'\n"
            "  + '</DERSettings>';\n"
            "msg.method = 'POST';\nmsg.url = '" + BASE + "/edev/1/der/1/derg';\n"
            "return msg;",
    "x": 330, "y": 1100, "wires": [["c-post-set"]]})
add({"id": "c-post-set", "type": "http request", "name": "POST DERSettings", "method": "use", "ret": "txt",
    "paytoqs": "ignore", "url": "", "tls": "", "persist": False, "proxy": "", "insecureHTTPParser": False,
    "authType": "", "senderr": False, "headers": [], "x": 530, "y": 1100, "wires": [["c-set-ok"]]})
add({"id": "c-set-ok", "type": "function", "name": "DERSettings accepted?", "outputs": 1,
    "func": "if (msg.statusCode >= 200 && msg.statusCode < 300) {\n"
            "  flow.set('lastSetKey', msg.setKey);\n"
            "  msg.event = 'DERSettings accepted (' + msg.statusCode + ') doeModesEnabled ' + msg.setKey;\n"
            "  return msg;\n"
            "}\n"
            "if (msg.statusCode) { msg.event = 'DERSettings rejected (' + msg.statusCode + ')'; return msg; }\n"
            "return null;  // network failure: sent again on the next tick\n",
    "x": 730, "y": 1100, "wires": [["c-log"]]})

# Wire http response of simple sources into c-log where not already wired: parse nodes already feed c-log.
out =sys.argv[1] if len(sys.argv) > 1 else "nodered/csip-aus-client-flow.json"
with open(out, "w") as f:
    json.dump(nodes, f, indent=2)
print("wrote", out, len(nodes), "nodes")
