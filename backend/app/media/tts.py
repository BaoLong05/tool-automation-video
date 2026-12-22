"""Text-to-speech providers. Each returns a mono WAV file and its duration in seconds."""
from __future__ import annotations

import base64
import io
import logging
import re
import shutil
import subprocess
import tarfile
import tempfile
import threading
import time
import wave
from pathlib import Path
from urllib.parse import quote
from xml.sax.saxutils import escape

import numpy as np
import requests

from ..config import ROOT

log = logging.getLogger("tts")
MODELS_DIR = ROOT / "data" / "models" / "piper"
VOICE_URL = "https://huggingface.co/rhasspy/piper-voices/resolve/main/vi/vi_VN/{dataset}/{quality}/{name}{ext}"
SUPERTONIC = "sherpa-onnx-supertonic-3-tts-int8-2026-05-11"
SUPERTONIC_DIR = ROOT / "data" / "models" / "supertonic"
SUPERTONIC_URL = f"https://github.com/k2-fsa/sherpa-onnx/releases/download/tts-models/{SUPERTONIC}.tar.bz2"
SUPERTONIC_VOICES = ["F1", "F2", "F3", "F4", "F5", "M1", "M2", "M3", "M4", "M5"]
SUPERTONIC_PACE = 1.25  # the model reads slowly; this is a natural storytelling pace at speed 1.0
GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/interactions"
_voices: dict[str, object] = {}
_lock = threading.Lock()  # local models are loaded once and used by one call at a time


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


# ---------------- Supertonic 3 (local, free, no GPU needed) ----------------
def ensure_supertonic() -> Path:
    """Download the model once into data/models/supertonic (about 130 MB)."""
    target = SUPERTONIC_DIR / SUPERTONIC
    if (target / "voice.bin").exists():
        return target
    SUPERTONIC_DIR.mkdir(parents=True, exist_ok=True)
    log.info("Tải giọng Supertonic %s …", SUPERTONIC_URL)
    with tempfile.TemporaryDirectory(dir=SUPERTONIC_DIR, ignore_cleanup_errors=True) as d:
        archive = Path(d) / "model.tar.bz2"
        try:
            with requests.get(SUPERTONIC_URL, stream=True, timeout=60) as r:
                r.raise_for_status()
                with open(archive, "wb") as f:
                    for chunk in r.iter_content(1 << 20):
                        f.write(chunk)
            with tarfile.open(archive) as t:
                t.extractall(d, filter="data")
        except (requests.RequestException, tarfile.TarError, OSError, EOFError) as e:
            raise TTSError(f"Không tải được giọng Supertonic ({type(e).__name__}). Có thể tải tay {SUPERTONIC_URL} "
                           f"rồi giải nén vào {SUPERTONIC_DIR}") from None
        if not target.exists():  # another process may have finished first
            shutil.move(str(Path(d) / SUPERTONIC), str(target))
    return target


def supertonic(text: str, out: Path, voice: str, speed: float) -> float:
    try:
        import sherpa_onnx as so
    except ImportError:
        raise TTSError("Chưa cài Supertonic. Chạy: pip install sherpa-onnx") from None
    if voice not in SUPERTONIC_VOICES:
        raise TTSError(f"Không có giọng Supertonic {voice!r}")
    with _lock:
        if "supertonic" not in _voices:
            m = ensure_supertonic()
            model = so.OfflineTtsSupertonicModelConfig(
                duration_predictor=str(m / "duration_predictor.int8.onnx"), text_encoder=str(m / "text_encoder.int8.onnx"),
                vector_estimator=str(m / "vector_estimator.int8.onnx"), vocoder=str(m / "vocoder.int8.onnx"),
                tts_json=str(m / "tts.json"), unicode_indexer=str(m / "unicode_indexer.bin"),
                voice_style=str(m / "voice.bin"))
            _voices["supertonic"] = so.OfflineTts(so.OfflineTtsConfig(
                model=so.OfflineTtsModelConfig(supertonic=model, num_threads=4)))
        g = so.GenerationConfig()
        g.sid, g.num_steps, g.speed = SUPERTONIC_VOICES.index(voice), 12, SUPERTONIC_PACE * max(speed, 0.5)
        g.extra["lang"] = "vi"
        audio = _voices["supertonic"].generate(text, g)
    if not len(audio.samples):
        raise TTSError("Supertonic không tạo được âm thanh")
    return _finish(out, np.array(audio.samples, np.float32) * 32767, audio.sample_rate)


