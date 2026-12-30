"""PC Remote: lets a phone on the home network shut down this PC and switch displays."""
import ctypes
import hmac
import ipaddress
import json
import logging
import secrets
import socket
import subprocess
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import cloud
import display
import monitor
import psutil
import voice

ROOT = Path(__file__).resolve().parent
CONFIG_FILE = ROOT / "config.json"
DEFAULTS = {
    "port": 8765,
    "pin": "",
    "monitors": [],  # display names, set in config.json (see config.example.json)
    "tv": [],
    "shutdown_delay_seconds": 15,
    "ollama_model": "qwen3.5:2b",
}
MAX_FAILS, LOCKOUT_SECONDS = 5, 300
MAX_AUDIO_BYTES = 1_000_000  # about 30 seconds of 16 kHz mono WAV
failures = {}  # ip -> (count, time of last failure)


def load_config():
    config = dict(DEFAULTS)
    if CONFIG_FILE.exists():
        config.update(json.loads(CONFIG_FILE.read_text(encoding="utf-8")))
    if not config["pin"]:
        config["pin"] = f"{secrets.randbelow(10**6):06d}"
        CONFIG_FILE.write_text(json.dumps(config, indent=2), encoding="utf-8")
    return config


config = load_config()


def wake_info(local_ip):
    """What a phone needs to switch this PC on again (Wake-on-LAN), for the adapter it reached."""
    for addresses in psutil.net_if_addrs().values():
        ipv4 = next((a for a in addresses if a.family == socket.AF_INET and a.address == local_ip), None)
        mac = next((a.address for a in addresses if a.family == psutil.AF_LINK), None)
        if ipv4 and ipv4.netmask and mac:
            network = ipaddress.ip_network(f"{local_ip}/{ipv4.netmask}", strict=False)
            return {"mac": mac, "broadcast": str(network.broadcast_address)}
    return None


def status(local_ip):
    displays = display.list_displays()
    active = {d["name"].lower() for d in displays if d["active"]}
    mode = None
    for key in ("monitors", "tv"):
        if active == {n.lower() for n in config[key]}:
            mode = key
    return {"pc": socket.gethostname(), "mode": mode, "displays": displays,
            "wake": wake_info(local_ip)}


def lock_pc():
    if not ctypes.windll.user32.LockWorkStation():
        raise OSError("Windows would not lock the PC")


def shutdown_command(*args):
    result = subprocess.run(["shutdown", *args], capture_output=True, text=True,
                            creationflags=subprocess.CREATE_NO_WINDOW)
    if result.returncode:
        raise OSError(result.stderr.strip() or f"shutdown exited with {result.returncode}")


