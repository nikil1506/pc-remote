"""Offline voice commands: Whisper turns speech into text, then keywords or Ollama pick the action.

Everything runs on this PC. Nothing is sent over the internet.
"""
import io
import json
import logging
import re
import threading
import urllib.request
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ACTIONS = ("tv", "monitors", "shutdown", "restart", "lock", "cancel", "none")
# The model may only choose "shutdown" if one of these was actually said.
SHUTDOWN_WORDS = re.compile(r"\b(shut|shutdown|power|off|bed|night)\b")
RESTART_WORDS = re.compile(r"\b(restart|reboot)\b")
LOCK_WORDS = re.compile(r"\block\b")
_lock = threading.Lock()
_whisper = None


def _model():
    global _whisper
    with _lock:
        if _whisper is None:
            from faster_whisper import WhisperModel
            _whisper = WhisperModel("small.en", device="cpu", compute_type="int8",
                                    download_root=str(ROOT / "models"), local_files_only=True)
    return _whisper


def read_wav(audio):
    """16 kHz mono 16-bit WAV bytes to the float samples Whisper expects."""
    import numpy

    with wave.open(io.BytesIO(audio)) as wav:
        if (wav.getframerate(), wav.getnchannels(), wav.getsampwidth()) != (16000, 1, 2):
            raise ValueError("Recording must be 16 kHz mono 16-bit WAV")
        frames = wav.readframes(wav.getnframes())
    return numpy.frombuffer(frames, numpy.int16).astype(numpy.float32) / 32768


def transcribe(audio):
    """WAV bytes to text."""
    segments, _ = _model().transcribe(
        read_wav(audio), language="en", vad_filter=True,
        initial_prompt="TV mode. Monitor mode. Shut down the PC. Restart the PC. Lock the PC. Cancel.")
    return " ".join(s.text.strip() for s in segments).strip()


def by_keywords(text):
    """The action for a plainly worded command, or None if it needs the language model."""
    words = " ".join(re.findall(r"[a-z]+", text.lower()))
    if not words:
        return "none"
    if re.search(r"\b(don t|do not|not)\b", words):
        return None
    if re.search(r"\b(cancel|abort)\b", words):
        return "cancel"
    if re.fullmatch(r"(please )?(turn|switch) off (the )?(tv|television)( please)?", words):
        return "monitors"
    patterns = {
        "tv": r"(switch to |go to )?(the )?(tv|television)( mode| only)?",
        "monitors": r"(switch to |go to )?(the )?(monitor|monitors)( mode)?",
        "shutdown": r"(shut ?down|power off|turn off)( the| my)?( pc| computer)?",
        "restart": r"(restart|reboot)( the| my)?( pc| computer)?",
        "lock": r"lock( the| my)?( pc| computer| screen)?",
    }
    for action, pattern in patterns.items():
        if re.fullmatch(f"(please )?{pattern}( please)?", words):
            return action
    return None


def by_ollama(text, model):
    prompt = (
        "You map a spoken command to one action for a home PC.\n"
        "tv: show the picture on the TV only (watching a movie, couch).\n"
        "monitors: use the two desk monitors (work, gaming at the desk).\n"
        "shutdown: turn the whole PC off.\n"
        "restart: restart or reboot the PC.\n"
        "lock: lock the screen without turning anything off.\n"
        "cancel: stop a pending shutdown or restart.\n"
        "none: anything else, or unclear. Turning off the TV is not shutdown.\n"
        f"Command: {json.dumps(text)}"
    )
    body = {
        "model": model, "prompt": prompt, "stream": False, "think": False, "keep_alive": "2m",  # free the graphics card soon after
        "options": {"temperature": 0, "num_ctx": 1024, "num_gpu": 0},  # CPU only
        "format": {"type": "object", "properties": {"action": {"enum": list(ACTIONS)}},
                   "required": ["action"]},
    }
    request = urllib.request.Request("http://127.0.0.1:11434/api/generate",
                                     json.dumps(body).encode(), {"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=60) as response:
        return json.loads(json.load(response)["response"])["action"]


def understand(text, model):
    action = by_keywords(text)
    if action is None:
        try:
            action = by_ollama(text, model)
        except Exception:
            logging.exception("Ollama did not answer")
            action = "none"
        if action == "shutdown" and not SHUTDOWN_WORDS.search(text.lower()):
            action = "none"
        if action == "restart" and not RESTART_WORDS.search(text.lower()):
            action = "none"
        if action == "lock" and not LOCK_WORDS.search(text.lower()):
            action = "none"
    return action if action in ACTIONS else "none"


def warm_up(ollama_model):
    """Load both models in the background so the first command is quick."""
    def load():
        try:
            _model()
        except Exception:
            logging.exception("Voice commands unavailable")
        try:
            by_ollama("hello", ollama_model)
        except Exception:
            logging.info("Ollama not ready yet; it will load on first use")
    threading.Thread(target=load, daemon=True).start()
