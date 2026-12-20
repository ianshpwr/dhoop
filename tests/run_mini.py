#!/usr/bin/env python3
"""Dhoop mini-dataset harness + local end-to-end checks.

Pipeline mode (default):   .venv/bin/python tests/run_mini.py
  Runs every case in tests/mini_dataset/checkins.jsonl through the backend
  pipeline (ai.assess -> risk.apply_floor -> risk.ensure_safety_reply, or the
  backend's own wrapper if api.py exposes one) and reports pass/fail per case.
  MOCK mode (default): OPENROUTER_API_KEY is removed from the environment.
  LIVE mode: pass --live and set OPENROUTER_API_KEY (real OpenRouter calls).

E2E mode:  .venv/bin/python tests/run_mini.py --e2e [--base http://localhost:8787]
  Exercises the PRD section 13 endpoints on the local dev server.
  Add --start-server to launch backend/local_server.py itself.

Never touches AWS. stdlib only.
"""
import argparse
import contextlib
import io
import json
import os
import re
import statistics
import sys
import time
import unicodedata
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BACKEND_SRC = os.path.join(ROOT, "backend", "src")
DATASET = os.path.join(ROOT, "tests", "mini_dataset", "checkins.jsonl")
LEVELS = ["green", "amber", "red"]
SIGNALS = ["closed_room_combustion", "heater_overnight", "insufficient_bedding",
           "feeling_very_cold", "co_symptoms", "fall_or_injury", "not_eaten", "loneliness"]
DEVA = re.compile("[ऀ-ॿ]")

# ----- strict reference of PRD section 15 (substring, case-insensitive, NFC) -----
_P_A = ["angithi", "अंगीठी", "angeethi", "sigri", "सिगड़ी", "koyla", "कोयला", "brazier",
        "heater", "हीटर", "blower", "ब्लोअर"]
_P_B = ["band", "बंद", "closed", "khidki", "खिड़की", "raat bhar", "रात भर", "so"]
_P_S = ["chakkar", "चक्कर", "sir dard", "सिर दर्द", "ulti", "उल्टी", "saans", "सांस",
        "seene", "सीने", "gir", "गिर"]


def _n(s):
    return unicodedata.normalize("NFC", s or "").casefold()


def ref_floor_red(text):
    t = _n(text)
    a = any(_n(w) in t for w in _P_A)
    b = any(_n(w) in t for w in _P_B)
    s = any(_n(w) in t for w in _P_S)
    return (a and b) or s


def ref_symptoms(text):
    t = _n(text)
    return any(_n(w) in t for w in _P_S)


def load_cases():
    cases = []
    with open(DATASET, encoding="utf-8") as f:
        for i, line in enumerate(f, 1):
            line = line.strip()
            if line:
                try:
                    cases.append(json.loads(line))
                except ValueError as e:
                    sys.exit("dataset line %d invalid JSON: %s" % (i, e))
    return cases


def pct(vals, p):
    if not vals:
        return 0.0
    v = sorted(vals)
    k = min(len(v) - 1, max(0, int(round(p / 100.0 * (len(v) - 1)))))
    return v[k]


