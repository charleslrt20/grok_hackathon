"""Local server for the bridge map + Grok assistant. Python standard library only.

    python map/server.py            -> open http://localhost:8000

- Serves the map (map/) and the data/report files (data/) from the repo. Nothing else is served:
  hidden files such as .env are refused.
- POST /api/ask sends a question to Grok (xAI API) together with the current bridge data.
  The API key is read from .env (XAI_API_KEY) on this machine and never sent to the browser.
- Optional in .env:  XAI_MODEL=grok-4.7   (any model listed in console.x.ai)
"""
import json
import os
import posixpath
import re
import urllib.error
import urllib.parse
import urllib.request
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STATUS = ROOT / "map" / "data" / "bridge_status.json"
PORT = int(os.environ.get("PORT", "8000"))
ALLOWED_PREFIXES = ("/map/", "/data/")
XAI_URL = "https://api.x.ai/v1/chat/completions"


def load_env():
    env = {}
    p = ROOT / ".env"
    if p.exists():
        for line in p.read_text(encoding="utf-8-sig").splitlines():
            k, sep, v = line.strip().partition("=")
            if sep and not k.startswith("#"):
                env[k.strip()] = v.strip().strip('"').strip("'")
    return env


ENV = load_env()
API_KEY = os.environ.get("XAI_API_KEY") or ENV.get("XAI_API_KEY")
MODEL = os.environ.get("XAI_MODEL") or ENV.get("XAI_MODEL") or "grok-4.7"

SYSTEM_PROMPT = """You are the assistant inside a Massachusetts bridge-condition map used by MassDOT district engineers and town officials.
Answer ONLY from the bridge data provided in this conversation. Never invent bridges, numbers, dates or defects.
Rules:
- Cite evidence for every claim: the bridge report ID (e.g. "A-13-020 / BIN 0FM") and the field (e.g. "NBI Item 59 = 4", "next_due 2026-07-07", "work order WO-B-002560").
- Say which data is SIMULATED (work orders, crews) versus real/derived (NBI condition, ratings, inspection dates, cost estimates) when it matters.
- NBI dates come from the 2025 federal snapshot and can be out of date; say so when you discuss overdue inspections.
- You advise; a licensed engineer decides. Do not state that a bridge is safe or unsafe.
- The detailed table covers the 200 hackathon bridges only. "statewide" in the summary gives totals for all 5,311 Massachusetts NBI bridges (condition by county and owner); use it for statewide questions and say the detail is limited to the 200.
- Be concise and practical: short paragraphs or bullets, plain language.
Return a JSON object only, no other text: {"answer": "<markdown answer>", "bridge_ids": ["<structure id from the data>", ...]}
"bridge_ids" lists the bridges your answer is about (the "id" field), most important first, at most 25; use [] if none."""


def compact_table(bridges):
    cols = ["id", "report_id", "town", "owner", "carries", "crosses", "condition", "lowest_rating", "status", "watch",
            "years_poor", "recovered", "last_inspection", "next_due", "months_to_due", "fracture_critical", "underwater",
            "open_wo_count", "open_wo_hours", "open_emergency", "winter_deferred", "oldest_open_days", "adt", "detour_km",
            "est_improvement_cost_usd", "scour", "historic_flag", "low_clearance"]
    lines = ["|".join(cols)]
    for b in bridges:
        lines.append("|".join("" if b.get(c) is None else str(b.get(c)) for c in cols))
    return "\n".join(lines)


def ask_grok(question, bridge_id=None):
    data = json.loads(STATUS.read_text(encoding="utf-8"))  # re-read every time, so answers follow the live file
    summary = {k: v for k, v in data["summary"].items() if k != "crews"}
    context = [f"Network summary (as of {summary['as_of']}):\n{json.dumps(summary)}",
               f"Crews (SIMULATED):\n{json.dumps(data['summary']['crews'])}",
               "All bridges (one per line, '|' separated):\n" + compact_table(data["bridges"])]
    if bridge_id:
        b = next((x for x in data["bridges"] if x["id"] == bridge_id), None)
        if b:
            context.append("Selected bridge, full record (history rows are [year, deck, superstructure, substructure, "
                           "channel, culvert, lowest]):\n" + json.dumps(b))
    body = {"model": MODEL, "temperature": 0.2,
            "messages": [{"role": "system", "content": SYSTEM_PROMPT},
                         {"role": "user", "content": "\n\n".join(context) + f"\n\nQuestion: {question}"}]}
    req = urllib.request.Request(XAI_URL, data=json.dumps(body).encode(),
                                 headers={"Authorization": f"Bearer {API_KEY}", "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=180) as r:
        out = json.load(r)
    text = out["choices"][0]["message"]["content"].strip()
    m = re.search(r"\{.*\}", text, re.S)
    try:
        parsed = json.loads(m.group(0)) if m else {}
    except json.JSONDecodeError:
        parsed = {}
    ids = {x["id"] for x in data["bridges"]}
    return {"answer": parsed.get("answer") or text,
            "bridge_ids": [i for i in parsed.get("bridge_ids", []) if i in ids],
            "model": out.get("model", MODEL)}


class Handler(SimpleHTTPRequestHandler):
    def _json(self, code, payload):
        body = json.dumps(payload).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _allowed(self, path):
        raw = urllib.parse.unquote(path.split("?")[0].split("#")[0])
        if "\\" in raw or any(part.startswith(".") for part in raw.split("/") if part):
            return False  # never serve .env, .git, ../ tricks
        norm = posixpath.normpath(raw) + ("/" if raw.endswith("/") else "")
        return norm.startswith(ALLOWED_PREFIXES)

    def do_GET(self):
        if self.path in ("/", "/map"):
            self.send_response(302)
            self.send_header("Location", "/map/")
            self.end_headers()
            return
        if self.path.startswith("/api/health"):
            return self._json(200, {"grok": bool(API_KEY), "model": MODEL})
        if not self._allowed(self.path):
            return self.send_error(404)
        return super().do_GET()

    def do_HEAD(self):
        if not self._allowed(self.path):
            return self.send_error(404)
        return super().do_HEAD()

    def do_POST(self):
        if not self.path.startswith("/api/ask"):
            return self.send_error(404)
        if not API_KEY:
            return self._json(503, {"error": "No XAI_API_KEY found in .env on this machine."})
        try:
            n = int(self.headers.get("Content-Length", "0"))
            req = json.loads(self.rfile.read(n) or b"{}")
            question = str(req.get("question", "")).strip()[:2000]
            if not question:
                return self._json(400, {"error": "Empty question."})
            return self._json(200, ask_grok(question, req.get("bridge_id")))
        except urllib.error.HTTPError as e:
            return self._json(502, {"error": f"Grok API error {e.code}: {e.read()[:300].decode(errors='replace')}"})
        except Exception as e:  # keep the server up during a demo
            return self._json(500, {"error": f"{type(e).__name__}: {e}"})

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")  # always serve the freshest data file
        super().end_headers()


if __name__ == "__main__":
    print(f"Bridge map: http://localhost:{PORT}/map/   (Grok: {'on, model ' + MODEL if API_KEY else 'off - no XAI_API_KEY in .env'})")
    ThreadingHTTPServer(("127.0.0.1", PORT), partial(Handler, directory=str(ROOT))).serve_forever()