# ---------------- VieNeu-TTS v3 Turbo (local, free, best on a GPU) ----------------
def vieneu(text: str, out: Path, voice: str, speed: float) -> float:
    try:
        from vieneu import Vieneu
    except ImportError:
        raise TTSError("Chưa cài VieNeu-TTS. Chạy: pip install vieneu") from None
    with _lock:
        if "vieneu" not in _voices:
            _voices["vieneu"] = Vieneu()  # downloads the model from Hugging Face the first time
        engine = _voices["vieneu"]
        try:
            audio = engine.infer(text, voice=voice) if voice else engine.infer(text)
        except (ValueError, KeyError) as e:
            names = ", ".join(v for _, v in engine.list_preset_voices()[:20])
            raise TTSError(f"VieNeu: {e}. Các giọng có sẵn: {names}") from None
    return _finish(out, np.asarray(audio, np.float32) * 32767, engine.sample_rate, speed)


# ---------------- Gemini (free tier, then paid) ----------------
def _find_audio(node) -> str | None:
    """The base64 audio block, wherever the answer puts it."""
    if isinstance(node, dict):
        if isinstance(node.get("data"), str) and (
                node.get("type") == "audio" or str(node.get("mime_type", "")).startswith("audio/")):
            return node["data"]
        node = list(node.values())
    if isinstance(node, list):
        return next((a for a in map(_find_audio, node) if a), None)
    return None


def gemini(text: str, out: Path, api_key: str, model: str, voice: str, style: str, speed: float) -> float:
    if not api_key:
        raise TTSError("Chưa nhập Gemini API key cho giọng đọc (Cài đặt → Giọng đọc). "
                       "Lấy key miễn phí tại https://aistudio.google.com/apikey")
    content: dict = {"type": "text", "text": text}
    if style:
        content["annotations"] = [{"type": "speech_metadata", "style": style}]
    body = {"model": model, "input": [{"type": "user_input", "content": [content]}],
            "response_format": {"type": "audio"}, "generation_config": {"speech_config": [{"voice": voice}]}}
    r = _post("Gemini TTS", GEMINI_URL, headers={"x-goog-api-key": api_key}, json=body)
    data = _find_audio(r.json())
    if not data:
        raise TTSError("Gemini TTS không trả về âm thanh")
    pcm, sr = _decode(base64.b64decode(data), 24000)
    return _finish(out, pcm, sr, speed)


# ---------------- ElevenLabs (paid) ----------------
def elevenlabs(text: str, out: Path, api_key: str, model: str, voice: str, speed: float) -> float:
    if not api_key:
        raise TTSError("Chưa nhập ElevenLabs API key (Cài đặt → Giọng đọc)")
    r = _post("ElevenLabs", f"https://api.elevenlabs.io/v1/text-to-speech/{quote(voice.strip(), safe='')}",
              params={"output_format": "pcm_24000"}, headers={"xi-api-key": api_key},
              json={"text": text, "model_id": model, "language_code": "vi"})
    pcm, sr = _decode(r.content, 24000)
    return _finish(out, pcm, sr, speed)


# ---------------- Azure Speech ----------------
def azure(text: str, out: Path, api_key: str, region: str, voice: str, speed: float) -> float:
    if not api_key:
        raise TTSError("Chưa nhập Azure Speech key (Cài đặt → Giọng đọc)")
    region = region.strip().lower()
    if not re.fullmatch(r"[a-z0-9]+", region):
        raise TTSError("Vùng Azure không hợp lệ, ví dụ đúng: southeastasia")
    ssml = (f"<speak version='1.0' xml:lang='vi-VN'><voice name='{escape(voice)}'>"
            f"<prosody rate='{round((speed - 1) * 100):+d}%'>{escape(text)}</prosody></voice></speak>")
    r = _post("Azure Speech", f"https://{region}.tts.speech.microsoft.com/cognitiveservices/v1",
              data=ssml.encode(), headers={"Ocp-Apim-Subscription-Key": api_key, "Content-Type": "application/ssml+xml",
                                           "X-Microsoft-OutputFormat": "riff-24khz-16bit-mono-pcm",
                                           "User-Agent": "tool-automation-video"})
    pcm, sr = _decode(r.content, 24000)
    return _finish(out, pcm, sr)