class Handler(BaseHTTPRequestHandler):
    timeout = 10

    def reply(self, code, body, content_type="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def allowed(self):
        """Home network + correct PIN. Sends the error reply itself if not."""
        ip = self.client_address[0]
        count, last = failures.get(ip, (0, 0))
        if count >= MAX_FAILS:
            if time.time() - last < LOCKOUT_SECONDS:
                self.reply(429, {"error": "Too many wrong PINs. Wait 5 minutes."})
                return False
            count = 0
        given = self.headers.get("X-Pin", "")
        if hmac.compare_digest(given.encode(), config["pin"].encode()):
            failures.pop(ip, None)
            return True
        if given:  # asking without a PIN is not a guess
            failures[ip] = (count + 1, time.time())
        self.reply(401, {"error": "Wrong PIN"})
        return False

    def local_client(self):
        ip = ipaddress.ip_address(self.client_address[0])
        if ip.is_private or ip.is_loopback:
            return True
        self.reply(403, {"error": "Home network only"})
        return False

    def may_see_dashboard(self):
        """Free on the PC itself; any other device needs the PIN."""
        port = self.server.server_port
        hosts = (f"localhost:{port}", f"127.0.0.1:{port}")
        if (ipaddress.ip_address(self.client_address[0]).is_loopback
                and self.headers.get("Host") in hosts):
            return True
        return self.allowed()

    def do_GET(self):
        if not self.local_client():
            return
        url = urlsplit(self.path)
        if url.path == "/dashboard":  # the page holds no data; the calls below are protected
            self.reply(200, (ROOT / "dashboard.html").read_bytes(), "text/html; charset=utf-8")
        elif url.path in ("/api/dashboard", "/api/history", "/api/history/view"):
            if not self.may_see_dashboard():
                return
            query = {key: values[0] for key, values in parse_qs(url.query).items()}
            if url.path == "/api/history":
                self.run_action(monitor.history)
            elif url.path == "/api/history/view":
                session = query.get("session")
                self.run_action(lambda: monitor.view(
                    query.get("day", ""), None if session is None else int(session)))
            else:
                self.run_action(lambda: monitor.snapshot(int(query.get("span", 600))))
        elif self.path == "/":
            self.reply(200, (ROOT / "index.html").read_bytes(), "text/html; charset=utf-8")
        elif self.path == "/api/status":
            if self.allowed():
                self.run_action(lambda: status(self.connection.getsockname()[0]))
        else:
            self.reply(404, {"error": "Not found"})

    def do_POST(self):
        if not self.local_client() or not self.allowed():
            return
        delay = str(config["shutdown_delay_seconds"])
        actions = {
            "/api/monitors": lambda: display.switch_to(config["monitors"]),
            "/api/tv": lambda: display.switch_to(config["tv"]),
            "/api/shutdown": lambda: shutdown_command("/s", "/t", delay),
            # /g restarts and, where Windows allows it, signs back in so this server returns.
            "/api/restart": lambda: shutdown_command("/g", "/t", delay),
            "/api/cancel": lambda: shutdown_command("/a"),
            "/api/lock": lambda: lock_pc(),
        }
        if self.path == "/api/voice":
            self.voice_command(actions)
            return
        action = actions.get(self.path)
        if not action:
            self.reply(404, {"error": "Not found"})
            return
        logging.info("%s from %s", self.path, self.client_address[0])
        def act():
            ok = False
            try:
                result = action()
                ok = True
            finally:
                monitor.record(self.client_address[0], self.path.removeprefix("/api/"), ok=ok)
            return {"ok": True, "result": result, "delay": config["shutdown_delay_seconds"]}

        self.run_action(act)

    def voice_command(self, actions):
        length = int(self.headers.get("Content-Length") or 0)
        if not 0 < length <= MAX_AUDIO_BYTES:
            self.reply(400, {"error": "Recording is empty or too long"})
            return
        audio = self.rfile.read(length)

        def act():
            started = time.time()
            text = voice.transcribe(audio)
            action = voice.understand(text, config["ollama_model"])
            logging.info("voice from %s: %r -> %s", self.client_address[0], text, action)
            ok = False
            try:
                if action != "none":
                    actions[f"/api/{action}"]()
                ok = True
            finally:
                monitor.record(self.client_address[0], action, text, time.time() - started, ok)
            return {"text": text, "action": action, "delay": config["shutdown_delay_seconds"]}

        self.run_action(act)

    def run_action(self, action):
        try:
            self.reply(200, action())
        except Exception as error:
            logging.exception("Action failed")
            self.reply(500, {"error": str(error)})

    def log_message(self, *args):
        pass  # pythonw has no console to write to


class Server(ThreadingHTTPServer):
    allow_reuse_address = False  # on Windows this stops a second copy from starting


if __name__ == "__main__":
    logging.basicConfig(filename=ROOT / "server.log", level=logging.INFO,
                        format="%(asctime)s %(message)s")
    try:
        server = Server(("0.0.0.0", config["port"]), Handler)
        cloud.start(config, display.switch_to, shutdown_command)
        voice.warm_up(config["ollama_model"])
        monitor.start()
        server.serve_forever()
    except Exception:
        logging.exception("Server stopped")
        raise