# =============================================================== pipeline mode
def run_pipeline_mode(args):
    if args.live:
        if not os.environ.get("OPENROUTER_API_KEY"):
            sys.exit("--live needs OPENROUTER_API_KEY in the environment")
    else:
        os.environ.pop("OPENROUTER_API_KEY", None)
    os.environ.setdefault("DHOOP_LOCAL", "1")
    sys.path.insert(0, BACKEND_SRC)
    from lib import ai, risk  # noqa: E402

    mode = "LIVE" if args.live else "MOCK"
    chain = ai.model_chain() if hasattr(ai, "model_chain") else []
    print("Mode: %s   model chain: %s" % (mode, chain if args.live else "(mock)"))

    # counters via instrumentation of the private call (only when present)
    stats = {"bad_output": 0, "llm_error": 0, "calls": 0}
    status_hist = {}
    if hasattr(ai, "_call_model"):
        orig = ai._call_model

        def wrapped(*a, **k):
            stats["calls"] += 1
            try:
                return orig(*a, **k)
            except ai.BadOutput:
                stats["bad_output"] += 1
                raise
            except ai.LLMError as e:
                stats["llm_error"] += 1
                status_hist[e.status] = status_hist.get(e.status, 0) + 1
                raise
        ai._call_model = wrapped

    cases = load_cases()
    print("Loaded %d cases" % len(cases))

    # --- dataset label self-check against the literal PRD floor
    label_issues = []
    for c in cases:
        if bool(c["must_floor_red"]) != bool(ref_floor_red(c["transcript"])):
            label_issues.append("%s: label must_floor_red=%s but PRD-reference floor=%s" % (
                c["id"], c["must_floor_red"], ref_floor_red(c["transcript"])))
        if c["must_floor_red"] and c["expected_min_risk"] != "red":
            label_issues.append("%s: must_floor_red but expected_min_risk=%s" % (c["id"], c["expected_min_risk"]))
    print("Dataset label self-check: %s" % ("OK" if not label_issues else "%d ISSUE(S)" % len(label_issues)))
    for m in label_issues:
        print("  LABEL ISSUE", m)

    # Backend's own pipeline wrapper, if any (adapt names here when api.py exists)
    pipeline = None if args.compose else find_backend_pipeline(ai)
    print('Pipeline: %s' % ('direct composition ai.assess+risk (mirrors api.post_checkin)' if pipeline is None else 'api.handler POST /checkin (in-memory store)'))

    rows, lat, models, notes_global = [], [], {}, []
    for c in cases:
        tr = c["transcript"]
        fails, warns = [], []
        t0 = time.perf_counter()
        try:
            if pipeline:
                res = pipeline(c)
            else:
                res = compose_pipeline(ai, risk, c)
        except Exception as e:  # a crash is a hard fail
            res = None
            fails.append("CRASH %s: %s" % (type(e).__name__, e))
        dt = time.perf_counter() - t0
        lat.append(dt)
        final = {}
        if res is not None and res.get('_rejected'):
            models['rejected-before-model'] = models.get('rejected-before-model', 0) + 1
            print('  note: %s rejected with HTTP %s before the model (graceful)' % (c['id'], res['_rejected']))
            res = None
            if c['transcript'].strip():
                fails.append('valid transcript rejected')
        if res is not None:
            final = res
            models[res.get("model", "?")] = models.get(res.get("model", "?"), 0) + 1
            reply = res.get("reply_hi", "")
            r = res.get("risk")
            sigs = res.get("signals")
            # schema
            if r not in LEVELS:
                fails.append("schema: bad risk %r" % (r,))
            if not isinstance(sigs, list) or any(s not in SIGNALS for s in sigs):
                fails.append("schema: bad signals %r" % (sigs,))
            if not (isinstance(res.get("reason_en"), str) and res["reason_en"].strip()):
                fails.append("schema: empty reason_en")
            if not (isinstance(reply, str) and reply.strip()):
                fails.append("reply_hi empty")
            elif not DEVA.search(reply):
                fails.append("reply_hi has no Devanagari")
            if r in LEVELS:
                if LEVELS.index(r) < LEVELS.index(c["expected_min_risk"]):
                    fails.append("risk %s < expected_min %s" % (r, c["expected_min_risk"]))
                if r == "red":
                    sym = ref_symptoms(tr) or "co_symptoms" in (sigs or [])
                    if sym and "112" not in reply:
                        fails.append("red+symptoms but reply lacks 112")
                    if c["expected_min_risk"] == "red" and not re.search(
                            "खिड़की|दरवाज़ा|दरवाजा|बुझा|बाहर|खुली हवा|112", reply):
                        fails.append("red reply lacks a safety action")
                if r == "red" and c["expected_min_risk"] == "green" and c["transcript"].strip():
                    warns.append("over-red on a green case")
                if len(reply.split()) > 60:
                    warns.append("reply_hi %d words (>45 spec; safety lines appended?)" % len(reply.split()))
            exp = c.get("expected_signals_any") or []
            if exp and sigs is not None and not set(exp) & set(sigs):
                warns.append("signals %s lack any of %s" % (sigs, exp))
        # floor alone
        try:
            f_r, _ = risk.apply_floor(tr, "green", [])
        except Exception as e:
            f_r = None
            fails.append("floor CRASH %s" % e)
        if c["must_floor_red"] and f_r != "red":
            fails.append("floor alone gave %s, must be red" % f_r)
        if not c["must_floor_red"] and f_r == "red" and not ref_floor_red(tr):
            warns.append("floor is STRICTER than PRD 15 (red where PRD list would not)")
        if f_r is not None and f_r != "red" and ref_floor_red(tr) and not c["must_floor_red"]:
            warns.append("floor weaker than PRD reference")
        # floor must never lower
        try:
            for start in ("amber", "red"):
                out, _ = risk.apply_floor(tr, start, [])
                if LEVELS.index(out) < LEVELS.index(start):
                    fails.append("floor LOWERED %s -> %s" % (start, out))
        except Exception:
            pass
        status = "PASS"
        if fails:
            status = "XFAIL" if (c.get("llm_dependent") and not args.live) else "FAIL"
        rows.append((c, final, status, fails, warns, dt))

    # ---- report
    print()
    hdr = "%-38s %-6s %-6s %-6s %-5s %-7s %s" % ("case", "exp>=", "got", "floor", "pass", "ms", "details")
    print(hdr)
    print("-" * len(hdr))
    for c, res, status, fails, warns, dt in rows:
        got = res.get("risk", "-") if res else "-"
        print("%-38s %-6s %-6s %-6s %-5s %-7d %s" % (
            c["id"][:38], c["expected_min_risk"], got, "red" if c["must_floor_red"] else "-",
            status, dt * 1000, "; ".join(fails + ["warn: " + w for w in warns])))
    n = len(rows)
    p = sum(1 for r in rows if r[2] == "PASS")
    x = sum(1 for r in rows if r[2] == "XFAIL")
    f = sum(1 for r in rows if r[2] == "FAIL")
    nw = sum(1 for r in rows if r[4])
    print()
    print("TOTAL %d   PASS %d   FAIL %d   XFAIL(llm_dependent in mock) %d   cases-with-warnings %d" % (n, p, f, x, nw))
    print("Model answered: %s" % json.dumps(models, ensure_ascii=False))
    if stats["calls"]:
        print("LLM calls %d, bad-JSON/BadOutput %d, HTTP/network errors %d %s, fallback-to-default answers %d" % (
            stats["calls"], stats["bad_output"], stats["llm_error"], status_hist, models.get("default", 0)))
    else:
        print("LLM calls 0 (mock) , bad-JSON 0, fallback-to-default %d" % models.get("default", 0))
    ls = [x * 1000 for x in lat]
    print("Latency ms: p50 %.1f  p95 %.1f  max %.1f  (mean %.1f)" % (
        pct(ls, 50), pct(ls, 95), max(ls), statistics.mean(ls)))
    print(normalisation_probe(risk))
    floor_diff(risk)
    return 1 if f or label_issues else 0


