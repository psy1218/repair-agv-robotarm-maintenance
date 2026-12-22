"""Read-only loopback viewer. Only the Qt thread reads the controller."""
import json
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

from central.scheduler import stamp
from common.constants import TASKS


def snapshot(model, source):
    agv = model.agv or {}
    devices = {}
    for target in TASKS:
        frame = model.equipment.get(target) or model.retained.get(
            "repair/equipment/" + target + "/status", {})
        devices[target] = dict(source=model.sensor_source(target), status=frame.get("status"),
                               error=frame.get("error_code"),
                               contamination=frame.get("sensor_data", {}).get(model.cfg.get("contamination_key", "contamination")),
                               valid=frame.get("sensor_valid"), measured=frame.get("timestamp"),
                               readings=frame.get("sensor_data", {}))
    task = model.active
    return dict(time=stamp(model.utc()), mode=model.mode, source=source, connected=model.connected,
                control=model.control, equipment=devices,
                agv=dict(state=agv.get("state"), area=agv.get("current_area"), mode=agv.get("mode"),
                         live=bool(agv and model.connected and model.fresh(agv))),
                task=task["task_id"] if task else None, target=task["equipment_id"] if task else None,
                stage=model.stage if task else ("WAIT IDLE" if model.wait_idle_until is not None else "—"),
                history=model.history()[:10], queue=[item["equipment_id"] for item in model.queue],
                log=list(model.log)[-30:])


def render(data):
    def card(label, title, detail):
        return f"<article><small>{escape(label)}</small><h2>{escape(title)}</h2>{escape(detail)}</article>"

    cards = ""
    for target, device in data["equipment"].items():
        valid = {True: "센서 유효", False: "센서 무효", None: "미확인"}[device["valid"]]
        value = device["contamination"]
        pct = f" · 오염도 {value:.1f}%" if type(value) in (int,float) and 0 <= value <= 100 else ""
        cards += card(target + " · " + device["source"], (device["status"] or "—") + pct,
                      f'{valid} · {device["measured"] or "—"}\n{json.dumps(device["readings"], ensure_ascii=False)[:200]}')
    agv = data["agv"]
    cards += card("AGV-01 · " + ("LIVE" if agv["live"] else "미확인"), agv["state"] or "—",
                  f'{agv["mode"] or "—"} · {agv["area"] or "—"}')
    cards += card("작업 · " + data["control"], data["stage"],
                  f'{data["target"] or "—"}  {data["task"] or ""}\n대기   {" → ".join(data["queue"]) or "없음"}')
    recent = "".join(card(r["target"] + " · " + r["code"] + " · " + r["action"], r["state"],
                          f'{r["detected"]} · {r["task"][:8]} · {r["reason"] or ""}') for r in data["history"])
    return f"""<!doctype html><html lang="ko"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><meta http-equiv="refresh" content="2">
<title>RE:PAIR 관제</title><style>
body{{background:#101827;color:#e5eefb;font:16px/1.7 system-ui;max-width:920px;margin:6vh auto;padding:1rem}}
main{{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,340px),1fr));gap:16px}}
article{{padding:24px;border-radius:15px;background:#1c2a40;white-space:pre-wrap;overflow-wrap:anywhere}}
small{{color:#73e3c4;font-weight:bold}}h2{{margin:8px 0}}footer{{margin-top:24px;color:#afbed2}}</style>
<small>{escape(data["mode"])} · {escape(data["source"])} · {"연결" if data["connected"] else "연결 끊김"}</small>
<h1>RE:PAIR 관제</h1><main>{cards}</main>
<h2>최근 작업</h2><main>{recent or "이력 없음"}</main>
<footer>읽기 전용 · 2초마다 새로고침 · 마지막 갱신 {data["time"]}</footer></html>"""


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.headers.get("Host", "").split(":")[0] not in ("127.0.0.1", "localhost"):
            self.send_error(403)
            return
        data = self.server.data
        if self.path == "/":
            content, mime = render(data), "text/html"
        elif self.path == "/status.json":
            content, mime = json.dumps(data), "application/json"
        else:
            self.send_error(404)
            return
        body = content.encode("utf8", "replace")
        self.send_response(200)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


class Viewer(ThreadingHTTPServer):
    def __init__(self, model, source, port):
        super().__init__(("127.0.0.1", port), Handler)
        self.source = source
        self.update(model)
        Thread(target=self.serve_forever, daemon=True).start()

    def update(self, model):
        self.data = snapshot(model, self.source)

    def close(self):
        self.shutdown()
        self.server_close()
