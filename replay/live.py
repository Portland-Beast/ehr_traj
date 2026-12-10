"""Serve the pixel ward and its real MCP event journal on this computer."""
import argparse
import io
import json
import os
import re
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import parse_qs, urlsplit
from zipfile import ZipFile, ZIP_DEFLATED

from ehr_mcp.history_sources import TIME_POLICIES
from ehr_mcp.live_store import Store
from ehr_mcp.live_session import CONDITIONS, control_status, exploration_items
from replay.build_real import OUTPUT, ROOT
from replay import checkpoint_api

ASSETS = Path(__file__).resolve().parent
FILES = {"index.html", "room.js", "closeup.js", "icons.js", "style.css", "live.js", "live.css", "demo.js"}
MIME = {".html": "text/html", ".css": "text/css", ".js": "text/javascript"}
RUN_PATH = re.compile(r"/api/runs/([0-9a-f]{32})(?:/(events|stream))?")
RUN_ACTION = re.compile(r"/api/runs/([0-9a-f]{32})/(save|discard)")


def catalogue():
    if not OUTPUT.is_file():
        return []
    prefix = "window.EHR_REAL_REPLAYS = "
    data = OUTPUT.read_text(encoding="utf-8").strip()
    if not data.startswith(prefix) or not data.endswith(";"):
        raise ValueError("请重新生成本地真实病例索引。")
    pack = json.loads(data[len(prefix):-1])
    if pack.get("version") != 1 or not isinstance(pack.get("cases"), list):
        raise ValueError("请重新生成本地真实病例索引。")
    original = [{"id": case["id"], "pathway": case["pathway"], "control_status": control_status(case["id"]),
                 "control_policies": [policy for policy in TIME_POLICIES if control_status(case["id"], policy) == "matched"],
                 "exploratory": False} for case in pack["cases"]]
    extra = [{"id": case['candidate_id'], "pathway": case['entry'], "control_status": "review_missing",
              "exploratory": True, "original_case": case.get('original_case')}
             for case in exploration_items()]
    return extra + original


def reassessment():
    """Expose review aliases and coverage, never patient keys or full EHR text."""
    folder = ROOT / "local_work/pe-reassessment"
    summary = json.loads((folder / "summary.json").read_text())
    candidates = json.loads((folder / "candidates.json").read_text())
    fields = ("candidate_id", "pathway", "status", "projection_valid", "current_original_notes",
              "triage_rows", "visible_triage_rows", "historical_code_leads", "prior_vte_screen",
              "exact_order_candidates", "gaps")
    rows = [{key: row.get(key) for key in fields} for row in candidates]
    for row, candidate in zip(rows, candidates):
        if "arrival_assumption_visible" in candidate:
            row["arrival_assumption_visible"] = candidate["arrival_assumption_visible"]
    rows.sort(key=lambda r: (bool(r["projection_valid"]), r["status"] == "decision_review_required",
              bool(r["current_original_notes"]), bool(r["visible_triage_rows"]),
              "未知" not in (r["prior_vte_screen"] or ""), r["current_original_notes"] or 0), reverse=True)
    roster = catalogue()
    return {"summary": summary, "candidates": rows,
            "updated_at": (folder / "summary.json").stat().st_mtime,
            "live_cases": len(roster),
            "original_cases": sum(not c['exploratory'] for c in roster),
            "exploration_cases": sum(c['exploratory'] for c in roster)}


def connection_config(run, journal_path, user_agent=""):
    command = str(ROOT / ".venv" / "bin" / "python")
    args = [str(ROOT / "ehr_mcp" / "live_stdio.py"), "--run-id", run["id"], "--db", str(journal_path)]
    distro = os.environ.get("WSL_DISTRO_NAME")
    if distro and "Windows" in user_agent:
        args = ["-d", distro, "--", command, *args]
        command = "wsl.exe"
    return {"mcpServers": {"pixel-hospital": {"command": command, "args": args}}}


def skill_archive():
    out = io.BytesIO()
    with ZipFile(out, "w", ZIP_DEFLATED) as archive:
        archive.write(ASSETS / "pixel-hospital" / "SKILL.md", "pixel-hospital/SKILL.md")
        archive.write(ROOT / "guidance/ng158.json", "pixel-hospital/ng158.json")
    return out.getvalue()