# ---------------- shared ----------------
def _post(name: str, url: str, **kw) -> requests.Response:
    """POST that waits out rate limits (free tiers allow only a few calls a minute)."""
    for wait in (15, 30, 60, None):
        try:
            r = requests.post(url, timeout=180, **kw)
        except requests.RequestException as e:
            raise TTSError(f"Không kết nối được {name}: {type(e).__name__}") from None
        if r.status_code == 200:
            return r
        if r.status_code != 429 or wait is None:
            break
        log.info("%s báo quá nhiều lượt gọi, chờ %s giây", name, wait)
        time.sleep(wait)
    hint = {401: " (key không đúng)", 403: " (key không đủ quyền)", 429: " (hết lượt gọi, thử lại sau hoặc đổi giọng)"}
    raise TTSError(f"{name} lỗi {r.status_code}{hint.get(r.status_code, '')}: {r.text[:200]}")


def _decode(raw: bytes, sr: int) -> tuple[np.ndarray, int]:
    """WAV bytes, or bare 16-bit mono PCM at `sr`."""
    if raw[:4] != b"RIFF":
        return np.frombuffer(raw[:len(raw) // 2 * 2], np.int16), sr
    with wave.open(io.BytesIO(raw)) as w:
        sr, ch = w.getframerate(), w.getnchannels()
        pcm = np.frombuffer(w.readframes(w.getnframes()), np.int16)
    return (pcm.reshape(-1, ch).mean(axis=1).astype(np.int16) if ch > 1 else pcm), sr


def _finish(out: Path, pcm: np.ndarray, sr: int, speed: float = 1.0) -> float:
    """Clip, change the tempo (pitch kept) for voices without a speed setting, and add a short pause."""
    pcm = np.clip(pcm, -32768, 32767).astype(np.int16)
    speed = min(max(speed, 0.5), 2.0)
    if abs(speed - 1) > 0.01:
        import imageio_ffmpeg
        fmt = ["-f", "s16le", "-ar", str(sr), "-ac", "1"]
        p = subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-v", "error", *fmt, "-i", "-", "-af", f"atempo={speed}",
                            *fmt, "-"], input=pcm.tobytes(), capture_output=True)
        if p.returncode:
            raise TTSError("Không đổi được tốc độ đọc")
        pcm = np.frombuffer(p.stdout, np.int16)
    return write_wav(out, np.concatenate([pcm, np.zeros(int(sr * 0.15), np.int16)]), sr)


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
    pcm, sr = _decode(r.content, 24000)
    return _finish(out, pcm, sr)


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
    if provider == "gemini":
        return gemini(text, out, conf.get("_gemini_tts_key") or "", conf["tts.gemini_model"],
                      conf["tts.gemini_voice"], (conf.get("tts.gemini_style") or "").strip(), speed)
    if provider == "elevenlabs":
        return elevenlabs(text, out, conf.get("tts.elevenlabs_api_key") or "", conf["tts.elevenlabs_model"],
                          conf["tts.elevenlabs_voice"], speed)
    if provider == "azure":
        return azure(text, out, conf.get("tts.azure_api_key") or "", conf["tts.azure_region"],
                     conf["tts.azure_voice"], speed)
    if provider == "vieneu":
        return vieneu(text, out, (conf.get("tts.vieneu_voice") or "").strip(), speed)
    if provider == "piper":
        return piper(text, out, conf["tts.piper_voice"], speed)
    return supertonic(text, out, conf["tts.supertonic_voice"], speed)