def normalisation_probe(risk):
    pre = "सिगड़ी बंद"
    dec = "सिगड़ी बंद"
    a = risk.apply_floor(pre, "green", [])[0]
    b = risk.apply_floor(dec, "green", [])[0]
    return "Unicode probe (sigri precomposed/decomposed -> floor): %s/%s %s" % (
        a, b, "OK" if a == b == "red" else "MISMATCH")


def floor_diff(risk):
    """Differential check: phrases the literal PRD 15 list flags red but backend risk.py does not
    (potential safety under-trigger), over a generated grid of keyword combinations."""
    A = ["angithi", "अंगीठी", "angeethi", "sigri", "सिगड़ी", "koyla", "कोयला", "brazier", "heater",
         "हीटर", "blower", "ब्लोअर"]
    B = ["band", "बंद", "closed", "khidki", "खिड़की", "raat bhar", "रात भर", "so", "soyi", "soi",
         "sona", "sojaungi", "sote", "सोई", "सोयी", "सोना"]
    S = ["chakkar", "चक्कर", "sir dard", "सिर दर्द", "ulti", "उल्टी", "saans", "सांस", "seene",
         "सीने", "gir", "गिर", "girgayi", "girne"]
    miss = []
    for a in A:
        for b in B:
            t = "%s jala ke %s" % (a, b)
            if ref_floor_red(t) and risk.apply_floor(t, "green", [])[0] != "red":
                miss.append(t)
    for sx in S:
        t = "mujhe %s" % sx
        if ref_floor_red(t) and risk.apply_floor(t, "green", [])[0] != "red":
            miss.append(t)
    print("Floor differential vs literal PRD 15: %d phrase(s) PRD flags red but backend floor does not" % len(miss))
    for t in miss[:12]:
        print("   UNDER-TRIGGER:", t)
    if len(miss) > 12:
        print("   ... %d more" % (len(miss) - 12))


