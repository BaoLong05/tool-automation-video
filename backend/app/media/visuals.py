"""Scene visuals. Each provider writes an image (or a short clip) for one scene.

cartoon   - nothing to fetch: the renderer acts the scene out (media/stage.py; free, no GPU)
builtin   - nothing to fetch: the renderer draws the mascot scene itself (free, no GPU)
comfyui   - local Stable Diffusion through ComfyUI's HTTP API (free, uses your GPU)
openai    - OpenAI Images API (paid)
replicate - any Replicate image model (paid)
Clips (AI video) only through Replicate for now.
"""
from __future__ import annotations

import base64
import json
import logging
import random
import time
from pathlib import Path

import requests

log = logging.getLogger("visuals")
NEGATIVE = "text, letters, watermark, logo, signature, realistic photo, real person, celebrity, nsfw, gore"
DEFAULT_WORKFLOW = Path(__file__).parent / "comfy" / "txt2img_default.json"


class VisualError(RuntimeError):
    pass


def full_prompt(scene_prompt: str, style: str) -> str:
    return f"{scene_prompt.strip().rstrip('.')}, {style}".strip(", ")


def _download(url: str, out: Path, headers: dict | None = None) -> Path:
    r = requests.get(url, headers=headers or {}, timeout=300)
    if r.status_code != 200:
        raise VisualError(f"Tải kết quả lỗi {r.status_code}")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(r.content)
    return out


# ---------------- ComfyUI ----------------
def comfyui(prompt: str, out: Path, url: str, checkpoint: str, workflow_path: str = "",
            width: int = 576, height: int = 1024, timeout: float = 600) -> Path:
    url = url.rstrip("/")
    wf_file = Path(workflow_path) if workflow_path else DEFAULT_WORKFLOW
    if not wf_file.exists():
        raise VisualError(f"Không thấy file workflow ComfyUI: {wf_file}")
    if wf_file == DEFAULT_WORKFLOW and not checkpoint:
        raise VisualError("Chưa nhập tên checkpoint ComfyUI (Cài đặt → Hình minh họa)")
    text = wf_file.read_text(encoding="utf-8")
    values = {"%PROMPT%": prompt, "%NEGATIVE%": NEGATIVE, "%CHECKPOINT%": checkpoint,
              "%SEED%": random.randint(1, 2**31 - 1), "%WIDTH%": width, "%HEIGHT%": height}
    for k, v in values.items():  # numbers replace the quoted placeholder, text stays a JSON string
        text = text.replace(f'"{k}"', json.dumps(v, ensure_ascii=False))
        text = text.replace(k, str(v) if not isinstance(v, str) else json.dumps(v, ensure_ascii=False)[1:-1])
    try:
        workflow = json.loads(text)
        r = requests.post(f"{url}/prompt", json={"prompt": workflow}, timeout=30)
    except requests.RequestException:
        raise VisualError(f"Không kết nối được ComfyUI ở {url}. Hãy mở ComfyUI trước.") from None
    if r.status_code != 200:
        raise VisualError(f"ComfyUI từ chối workflow ({r.status_code}): {r.text[:300]}")
    pid = r.json()["prompt_id"]
    t0 = time.time()
    while time.time() - t0 < timeout:
        h = requests.get(f"{url}/history/{pid}", timeout=30).json()
        if pid in h:
            entry = h[pid]
            if entry.get("status", {}).get("status_str") == "error":
                raise VisualError("ComfyUI báo lỗi khi tạo ảnh (xem cửa sổ ComfyUI)")
            for node in entry.get("outputs", {}).values():
                for img in node.get("images", []):
                    return _download(f"{url}/view?filename={img['filename']}&subfolder={img.get('subfolder', '')}"
                                     f"&type={img.get('type', 'output')}", out)
        time.sleep(1.5)
    raise VisualError("ComfyUI tạo ảnh quá lâu")


def comfyui_free_memory(url: str) -> None:
    try:
        requests.post(f"{url.rstrip('/')}/free", json={"unload_models": True, "free_memory": True}, timeout=10)
    except requests.RequestException:
        pass


# ---------------- OpenAI Images ----------------
def openai_image(prompt: str, out: Path, api_key: str, model: str, wide: bool = False) -> Path:
    if not api_key:
        raise VisualError("Chưa nhập OpenAI API key cho hình (Cài đặt → Hình minh họa)")
    r = requests.post("https://api.openai.com/v1/images/generations", timeout=300,
                      headers={"Authorization": f"Bearer {api_key}"},
                      json={"model": model, "prompt": prompt, "size": "1536x1024" if wide else "1024x1536", "n": 1})
    if r.status_code != 200:
        raise VisualError(f"OpenAI Images lỗi {r.status_code}: {r.text[:300]}")
    d = r.json()["data"][0]
    out.parent.mkdir(parents=True, exist_ok=True)
    if d.get("b64_json"):
        out.write_bytes(base64.b64decode(d["b64_json"]))
        return out
    return _download(d["url"], out)


