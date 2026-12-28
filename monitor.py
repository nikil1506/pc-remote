"""Usage samples and a short command history for the localhost dashboard. Kept in memory only."""
import collections
import json
import os
import threading
import time
import urllib.request

import psutil

INTERVAL = 5  # seconds between samples
samples = collections.deque(maxlen=120)  # the last 10 minutes
events = collections.deque(maxlen=20)
_process = psutil.Process(os.getpid())
_started = time.time()


def record(source, command, heard="", seconds=None, ok=True):
    events.appendleft({"time": time.time(), "from": source, "command": command,
                       "heard": heard, "seconds": seconds, "ok": ok})


def _sample():
    ollama = 0
    for process in psutil.process_iter(["name", "memory_info"]):
        name = (process.info["name"] or "").lower()
        if ("ollama" in name or "llama" in name) and process.info["memory_info"]:
            ollama += process.info["memory_info"].rss
    samples.append({
        "time": time.time(),
        # Share of the whole processor, the same scale Task Manager uses.
        "cpu": _process.cpu_percent() / psutil.cpu_count(),
        "memory": _process.memory_info().rss / 2**20,
        "ollama": ollama / 2**20,
    })


def _loaded_models():
    try:
        with urllib.request.urlopen("http://127.0.0.1:11434/api/ps", timeout=2) as response:
            return [m["name"] for m in json.load(response)["models"]]
    except OSError:
        return None  # Ollama is not running


def snapshot():
    return {"uptime": time.time() - _started, "samples": list(samples),
            "events": list(events), "models": _loaded_models()}


def start():
    def run():
        _process.cpu_percent()  # the first reading only sets the baseline
        while True:
            time.sleep(INTERVAL)
            _sample()
    threading.Thread(target=run, daemon=True).start()