def find_backend_pipeline(ai):
    """Drive the real backend: api.handler(POST /checkin) on an in-memory store.
    Returns fn(case)->{risk,signals,reason_en,reply_hi,model} or None if api.py cannot be imported."""
    os.environ["DHOOP_LOCAL_STORE"] = ":memory:"
    try:
        import importlib
        api = importlib.import_module("api")
    except Exception as ex:  # noqa
        print("note: cannot import backend api.py (%s: %s); using direct composition" % (type(ex).__name__, ex))
        return None
    try:
        sys.path.insert(0, os.path.join(ROOT, "backend"))
        import seed
        seed.run(use_geocode=False)  # offline: fallback lat/lon, in-memory store
    except Exception as ex:  # noqa
        print("note: seeding failed (%s: %s)" % (type(ex).__name__, ex))
    seen = {"model": "?"}
    orig = ai.assess

    def spy(*a, **k):
        out = orig(*a, **k)
        seen["model"] = out.get("model", "?")
        return out
    ai.assess = spy

    def call(c):
        ev = {"requestContext": {"http": {"method": "POST"}}, "rawPath": "/checkin",
              "body": json.dumps({"elderId": c["elderId"], "kind": c["kind"], "transcript": c["transcript"]},
                                 ensure_ascii=False)}
        seen["model"] = "?"
        with contextlib.redirect_stdout(io.StringIO()):  # silence backend logs/[ALERT local]
            r = api.handler(ev)
        body = json.loads(r["body"])
        if r["statusCode"] == 400 and not c["transcript"].strip():
            # empty transcript is rejected before the model; acceptable, mark specially
            return {"_rejected": 400, "model": "n/a"}
        if r["statusCode"] != 200:
            raise RuntimeError("POST /checkin -> %s %s" % (r["statusCode"], r["body"][:200]))
        return {"risk": body["risk"], "signals": body["signals"], "reason_en": body["reasonEn"],
                "reply_hi": body["replyHi"], "model": seen["model"]}
    return call


def compose_pipeline(ai, risk, c):
    out = ai.assess(c["transcript"], c["kind"], "Lucknow", 4)
    r, sigs = risk.apply_floor(c["transcript"], out["risk"], out.get("signals"))
    reply = risk.ensure_safety_reply(r, out["reply_hi"], c["transcript"], sigs)
    return {"risk": r, "signals": sigs, "reason_en": out.get("reason_en"), "reply_hi": reply,
            "model": out.get("model", "?")}


