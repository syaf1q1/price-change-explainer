"""Local web interface (Flask, served by waitress on 127.0.0.1 only).

Pages: first-run setup, product list, product report (comparison + AI answer + sources),
data-quality list. The AI key stays on this machine: it is read by the server, never
sent to the browser (only the last four characters are shown).
"""

from __future__ import annotations

import hashlib
import json
import secrets
import threading
import time
from pathlib import Path

from flask import Flask, abort, jsonify, redirect, render_template, request, url_for

from . import __version__
from .clean import write_clean
from .compare import all_issues, compare_product, summary_table
from .config import data_dir, load_settings, save_settings, settings_path
from .dataset import Dataset, describe_folders, load_dataset
from .explain import explain
from .llm import LLMClient

LOCAL_ADDRS = {"127.0.0.1", "::1"}


class State:
    def __init__(self):
        self.lock = threading.Lock()
        self.settings = load_settings()
        self.dataset: Dataset | None = None
        self.load_error: str | None = None
        self.answers: dict[tuple, dict] = {}
        self.tested_keys: set[str] = set()
        self.key_rejected = False
        self.csrf = secrets.token_urlsafe(32)

    def reload_settings(self):
        with self.lock:
            self.settings = load_settings()
            self.dataset, self.load_error, self.answers = None, None, {}

    def get_dataset(self) -> Dataset | None:
        with self.lock:
            if self.dataset is None and self.load_error is None:
                e, c = self.settings.folders()
                try:
                    self.dataset = load_dataset(e, c)
                except Exception as exc:  # noqa: BLE001 - shown to the user in plain words
                    self.load_error = str(exc) if isinstance(exc, FileNotFoundError) else \
                        f"The files could not be read ({type(exc).__name__}). Check the folders in Settings."
            return self.dataset