class Handler(BaseHTTPRequestHandler):
    server_version = "PixelHospital/1"

    def log_message(self, *args):
        pass  # Paths and event payloads stay out of access logs.

    def send_bytes(self, status, content, media, filename=None):
        self.send_response(status)
        self.send_header("Content-Type", media)
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Content-Security-Policy", "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
        if filename:
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        self.end_headers()
        self.wfile.write(content)

    def send_json(self, status, data):
        self.send_bytes(status, json.dumps(data, ensure_ascii=False).encode(), "application/json; charset=utf-8")

    def local_request(self):
        port = self.server.server_port
        allowed = {f"{name}:{port}" for name in ("localhost", "127.0.0.1")}
        if port == 80:
            allowed.update(("localhost", "127.0.0.1"))
        host = self.headers.get("Host", "")
        origin = self.headers.get("Origin")
        landing = (self.command == "GET" and urlsplit(self.path).path in ("/", "/index.html", "/replay/index.html")
                   and self.headers.get("Sec-Fetch-Mode") == "navigate")
        return (host.lower() in allowed and (origin is None or origin.lower() == "http://" + host.lower())
                and (landing or self.headers.get("Sec-Fetch-Site") != "cross-site"))

    def locate_run(self, run_id):
        try:
            return dict(self.server.store.get_run(run_id), saved=False), self.server.store
        except KeyError:
            run = self.server.replays.get_run(run_id)
            if run["status"] != "completed":
                raise KeyError("unknown run")
            return dict(run, saved=True), self.server.replays

    def finish_run(self, run_id, action):
        try:
            if action == "save":
                run = self.server.store.archive_completed(run_id, self.server.replays)
                return self.send_json(200, {"run": dict(run, saved=True)})
            self.server.store.discard_finished(run_id)
            return self.send_json(200, {"discarded": True})
        except KeyError:
            if action == "discard":
                try:
                    self.server.replays.get_run(run_id)
                except KeyError:
                    return self.send_json(200, {"discarded": True})
                return self.send_json(409, {"error": "这场评测已保存到回放。"})
            return self.send_json(404, {"error": "临时评测已不存在。"})
        except ValueError:
            return self.send_json(409, {"error": "请等评测结束后再处理。"})

    def do_POST(self):
        if not self.local_request():
            return self.send_json(403, {"error": "仅支持本机同源操作。"})
        path = urlsplit(self.path).path
        action = RUN_ACTION.fullmatch(path)
        if action:
            return self.finish_run(*action.groups())
        if path != "/api/runs":
            return self.send_json(404, {"error": "未知接口。"})
        if self.headers.get_content_type() != "application/json":
            return self.send_json(415, {"error": "需要 JSON 格式。"})
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 4096:
                raise ValueError()
            data = json.loads(self.rfile.read(length))
            cases = catalogue()
            if not isinstance(data, dict):
                raise ValueError()
            selected = next((case for case in cases if case["id"] == data.get("case_id")), None)
            condition, time_policy = data.get("condition"), data.get("time_policy", "strict")
            if selected is None or condition not in CONDITIONS or time_policy not in TIME_POLICIES:
                raise ValueError()
            if condition == "matched_irrelevant" and time_policy not in selected.get("control_policies", []):
                return self.send_json(409, {"error": "这次就诊尚无通过核验的同患者等长无关病史。",
                                            "control_status": selected["control_status"]})
        except (ValueError, TypeError, KeyError):
            return self.send_json(400, {"error": "请选择本机已核验的就诊及病史条件。"})
        run = self.server.store.create_run(selected["id"], condition, time_policy)
        self.send_json(201, {"run": dict(run, saved=False), "config": connection_config(
            run, self.server.store.db_path, self.headers.get("User-Agent", ""))})

    def do_GET(self):
        if not self.local_request():
            return self.send_json(403, {"error": "仅支持本机同源访问。"})
        url = urlsplit(self.path)
        path = url.path
        try:
            if path == "/api/demo":
                return self.send_json(200, checkpoint_api.summary())
            if path == "/api/demo/events":
                return self.send_json(200, checkpoint_api.events())
            if path.startswith("/api/demo/case/"):
                return self.send_json(200, checkpoint_api.case_replay(path.removeprefix("/api/demo/case/")))
            if path.startswith("/api/demo/trajectory/"):
                return self.send_json(200, checkpoint_api.trajectory(path.removeprefix("/api/demo/trajectory/")))
            if path == "/api/demo/record":
                params=parse_qs(url.query)
                if set(params)!={"case","source_ref"} or any(len(v)!=1 for v in params.values()):
                    return self.send_json(400, {"error":"请指定唯一病例和来源记录。"})
                return self.send_json(200, checkpoint_api.record(params['case'][0],params['source_ref'][0]))
            if path == "/api/cases":
                return self.send_json(200, {"cases": catalogue()})
            if path == "/api/reassessment":
                return self.send_json(200, reassessment())
            if path == "/api/skill.zip":
                return self.send_bytes(200, skill_archive(), "application/zip", "pixel-hospital.zip")
            if path == "/api/runs":
                runs = [dict(run, saved=True) for run in self.server.replays.list_runs() if run["status"] == "completed"]
                return self.send_json(200, {"runs": runs})
            match = RUN_PATH.fullmatch(path)
            if match:
                run_id, action = match.groups()
                run, store = self.locate_run(run_id)
                if action is None:
                    detail = {"run": run}
                    if run["status"] == "waiting" and not run["saved"]:
                        detail["config"] = connection_config(run, store.db_path, self.headers.get("User-Agent", ""))
                    return self.send_json(200, detail)
                query = parse_qs(url.query).get("after", ["0"])[0]
                cursors = [query, self.headers.get("Last-Event-ID", "0")]
                if any(not re.fullmatch(r"[0-9]{1,18}", v) for v in cursors):
                    return self.send_json(400, {"error": "无效的事件序号。"})
                after = max(map(int, cursors))
                if action == "stream":
                    return self.stream(run_id, after)
                return self.send_json(200, {"events": store.events(run_id, after)})
            name = path.removeprefix("/replay/") if path.startswith("/replay/") else path.removeprefix("/")
            if not name or path == "/replay":
                name = "index.html"
            if name not in FILES:
                return self.send_json(404, {"error": "资源不存在。"})
            target = ASSETS / name
            self.send_bytes(200, target.read_bytes(), MIME[target.suffix] + "; charset=utf-8")
        except (FileNotFoundError, KeyError):
            self.send_json(404, {"error": "未找到本机资源。"})
        except (ValueError, TypeError):
            self.send_json(422, {"error": "本机病例索引需要重新生成。"})
        except (BrokenPipeError, ConnectionResetError):
            return

    def stream(self, run_id, cursor):
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Accel-Buffering", "no")
        self.end_headers()
        self.wfile.write(b"retry: 1000\n: connected\n\n")
        self.wfile.flush()
        heartbeat = time.monotonic()
        while True:
            # Read the state first: a terminal status and its final events are one transaction.
            try:
                run, store = self.locate_run(run_id)
                terminal = run["status"] in ("completed", "interrupted")
                events = store.events(run_id, cursor)
            except KeyError:
                return
            for event in events:
                cursor = event["seq"]
                data = json.dumps(event, ensure_ascii=False, separators=(",", ":"))
                self.wfile.write(f"id: {cursor}\ndata: {data}\n\n".encode())
            if time.monotonic() - heartbeat >= 5:
                self.wfile.write(b": heartbeat\n\n")
                heartbeat = time.monotonic()
            self.wfile.flush()
            if terminal:
                return
            time.sleep(.12)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    with TemporaryDirectory(prefix="pixel-hospital-") as folder, ThreadingHTTPServer(("127.0.0.1", args.port), Handler) as http:
        http.store = Store(Path(folder) / "drafts.sqlite3")
        http.replays = Store()
        print(f"像素医院  http://127.0.0.1:{http.server_port}/", flush=True)
        try:
            http.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