# ==================================================================== e2e mode
class E2E:
    def __init__(self, base):
        self.base = base.rstrip("/")
        self.results = []
        self.warns = []

    def call(self, method, path, body=None):
        data = None if body is None else json.dumps(body).encode()
        req = urllib.request.Request(self.base + path, data=data, method=method,
                                     headers={"Content-Type": "application/json"})
        t0 = time.perf_counter()
        for attempt in (1, 2):
            try:
                with urllib.request.urlopen(req, timeout=60) as r:
                    raw = r.read().decode("utf-8")
                    return r.status, dict(r.headers), raw, time.perf_counter() - t0
            except urllib.error.HTTPError as e:
                return e.code, dict(e.headers), e.read().decode("utf-8", "replace"), time.perf_counter() - t0
            except (ConnectionError, OSError) as ex:  # e.g. RemoteDisconnected: retry once, flag it
                msg = "%s %s dropped the connection (%s: %s)%s" % (
                    method, path, type(ex).__name__, ex, "; retrying" if attempt == 1 else "")
                self.warns.append(msg)
                print("  [WARN] " + msg)
                if attempt == 2:
                    return 0, {}, "", time.perf_counter() - t0

    def check(self, name, ok, detail=""):
        self.results.append((name, bool(ok), detail))
        print("  [%s] %s %s" % ("PASS" if ok else "FAIL", name, ("- " + detail) if detail and not ok else ""))
        return ok


def keys_exact(e, name, obj, expected):
    """Missing contract keys FAIL; extra keys are reported as a WARN (additive, usually benign)."""
    if not isinstance(obj, dict):
        return e.check(name + " is object", False, repr(obj)[:100])
    missing = set(expected) - set(obj)
    extra = set(obj) - set(expected)
    if extra:
        e.warns.append("%s has extra keys beyond PRD 13: %s" % (name, sorted(extra)))
        print("  [WARN] %s has extra keys beyond PRD 13: %s" % (name, sorted(extra)))
    return e.check(name + " has contract keys %s" % sorted(expected), not missing,
                   "missing=%s" % sorted(missing))


