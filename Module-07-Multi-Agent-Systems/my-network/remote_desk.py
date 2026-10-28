"""
remote_desk.py - The CrewAI recruiter agent behind an A2A server.
"""
import argparse
import json
import sys
import time
import uuid
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

# Tell Python to look one folder up for the 'shared' module
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "shared"))

import setup_env
from meter import Meter
from crewai import Agent, Crew, Process, Task

CARD_PATH = "/.well-known/agent-card.json"

# ─── 1 · THE BUSINESS CARD ───────────────────────────────────────────────────
def agent_card(base_url: str) -> dict:
    return {
        "name": "Recruiter Desk",
        "description": "Reviews a candidate's CV against a job ad to find missing must-haves.",
        "version": "1.0.0",
        "provider": {"organization": "HR Team", "url": "https://hr.example"},
        "supportedInterfaces": [
            {"url": base_url, "protocolBinding": "JSONRPC", "protocolVersion": "1.0"},
        ],
        "capabilities": {"streaming": False, "pushNotifications": False},
        "defaultInputModes": ["text/plain"],
        "defaultOutputModes": ["text/plain"],
        "skills": [
            {
                "id": "recruiter",
                "name": "CV Screening",
                "description": "Send the job ad and CV as text. Get back lines starting with MISSING: or OK:.",
                "tags": ["recruiting", "cv-review"],
                "examples": ["Job Ad: ... \nCV: ..."],
            }
        ],
    }

# ─── 2 · THE CREWAI AGENT ────────────────────────────────────────────────────
def cv_review(text: str, meter: Meter) -> str:
    reviewer = Agent(
        role="Senior Technical Recruiter",
        goal="Screen CVs strictly against job requirements. Find missing must-have skills.",
        backstory="You are a ruthless but fair recruiter. You only care about the explicit requirements in the job ad.",
        llm=setup_env.crew_llm(),
        verbose=False,
        max_iter=2,
    )
    review = Task(
        description=(
            "Review this application (Job Ad and Candidate CV):\n\n{text}\n\n"
            "Compare the CV to the job ad. If a 'must-have' skill is missing, report it starting with MISSING:. "
            "If none are missing, reply exactly: OK: All requirements met."
        ),
        expected_output="Lines starting with MISSING: or OK:.",
        agent=reviewer,
    )
    result = Crew(agents=[reviewer], tasks=[review], process=Process.sequential,
                  verbose=False, tracing=False).kickoff(inputs={"text": text})
    meter.record_crew(result)
    return result.raw.strip()

# ─── 3 · A2A SERVER LOGIC ────────────────────────────────────────────────────
def as_a2a_task(answer: str, context_id: str) -> dict:
    return {
        "task": {
            "id": str(uuid.uuid4()),
            "contextId": context_id,
            "status": {
                "state": "TASK_STATE_COMPLETED",
                "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            },
            "artifacts": [
                {
                    "artifactId": str(uuid.uuid4()),
                    "name": "cv-screening",
                    "parts": [{"text": answer}],
                }
            ],
        }
    }

def rpc_error(req_id, code: int, message: str) -> dict:
    return {"jsonrpc": "2.0", "id": req_id, "error": {"code": code, "message": message}}

class RecruiterDesk(BaseHTTPRequestHandler):
    def _send_json(self, status: int, body: dict) -> None:
        data = json.dumps(body, indent=2).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _base_url(self) -> str:
        return f"http://{self.headers.get('Host', f'127.0.0.1:{self.server.server_port}')}/"

    def do_GET(self):
        if self.path.split("?")[0] == CARD_PATH:
            self._send_json(200, agent_card(self._base_url()))
        else:
            self._send_json(404, {"error": f"Nothing here. The business card is at {CARD_PATH}"})

    def do_POST(self):
        raw = self.rfile.read(int(self.headers.get("Content-Length", 0) or 0))
        try:
            call = json.loads(raw or b"null")
        except json.JSONDecodeError:
            return self._send_json(200, rpc_error(None, -32700, "Invalid JSON payload"))

        if not isinstance(call, dict) or call.get("jsonrpc") != "2.0" or "method" not in call:
            return self._send_json(200, rpc_error(None, -32600, "Request payload validation error"))
        req_id = call.get("id")

        if call["method"] != "SendMessage":
            return self._send_json(200, rpc_error(req_id, -32601, f"Method not found: {call['method']}"))

        message = (call.get("params") or {}).get("message") or {}
        text = "\n".join(p["text"] for p in message.get("parts", []) if isinstance(p, dict) and "text" in p)
        if not text.strip():
            return self._send_json(200, rpc_error(req_id, -32602, "Invalid parameters: no text part"))

        print(f"📞 incoming call · SendMessage · {len(text)} characters", flush=True)
        meter = Meter()
        try:
            answer = cv_review(text, meter)
        except Exception as exc:
            print(f"💥 {exc}", flush=True)
            return self._send_json(200, rpc_error(req_id, -32603, "Internal error"))

        context_id = message.get("contextId") or str(uuid.uuid4())
        self._send_json(200, {"jsonrpc": "2.0", "id": req_id, "result": as_a2a_task(answer, context_id)})
        cost = meter.dollars(setup_env.MODEL)
        print(f"✅ replied TASK_STATE_COMPLETED · ${cost or 0:.5f}", flush=True)

    def log_message(self, *args):
        pass

def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=9999)
    args = parser.parse_args()

    try:
        server = HTTPServer((args.host, args.port), RecruiterDesk)
    except OSError:
        print(f"❌ Port {args.port} is busy.")
        return 1

    print(f"📞 Recruiter Desk is open on http://{args.host}:{args.port}")
    server.serve_forever()
    return 0

if __name__ == "__main__":
    raise SystemExit(main())