# ---------------- Replicate ----------------
def replicate_run(model: str, inputs: dict, token: str, timeout: float = 900) -> list[str]:
    if not token:
        raise VisualError("Chưa nhập Replicate API token (Cài đặt)")
    if "/" not in model:
        raise VisualError("Tên model Replicate phải có dạng owner/model")
    h = {"Authorization": f"Bearer {token}", "Prefer": "wait"}
    base = "https://api.replicate.com/v1"
    if ":" in model:  # owner/model:version
        r = requests.post(f"{base}/predictions", headers=h, timeout=120,
                          json={"version": model.split(":", 1)[1], "input": inputs})
    else:
        r = requests.post(f"{base}/models/{model}/predictions", headers=h, timeout=120, json={"input": inputs})
    if r.status_code not in (200, 201):
        raise VisualError(f"Replicate lỗi {r.status_code}: {r.text[:300]}")
    pred = r.json()
    t0 = time.time()
    while pred.get("status") not in ("succeeded", "failed", "canceled"):
        if time.time() - t0 > timeout:
            raise VisualError("Replicate chạy quá lâu")
        time.sleep(3)
        pred = requests.get(pred["urls"]["get"], headers={"Authorization": f"Bearer {token}"}, timeout=60).json()
    if pred["status"] != "succeeded":
        raise VisualError(f"Replicate thất bại: {str(pred.get('error'))[:300]}")
    output = pred.get("output")
    urls = output if isinstance(output, list) else [output]
    return [u for u in urls if isinstance(u, str) and u.startswith("http")]


def replicate_image(prompt: str, out: Path, token: str, model: str, wide: bool = False) -> Path:
    urls = replicate_run(model, {"prompt": prompt, "aspect_ratio": "16:9" if wide else "9:16"}, token)
    if not urls:
        raise VisualError("Replicate không trả về ảnh")
    return _download(urls[0], out)


def replicate_clip(prompt: str, out: Path, token: str, model: str, extra: dict) -> Path:
    urls = replicate_run(model, {"prompt": prompt, **extra}, token)
    if not urls:
        raise VisualError("Replicate không trả về video")
    return _download(urls[0], out)


# ---------------- dispatch ----------------
def make_scene_visual(scene: dict, idx: int, workdir: Path, conf: dict, use_clip: bool,
                      wide: bool = False) -> dict:
    """Return {"kind": "builtin"|"image"|"clip", "path": str|None, "warning": str|None}."""
    style = conf["image.style"]
    if wide:
        style = style.replace("vertical composition", "wide horizontal composition")
    prompt = full_prompt(scene.get("visual_prompt", ""), style)
    if use_clip:
        try:
            p = replicate_clip(prompt, workdir / f"clip_{idx}.mp4", conf["_replicate_clip_key"],
                               conf["clip.replicate_model"],
                               {**conf["_clip_extra"], **({"aspect_ratio": "16:9"} if wide else {})})
            return {"kind": "clip", "path": str(p), "warning": None}
        except VisualError as e:
            log.warning("Clip cảnh %s lỗi, dùng ảnh thay: %s", idx, e)
            warn = f"Cảnh {idx}: clip AI lỗi ({e}), đã dùng ảnh."
        else:
            warn = None
    else:
        warn = None
    provider = conf["image.provider"]
    if provider in ("builtin", "cartoon"):
        return {"kind": "builtin", "path": None, "warning": warn}
    out = workdir / f"img_{idx}.png"
    if provider == "comfyui":
        p = comfyui(prompt, out, conf["image.comfyui_url"], conf["image.comfyui_checkpoint"],
                    conf["image.comfyui_workflow"], *((1024, 576) if wide else (576, 1024)))
    elif provider == "openai":
        p = openai_image(prompt, out, conf.get("_openai_image_key") or "", conf["image.openai_model"], wide)
    elif provider == "replicate":
        p = replicate_image(prompt, out, conf["image.replicate_api_key"], conf["image.replicate_model"], wide)
    else:
        raise VisualError(f"Nhà cung cấp hình không hợp lệ: {provider}")
    return {"kind": "image", "path": str(p), "warning": warn}