def create_app(state: State | None = None) -> Flask:
    pkg = Path(__file__).resolve().parent
    app = Flask(__name__, template_folder=str(pkg / "templates"), static_folder=str(pkg / "static"))
    app.config["MAX_CONTENT_LENGTH"] = 64 * 1024   # requests carry only settings, never files
    st = state or State()
    app.extensions["pce_state"] = st

    @app.after_request
    def headers(resp):
        resp.headers["Content-Security-Policy"] = ("default-src 'self'; script-src 'self'; style-src 'self'; "
                                                   "img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'; "
                                                   "form-action 'self'")
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["X-Frame-Options"] = "DENY"
        resp.headers["Referrer-Policy"] = "no-referrer"
        resp.headers["Cache-Control"] = "no-store"
        return resp

    @app.before_request
    def guard():
        if request.remote_addr not in LOCAL_ADDRS:
            abort(403)
        host = (request.host or "").split(":")[0]
        if host not in {"127.0.0.1", "localhost", "[::1]"}:
            abort(403)  # blocks DNS-rebinding pages from driving the local app
        if request.method == "POST" and request.headers.get("X-CSRF-Token") != st.csrf:
            abort(403)

    @app.context_processor
    def inject():
        return {"csrf": st.csrf, "version": __version__, "settings": st.settings}

    def need_setup():
        return not st.settings.complete or st.key_rejected

    @app.get("/")
    def index():
        if need_setup():
            return redirect(url_for("setup"))
        ds = st.get_dataset()
        if ds is None:
            return render_template("error.html", message=st.load_error), 200
        return render_template("index.html", rows=summary_table(ds), ds=ds,
                               n_issues=len([i for i in all_issues(ds) if i["severity"] != "info"]))

    @app.get("/product/<pid>")
    def product(pid):
        if need_setup():
            return redirect(url_for("setup"))
        ds = st.get_dataset()
        if ds is None:
            return render_template("error.html", message=st.load_error)
        if pid not in ds.products():
            abort(404)
        rep = compare_product(ds, pid)
        answer = explain(rep, use_ai=False)
        return render_template("product.html", rep=rep, answer=answer,
                               ai_ready=bool(st.settings.api_key))

    @app.post("/api/explain/<pid>")
    def api_explain(pid):
        ds = st.get_dataset()
        if ds is None or pid not in ds.products():
            abort(404)
        fresh = request.args.get("fresh") == "1"
        key = (pid, st.settings.model)
        if not fresh and key in st.answers:
            ans = st.answers[key]
        else:
            rep = compare_product(ds, pid)
            ans = explain(rep, st.settings, LLMClient(st.settings))
            if ans["mode"] == "ai":
                st.answers[key] = ans
            reason = ans.get("meta", {}).get("fallback_reason", "")
            if "rejected the key" in reason:
                st.key_rejected = True
        html = render_template("_answer.html", answer=ans)
        return jsonify({"mode": ans["mode"], "html": html, "meta": ans.get("meta", {}),
                        "key_rejected": st.key_rejected})

    @app.get("/issues")
    def issues():
        ds = st.get_dataset()
        if ds is None:
            return redirect(url_for("index"))
        return render_template("issues.html", issues=all_issues(ds))

    @app.post("/api/clean")
    def api_clean():
        ds = st.get_dataset()
        if ds is None:
            abort(409)
        out = data_dir() / "clean_data"
        counts = write_clean(ds, out)
        return jsonify({"folder": str(out), "files": counts})

    @app.post("/api/reload")
    def api_reload():
        st.reload_settings()
        return jsonify({"ok": True})

    @app.get("/api/health")
    def health():
        ds = st.get_dataset() if st.settings.complete else None
        return jsonify({"status": "ok", "version": __version__, "setup_complete": st.settings.complete,
                        "data_loaded": ds is not None, "load_error": st.load_error})

    # ---------------------------------------------------------------- first-run setup
    @app.get("/setup")
    def setup():
        e, c = st.settings.folders()
        return render_template("setup.html", masked=st.settings.masked_key(), model=st.settings.model,
                               exports=st.settings.get("PCE_EXPORTS_DIR", ""), company=st.settings.get("PCE_COMPANY_DIR", ""),
                               use_sample=st.settings.use_sample, first_run=not settings_path().is_file(),
                               key_rejected=st.key_rejected, settings_file=str(settings_path()))

    @app.post("/api/setup/test-key")
    def test_key():
        body = request.get_json(silent=True) or {}
        key = (body.get("key") or "").strip() or st.settings.api_key or ""
        model = (body.get("model") or "").strip() or st.settings.model
        if not key:
            return jsonify({"ok": False, "message": "Paste your AI service key first."})
        from .config import Settings
        trial = Settings(values={**st.settings.values, "LLM_API_KEY": key, "LLM_MODEL": model})
        ok, msg = LLMClient(trial, log_dir=data_dir() / "logs").test_key()
        if ok:
            st.tested_keys.add(hashlib.sha256((key + "|" + model).encode()).hexdigest())
        return jsonify({"ok": ok, "message": msg})

    @app.post("/api/setup/check-folders")
    def check_folders():
        body = request.get_json(silent=True) or {}
        if body.get("use_sample"):
            from .config import app_root
            root = app_root() / "sample_data"
            return jsonify(describe_folders(root / "exports", root / "company_files"))
        e = body.get("exports") or None
        c = body.get("company") or None
        return jsonify(describe_folders(Path(e) if e else None, Path(c) if c else None))

    @app.post("/api/setup/browse")
    def browse():
        try:
            import tkinter as tk
            from tkinter import filedialog
            root = tk.Tk()
            root.withdraw()
            root.attributes("-topmost", True)
            folder = filedialog.askdirectory(title="Select folder")
            root.destroy()
        except Exception:  # noqa: BLE001
            return jsonify({"folder": "", "message": "Folder picker not available; type the path instead."})
        return jsonify({"folder": folder or ""})

    @app.post("/api/setup/save")
    def save():
        body = request.get_json(silent=True) or {}
        key = (body.get("key") or "").strip()
        model = (body.get("model") or "").strip() or st.settings.model
        use_sample = bool(body.get("use_sample"))
        effective_key = key or st.settings.api_key or ""
        digest = hashlib.sha256((effective_key + "|" + model).encode()).hexdigest()
        if digest not in st.tested_keys:
            return jsonify({"ok": False, "message": "Press 'Test key' first; the key must pass the test."}), 400
        if use_sample:
            from .config import app_root
            root = app_root() / "sample_data"
            check = describe_folders(root / "exports", root / "company_files")
        else:
            check = describe_folders(Path(body.get("exports") or "."), Path(body.get("company") or "."))
        if not (check["exports"]["ok"] and check["company"]["ok"]):
            return jsonify({"ok": False, "message": "The folders do not contain the expected files.", "check": check}), 400
        updates = {"LLM_MODEL": model, "PCE_USE_SAMPLE": "1" if use_sample else "0",
                   "PCE_EXPORTS_DIR": "" if use_sample else body.get("exports", ""),
                   "PCE_COMPANY_DIR": "" if use_sample else body.get("company", "")}
        if key:
            updates["LLM_API_KEY"] = key
        save_settings(updates)
        st.key_rejected = False
        st.reload_settings()
        return jsonify({"ok": True})

    return app


def serve(port: int | None = None, open_browser: bool = True) -> None:
    import socket
    import webbrowser

    from waitress import serve as wserve

    st = State()
    port = port or int(st.settings.get("PCE_PORT", "8765"))
    for candidate in [port] + list(range(port + 1, port + 30)) + [0]:
        with socket.socket() as s:
            try:
                s.bind(("127.0.0.1", candidate))
                port = s.getsockname()[1]
                break
            except OSError:
                continue
    url = f"http://127.0.0.1:{port}/"
    print(f"Price change explainer {__version__} running at {url}  (close this window to stop)")
    if open_browser:
        threading.Timer(1.0, lambda: webbrowser.open(url)).start()
    wserve(create_app(st), host="127.0.0.1", port=port, threads=8, ident="pce")


def _json(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, default=str)


if __name__ == "__main__":
    serve()
