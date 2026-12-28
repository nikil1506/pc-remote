"""Usage samples and command history for the localhost dashboard.

Everything is appended to tab-separated text files in logs/ and read back at start-up:
  logs/commands.txt          every command, kept in one file
  logs/usage-YYYY-MM-DD.txt  a CPU and memory reading every 5 seconds, one file per day
  logs/sessions.txt          when each run of the server started
Nothing is deleted automatically.
"""
import bisect
import collections
import functools
import json
import logging
import os
import re
import threading
import time
import urllib.request
from pathlib import Path

import psutil

INTERVAL = 5  # seconds between samples
DAY = 86400
LOGS = Path(__file__).resolve().parent / "logs"
TIME_FORMAT = "%Y-%m-%d %H:%M:%S"
COMMAND_COLUMNS = ("time", "from", "command", "ok", "seconds", "heard")
USAGE_COLUMNS = ("time", "cpu_percent", "server_mb", "ollama_mb")

samples = collections.deque(maxlen=DAY // INTERVAL)  # (time, cpu, memory, ollama), last 24 h
events = collections.deque(maxlen=200)  # newest first; older ones stay in the file
_lock = threading.Lock()
_process = psutil.Process(os.getpid())
_started = time.time()


def _stamp(seconds):
    return time.strftime(TIME_FORMAT, time.localtime(seconds))


def _seconds(stamp):
    return time.mktime(time.strptime(stamp, TIME_FORMAT))


def _append(path, columns, values):
    """One line per record. A full disk or locked file must not stop a command."""
    line = "\t".join(" ".join(str(v).split()) for v in values)  # no tabs or newlines inside
    try:
        with _lock:
            path.parent.mkdir(exist_ok=True)
            new = not path.exists()
            with path.open("a", encoding="utf-8") as file:
                if new:
                    file.write("\t".join(columns) + "\n")
                file.write(line + "\n")
    except OSError:
        logging.exception("Could not write %s", path.name)


def _rows(path):
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []
    return [line.split("\t") for line in lines[1:]]


def record(source, command, heard="", seconds=None, ok=True, when=None):
    when = when or time.time()
    events.appendleft({"time": when, "from": source, "command": command,
                       "heard": heard, "seconds": seconds, "ok": ok})
    _append(LOGS / "commands.txt", COMMAND_COLUMNS,
            (_stamp(when), source, command, "yes" if ok else "no",
             "" if seconds is None else f"{seconds:.1f}", heard))


def _commands():
    """Every saved command, oldest first. Damaged or hand-edited lines are skipped."""
    for row in _rows(LOGS / "commands.txt"):
        try:
            when, source, command, ok, seconds, heard = (row + [""])[:6]
            yield {"time": _seconds(when), "from": source, "command": command, "heard": heard,
                   "seconds": float(seconds) if seconds else None, "ok": ok == "yes"}
        except ValueError:
            continue


@functools.lru_cache(maxsize=40)
def _parse_usage(path, modified, size):
    result = []
    for row in _rows(path):
        try:
            result.append((_seconds(row[0]), float(row[1]), float(row[2]), float(row[3])))
        except (ValueError, IndexError):
            continue
    return tuple(result)


def _usage(day):
    """One day's readings, re-read only when the file has changed."""
    path = LOGS / f"usage-{day}.txt"
    try:
        info = path.stat()
    except OSError:
        return ()
    return _parse_usage(path, info.st_mtime_ns, info.st_size)


def load():
    """Bring back the history from earlier sessions."""
    for event in collections.deque(_commands(), maxlen=events.maxlen):
        events.appendleft(event)
    oldest = time.time() - DAY
    for day in (oldest, time.time()):
        samples.extend(s for s in _usage(_stamp(day)[:10]) if s[0] >= oldest)


def _session_starts():
    starts = []
    for row in _rows(LOGS / "sessions.txt"):
        try:
            starts.append(_seconds(row[0]))
        except (ValueError, IndexError):
            continue
    return sorted(starts)


def _session_of(when, starts):
    """The start time of the run that was going at `when`; 0 if from before runs were noted."""
    index = bisect.bisect_right(starts, when)
    return int(starts[index - 1]) if index else 0


def history():
    """Days, newest first, each with the server sessions that did something that day."""
    starts = _session_starts()
    days = {}

    def add(when, is_command=False):
        day = days.setdefault(_stamp(when)[:10], {})
        key = _session_of(when, starts)
        session = day.setdefault(key, {"id": key, "start": when, "end": when, "commands": 0})
        session["start"] = min(session["start"], when)
        session["end"] = max(session["end"], when)
        session["commands"] += is_command

    for start_time in starts:
        add(start_time)
    for event in _commands():
        add(event["time"], True)
    for path in LOGS.glob("usage-*.txt"):
        for sample in _usage(path.stem[len("usage-"):]):
            add(sample[0])
    return {"days": [{"day": day,
                      "commands": sum(s["commands"] for s in sessions.values()),
                      "sessions": sorted(sessions.values(), key=lambda s: s["start"], reverse=True)}
                     for day, sessions in sorted(days.items(), reverse=True)]}


def view(day, session=None):
    """Commands and readings for one day, or for one session within it."""
    if not re.fullmatch(r"\d{4}-\d\d-\d\d", day):
        raise ValueError("Day must look like 2026-01-31")
    starts = _session_starts()

    def wanted(when):
        return session is None or _session_of(when, starts) == session

    commands = [e for e in _commands() if _stamp(e["time"])[:10] == day and wanted(e["time"])]
    readings = [s for s in _usage(day) if wanted(s[0])]
    times = [e["time"] for e in commands] + [s[0] for s in readings]
    start_time, end = (min(times), max(times)) if times else (0, 0)
    points, width = _average(readings, max(INTERVAL, (end - start_time) / 300))
    return {"start": start_time, "end": end, "width": width, "samples": points,
            "events": commands[::-1],
            "average_cpu": sum(s[1] for s in readings) / len(readings) if readings else None,
            "peak_memory": max((s[2] for s in readings), default=None)}


def _sample():
    ollama = 0
    for process in psutil.process_iter(["name", "memory_info"]):
        name = (process.info["name"] or "").lower()
        if ("ollama" in name or "llama" in name) and process.info["memory_info"]:
            ollama += process.info["memory_info"].rss
    now = time.time()
    # CPU is the share of the whole processor, the same scale Task Manager uses.
    sample = (now, _process.cpu_percent() / psutil.cpu_count(),
              _process.memory_info().rss / 2**20, ollama / 2**20)
    samples.append(sample)
    _append(LOGS / f"usage-{_stamp(now)[:10]}.txt", USAGE_COLUMNS,
            (_stamp(now), f"{sample[1]:.2f}", f"{sample[2]:.0f}", f"{sample[3]:.0f}"))


def _average(readings, width):
    """Averages readings over `width` second slots, so a chart has at most about 300 points."""
    buckets = {}
    for sample in readings:
        buckets.setdefault(int(sample[0] // width), []).append(sample)
    points = []
    for group in buckets.values():
        when, cpu, memory, ollama = (sum(column) / len(group) for column in zip(*group))
        points.append({"time": when, "cpu": cpu, "memory": memory, "ollama": ollama})
    return points, width


def _loaded_models():
    try:
        with urllib.request.urlopen("http://127.0.0.1:11434/api/ps", timeout=2) as response:
            return [m["name"] for m in json.load(response)["models"]]
    except OSError:
        return None  # Ollama is not running


def snapshot(span=600):
    span = min(max(span, 600), DAY)
    now = time.time()
    recent = [s for s in list(samples) if s[0] >= now - span]
    points, width = _average(recent, max(INTERVAL, span / 300))
    return {"uptime": now - _started, "start": now - span, "end": now, "width": width,
            "samples": points,
            "events": list(events), "models": _loaded_models()}


def start():
    load()
    _append(LOGS / "sessions.txt", ("started",), (_stamp(_started),))

    def run():
        _process.cpu_percent()  # the first reading only sets the baseline
        while True:
            time.sleep(INTERVAL)
            try:
                _sample()
            except Exception:
                logging.exception("Usage sample failed")

    threading.Thread(target=run, daemon=True).start()
