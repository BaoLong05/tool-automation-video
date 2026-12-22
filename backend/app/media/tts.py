"""Text-to-speech providers. Each returns a mono WAV file and its duration in seconds."""
from __future__ import annotations

import io
import logging
import re
import wave
from pathlib import Path

import numpy as np
import requests

from ..config import ROOT

log = logging.getLogger("tts")
MODELS_DIR = ROOT / "data" / "models" / "piper"
VOICE_URL = "https://huggingface.co/rhasspy/piper-voices/resolve/main/vi/vi_VN/{dataset}/{quality}/{name}{ext}"
_voices: dict[str, object] = {}


class TTSError(RuntimeError):
    pass


def write_wav(path: Path, pcm: np.ndarray, sr: int) -> float:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(pcm.astype(np.int16).tobytes())
    return len(pcm) / sr


def read_wav(path: Path) -> tuple[np.ndarray, int]:
    with wave.open(str(path)) as w:
        sr, ch = w.getframerate(), w.getnchannels()
        pcm = np.frombuffer(w.readframes(w.getnframes()), np.int16)
    if ch > 1:
        pcm = pcm.reshape(-1, ch).mean(axis=1).astype(np.int16)
    return pcm, sr


# ---------------- Piper (local, free) ----------------
def ensure_piper_voice(name: str) -> Path:
    """Download the voice once into data/models/piper (about 60 MB)."""
    _, dataset, quality = name.split("-", 2)
    onnx = MODELS_DIR / f"{name}.onnx"
    for ext in (".onnx", ".onnx.json"):
        target = MODELS_DIR / f"{name}{ext}"
        if target.exists() and target.stat().st_size > 0:
            continue
        MODELS_DIR.mkdir(parents=True, exist_ok=True)
        url = VOICE_URL.format(dataset=dataset, quality=quality, name=name, ext=ext)
        log.info("Tải giọng Piper %s …", url)
        try:
            with requests.get(url, stream=True, timeout=60) as r:
                r.raise_for_status()
                tmp = target.with_suffix(target.suffix + ".part")
                with open(tmp, "wb") as f:
                    for chunk in r.iter_content(1 << 20):
                        f.write(chunk)
                tmp.replace(target)
        except requests.RequestException as e:
            raise TTSError(f"Không tải được giọng Piper ({e}). Có thể tải tay {url} "
                           f"rồi để vào {MODELS_DIR}") from None
    return onnx


def piper(text: str, out: Path, voice: str, speed: float) -> float:
    try:
        from piper import PiperVoice, SynthesisConfig
    except ImportError:
        raise TTSError("Chưa cài Piper. Chạy: pip install piper-tts") from None
    if voice not in _voices:
        _voices[voice] = PiperVoice.load(str(ensure_piper_voice(voice)))
    v = _voices[voice]
    chunks = list(v.synthesize(text, syn_config=SynthesisConfig(length_scale=1.0 / max(speed, 0.5))))
    if not chunks:
        raise TTSError("Piper không tạo được âm thanh")
    sr = chunks[0].sample_rate
    gap = np.zeros(int(sr * 0.22), np.int16)
    parts = []
    for c in chunks:
        parts += [c.audio_int16_array, gap]
    return write_wav(out, np.concatenate(parts), sr)


# ---------------- OpenAI (paid) ----------------
def openai(text: str, out: Path, api_key: str, model: str, voice: str, speed: float) -> float:
    if not api_key:
        raise TTSError("Chưa nhập OpenAI API key cho giọng đọc (Cài đặt → Giọng đọc)")
    r = requests.post("https://api.openai.com/v1/audio/speech", timeout=120,
                      headers={"Authorization": f"Bearer {api_key}"},
                      json={"model": model, "voice": voice, "input": text, "response_format": "wav",
                            "speed": speed})
    if r.status_code != 200:
        raise TTSError(f"OpenAI TTS lỗi {r.status_code}: {r.text[:200]}")
    with wave.open(io.BytesIO(r.content)) as w:
        sr, ch = w.getframerate(), w.getnchannels()
        pcm = np.frombuffer(w.readframes(w.getnframes()), np.int16)
    if ch > 1:
        pcm = pcm.reshape(-1, ch).mean(axis=1).astype(np.int16)
    return write_wav(out, np.concatenate([pcm, np.zeros(int(sr * 0.15), np.int16)]), sr)


def clean(text: str) -> str:
    """Remove things a voice should not read (emoji, hashtags)."""
    text = re.sub(r"#\w+", "", text)
    text = re.sub(r"[^\w\s.,!?…:;\-'\"()%/]", "", text)
    return re.sub(r"\s+", " ", text).strip()


def synthesize(text: str, out: Path, conf: dict) -> float:
    provider = conf["tts.provider"]
    speed = float(conf.get("tts.speed") or 1.0)
    text = clean(text)
    if provider == "openai":
        return openai(text, out, conf.get("_openai_tts_key") or "", conf["tts.openai_model"],
                      conf["tts.openai_voice"], speed)
    return piper(text, out, conf["tts.piper_voice"], speed)
