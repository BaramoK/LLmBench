#!/usr/bin/env python3
"""Interface web pour LLmBench : synchroniser les cibles et lancer le banc.

Stdlib pure (http.server, subprocess, json) — aucune dépendance externe.

Lancer : python3 web.py [port]   (défaut : 8000)
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent.parent
ALLOWED_TARGETS_RE = re.compile(r"^targets[A-Za-z0-9_.-]*\.json$")


def _run(cmd: list[str], timeout: int) -> dict:
    env = dict(os.environ)
    env["PYTHONPATH"] = str(ROOT / "src") + os.pathsep + env.get("PYTHONPATH", "")
    proc = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, timeout=timeout, env=env)
    return {"ok": proc.returncode == 0, "returncode": proc.returncode,
            "stdout": proc.stdout, "stderr": proc.stderr}


def _validate_targets(name: str) -> str:
    if not ALLOWED_TARGETS_RE.match(name):
        raise ValueError(f"Fichier de cibles invalide : {name!r} (attendu : targets*.json)")
    return name


def _validate_url(url: str) -> str:
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError(f"URL invalide : {url!r} (attendu : http(s)://host/v1)")
    return url


def _read_json(handler: BaseHTTPRequestHandler) -> dict:
    length = int(handler.headers.get("Content-Length", 0))
    if not length:
        return {}
    return json.loads(handler.rfile.read(length).decode("utf-8"))


def _list_targets_files() -> list[str]:
    names = sorted(p.name for p in ROOT.glob("targets*.json"))
    if "targets.json" in names:
        names.remove("targets.json")
    names.insert(0, "targets.json")
    return names


def render_page() -> str:
    opts = "".join(f'<option value="{n}">{n}</option>' for n in _list_targets_files())
    return PAGE.replace("__TARGET_OPTIONS__", opts)

PAGE = """<!doctype html><html lang="fr"><meta charset="utf-8">
<title>LLmBench — interface web</title>
<style>
body{font-family:system-ui,sans-serif;max-width:900px;margin:2rem auto;padding:0 1rem}
h1{font-size:1.3rem}fieldset{border:1px solid #ccc;border-radius:6px;padding:1rem;margin:1rem 0}
label{display:block;margin:.4rem 0}input[type=text],input[type=number]{padding:.3rem;width:100%}
button{padding:.4rem .8rem;cursor:pointer}pre{background:#f6f6f6;padding:.8rem;overflow:auto;white-space:pre-wrap}
.row{display:flex;gap:1rem;align-items:end}.row>*{flex:1}
</style>
<h1>LLmBench — interface web</h1>

<fieldset><legend>1. Synchroniser les cibles</legend>
<label>Base URL de l'API (ex: https://host/v1)<input type="text" id="sync_url" placeholder="https://host/v1"></label>
<label>Fichier de cibles à synchroniser<select id="sync_targets">__TARGET_OPTIONS__</select></label>
<button onclick="doSync()">Synchroniser</button>
<pre id="sync_out"></pre>
</fieldset>

<fieldset><legend>2. Lancer le banc</legend>
<div class="row">
<label>Fichier de cibles<select id="bench_targets">__TARGET_OPTIONS__</select></label>
<label>Runs par test<input type="number" id="bench_runs" value="1" min="1"></label>
<label>Max tokens (prompt long)<input type="number" id="bench_max_tokens" value="1024" min="1"></label>
<label>Max tokens (agent)<input type="number" id="bench_agent_max" value="2048" min="1"></label>
</div>
<label><input type="checkbox" id="bench_dry"> dry-run (valide la config sans appel modèle)</label>
<label><input type="checkbox" id="bench_log_invalid"> log-invalid (écrit invalid_responses.json)</label>
<button onclick="doBench()">Lancer le bench</button>
<pre id="bench_out"></pre>
</fieldset>

<script>
async function post(path, body){
  const r = await fetch(path, {method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify(body)});
  return await r.json();
}
async function doSync(){
  const out = document.getElementById("sync_out"); out.textContent = "… en cours";
  const j = await post("/sync", {url: document.getElementById("sync_url").value, targets: document.getElementById("sync_targets").value});
  out.textContent = (j.stdout||"") + (j.stderr||"") + (j.error? "\\nERREUR: "+j.error : "");
}
async function doBench(){
  const out = document.getElementById("bench_out"); out.textContent = "… en cours (peut prendre plusieurs minutes)";
  const j = await post("/bench", {
    targets: document.getElementById("bench_targets").value,
    runs: +document.getElementById("bench_runs").value,
    max_tokens: +document.getElementById("bench_max_tokens").value,
    agent_max_tokens: +document.getElementById("bench_agent_max").value,
    dry_run: document.getElementById("bench_dry").checked,
    log_invalid: document.getElementById("bench_log_invalid").checked,
  });
  out.textContent = (j.stdout||"") + (j.stderr||"") + (j.error? "\\nERREUR: "+j.error : "");
}
</script></html>"""

class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):  # pas de log dans stdout (pollue la sortie du banc)
        pass

    def _send(self, code: int, body: str, ctype: str = "text/html; charset=utf-8"):
        raw = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _json(self, code: int, obj: dict):
        self._send(code, json.dumps(obj, ensure_ascii=False), "application/json; charset=utf-8")

    def do_GET(self):
        if self.path == "/" or self.path.startswith("/index"):
            self._send(200, render_page())
        else:
            self._send(404, "Not found", "text/plain")

    def do_POST(self):
        if self.path == "/sync":
            try:
                b = _read_json(self)
                url = _validate_url(b.get("url", ""))
                targets = _validate_targets(b.get("targets", ""))
                self._json(200, _run([sys.executable, "-m", "llmbench.sync", "--url", url, "--targets", targets], timeout=60))
            except Exception as exc:
                self._json(200, {"ok": False, "error": str(exc)})
        elif self.path == "/bench":
            try:
                b = _read_json(self)
                targets = _validate_targets(b.get("targets", ""))
                cmd = [sys.executable, "-m", "llmbench", "--targets", targets]
                for key, flag in (("runs", "--runs"), ("max_tokens", "--max-tokens"), ("agent_max_tokens", "--agent-max-tokens")):
                    if b.get(key) is not None:
                        cmd += [flag, str(int(b[key]))]
                if b.get("dry_run"):
                    cmd.append("--dry-run")
                if b.get("log_invalid"):
                    cmd.append("--log-invalid")
                self._json(200, _run(cmd, timeout=int(os.environ.get("BENCH_TIMEOUT", "1800"))))
            except Exception as exc:
                self._json(200, {"ok": False, "error": str(exc)})
        else:
            self._send(404, "Not found", "text/plain")


def main() -> int:
    port = int(sys.argv[1]) if len(sys.argv) > 1 else int(os.environ.get("LLMBENCH_WEB_PORT", "8000"))
    host = os.environ.get("LLMBENCH_WEB_HOST", "127.0.0.1")
    ThreadingHTTPServer((host, port), Handler).serve_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())