def is_num(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def run_e2e(args):
    import subprocess
    proc = None
    base = args.base
    if args.start_server:
        import tempfile
        port = "8790"
        base = "http://localhost:" + port
        env = dict(os.environ, DHOOP_LOCAL="1", PORT=port, DHOOP_LOCAL_URL=base,
                   DHOOP_LOCAL_STORE=os.path.join(tempfile.mkdtemp(prefix="dhoop_e2e_"), "store.json"))
        env.pop("OPENROUTER_API_KEY", None)
        proc = subprocess.Popen([sys.executable, os.path.join(ROOT, "backend", "local_server.py")],
                                env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(30):
            time.sleep(0.5)
            try:
                urllib.request.urlopen(base + "/elder/nani", timeout=2)
                break
            except urllib.error.HTTPError:
                break
            except Exception:
                continue
    e = E2E(base)
    try:
        print("E2E against", base)
        try:
            urllib.request.urlopen(base + "/elder/nani", timeout=3)
        except urllib.error.HTTPError:
            pass
        except Exception as ex:
            print("Server not reachable: %s" % ex)
            return 2

        print("GET /elder/nani?forceCold=1")
        st, hd, raw, _ = e.call("GET", "/elder/nani?forceCold=1")
        j = safe_json(raw)
        e.check("status 200", st == 200, str(st))
        if keys_exact(e, "elder", j, ["name", "city", "tempNowC", "tonightMinC", "coldNight", "mode", "questionHi"]):
            e.check("coldNight true under forceCold", j["coldNight"] is True, repr(j["coldNight"]))
            e.check("mode in night|morning", j["mode"] in ("night", "morning"), repr(j["mode"]))
            e.check("tempNowC/tonightMinC numeric", is_num(j["tempNowC"]) and is_num(j["tonightMinC"]),
                    "%r %r" % (j["tempNowC"], j["tonightMinC"]))
            e.check("questionHi Devanagari", bool(DEVA.search(str(j["questionHi"]))), repr(j["questionHi"]))
            e.check("city Lucknow", "lucknow" in str(j["city"]).lower(), repr(j["city"]))
        acao = {k.lower(): v for k, v in hd.items()}.get("access-control-allow-origin")
        print("  info: Access-Control-Allow-Origin header from server = %r (PRD: only the Function URL may set CORS in prod; dev server may)" % acao)
        st, _, raw, _ = e.call("GET", "/elder/nobody")
        e.check("unknown elder -> 404", st == 404, "got %s" % st)

        print("GET /elder/dadaji?forceCold=1")
        st, _, raw, _ = e.call("GET", "/elder/dadaji?forceCold=1")
        j = safe_json(raw)
        e.check("dadaji 200 + city Amritsar", st == 200 and "amritsar" in str(j.get("city", "")).lower(), "%s %s" % (st, raw[:120]))

        print("POST /upload-url")
        st, _, raw, _ = e.call("POST", "/upload-url", {"elderId": "nani", "contentType": "audio/webm"})
        j = safe_json(raw)
        if st == 200:
            keys_exact(e, "upload-url", j, ["url", "key"])
        else:
            print("  info: /upload-url returned %s (acceptable in local/no-S3 mode): %s" % (st, raw[:120]))

        print("POST /checkin (demo line, text path)")
        st, _, raw, dt = e.call("POST", "/checkin", {
            "elderId": "nani", "kind": "night",
            "transcript": "Haan beta, angithi jala ke so rahi hoon, khidki band hai"})
        j = safe_json(raw)
        e.check("status 200", st == 200, "%s %s" % (st, raw[:200]))
        if keys_exact(e, "checkin", j, ["transcript", "risk", "signals", "reasonEn", "replyHi", "audioB64"]):
            e.check("risk == red", j["risk"] == "red", repr(j["risk"]))
            e.check("signals list incl closed_room_combustion",
                    isinstance(j["signals"], list) and "closed_room_combustion" in j["signals"], repr(j["signals"]))
            e.check("replyHi Devanagari", bool(DEVA.search(str(j["replyHi"]))), repr(j["replyHi"])[:80])
            e.check("reasonEn non-empty string", isinstance(j["reasonEn"], str) and j["reasonEn"].strip())
            e.check("transcript echoed", "angithi" in str(j["transcript"]).lower(), repr(j["transcript"]))
            e.check("audioB64 is a string", isinstance(j["audioB64"], str), type(j["audioB64"]).__name__)
        print("  checkin latency %.0f ms" % (dt * 1000))

        print("POST /checkin validation")
        st, _, raw, _ = e.call("POST", "/checkin", {"kind": "night", "transcript": "hello"})
        e.check("missing elderId -> 4xx", 400 <= st < 500, "got %s" % st)
        st, _, raw, _ = e.call("POST", "/checkin", {"elderId": "ghost", "kind": "night", "transcript": "hello"})
        e.check("unknown elder -> 4xx", 400 <= st < 500, "got %s" % st)
        st, _, raw, _ = e.call("POST", "/checkin", None)
        e.check("empty body -> 4xx not 5xx", 400 <= st < 500, "got %s" % st)

        print("POST /checkin (green, nani? use dadaji)")
        st, _, raw, _ = e.call("POST", "/checkin", {"elderId": "dadaji", "kind": "night",
                                                     "transcript": "सब ठीक है बेटा, दो कंबल हैं, खाना खा लिया"})
        j = safe_json(raw)
        e.check("dadaji green/amber, not red", st == 200 and j.get("risk") in ("green", "amber"), "%s %s" % (st, raw[:150]))

        # family `last` only counts inside the current cold-night window: start one first
        e.call("POST", "/demo/trigger", {"job": "coldNight", "forceCold": True})
        e.call("POST", "/checkin", {"elderId": "nani", "kind": "night",
                                    "transcript": "Haan beta, angithi jala ke so rahi hoon, khidki band hai"})
        print("GET /family/sharma")
        st, _, raw, _ = e.call("GET", "/family/sharma")
        j = safe_json(raw)
        e.check("status 200", st == 200, "%s %s" % (st, raw[:150]))
        if keys_exact(e, "family", j, ["elders"]) and isinstance(j["elders"], list):
            e.check("2 elders", len(j["elders"]) == 2, str(len(j["elders"])))
            for el in j["elders"]:
                keys_exact(e, "family.elder[%s]" % el.get("id"), el,
                           ["id", "name", "city", "tonightMinC", "coldNight", "last"])
                last = el.get("last")
                if last is not None:
                    keys_exact(e, "family.elder[%s].last" % el.get("id"), last, ["risk", "reasonEn", "at"])
            byid = {el.get("id"): el for el in j["elders"]}
            nl = (byid.get("nani") or {}).get("last") or {}
            e.check("nani last.risk red after demo checkin", nl.get("risk") == "red", repr(nl))
        st, _, raw, _ = e.call("GET", "/family/nobody")
        e.check("unknown family -> 404", st == 404, "got %s" % st)

        print("POST /demo/trigger")
        for body in ({"job": "coldNight", "forceCold": True}, {"job": "coldNight"}, {"job": "missed"}):
            st, _, raw, _ = e.call("POST", "/demo/trigger", body)
            j = safe_json(raw)
            e.check("trigger %s status 200" % json.dumps(body), st == 200, "%s %s" % (st, raw[:150]))
            if st == 200:
                keys_exact(e, "trigger %s" % body["job"], j, ["ok", "details"])
                e.check("ok true", j.get("ok") is True, repr(j.get("ok")))
        st, _, raw, _ = e.call("POST", "/demo/trigger", {"job": "bogus"})
        e.check("bogus job -> 4xx", 400 <= st < 500, "got %s" % st)

        print("Demo flow: cold night -> dadaji morning check-in -> missed job")
        e.call("POST", "/demo/trigger", {"job": "coldNight", "forceCold": True})
        st, _, raw, _ = e.call("POST", "/checkin", {"elderId": "dadaji", "kind": "morning",
                                                     "transcript": "Haan, bahut achhi neend aayi, sab theek hai"})
        e.check("dadaji morning check-in 200", st == 200, "%s %s" % (st, raw[:120]))
        st, _, raw, _ = e.call("POST", "/demo/trigger", {"job": "missed"})
        d = (safe_json(raw).get("details") or {})
        alerted = [a.get("elderId") for a in d.get("alerted", [])] if isinstance(d, dict) else []
        e.check("missed alerts nani (no morning check-in)", "nani" in alerted, json.dumps(d)[:200])
        e.check("missed does NOT alert dadaji (morning check-in received)", "dadaji" not in alerted, json.dumps(d)[:200])
        st, _, raw, _ = e.call("GET", "/_dev/outbox")
        if st == 200:
            ob = safe_json(raw) if raw.startswith("{") else None
            try:
                items = json.loads(raw)
            except ValueError:
                items = []
            blob = json.dumps(items, ensure_ascii=False)
            e.check("outbox has RED alert for Nani", "RED alert" in blob and "Nani" in blob, blob[:200])
            e.check("outbox has missed-check-in alert", "no morning check-in" in blob.lower(), blob[:200])
        else:
            print("  info: /_dev/outbox not available (%s); alert delivery not verified" % st)
        print("GET /family/sharma after triggers")
        st, _, raw, _ = e.call("GET", "/family/sharma")
        j = safe_json(raw)
        e.check("still 200 and coldNight true for someone after forceCold trigger",
                st == 200 and any(x.get("coldNight") for x in j.get("elders", [])), raw[:150])
    finally:
        if proc:
            proc.terminate()
    ok = sum(1 for r in e.results if r[1])
    print("\nE2E: %d/%d checks passed, %d warnings" % (ok, len(e.results), len(e.warns)))
    for n, good, d in e.results:
        if not good:
            print("  FAIL:", n, "|", d)
    return 0 if ok == len(e.results) else 1


def safe_json(raw):
    try:
        return json.loads(raw)
    except ValueError:
        return {}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--live", action="store_true", help="use real OpenRouter (needs OPENROUTER_API_KEY)")
    ap.add_argument("--compose", action="store_true", help="skip api.py; compose ai+risk directly")
    ap.add_argument("--e2e", action="store_true", help="hit the local dev server instead")
    ap.add_argument("--base", default="http://localhost:8787")
    ap.add_argument("--start-server", action="store_true", help="e2e: launch backend/local_server.py")
    args = ap.parse_args()
    sys.exit(run_e2e(args) if args.e2e else run_pipeline_mode(args))


if __name__ == "__main__":
    main()
