"""Build the video for one script revision: voice -> visuals -> render -> send for approval."""
from __future__ import annotations

import json
import logging
import random
from pathlib import Path

from sqlmodel import Session

from ..config import ROOT
from ..media import direction, tts, visuals
from ..media.renderer import Canvas, RenderOptions, SceneInput, make_preview, render
from ..models import Video, utcnow
from . import formats
from . import settings as cfg
from .notify import notify
from .scripts import current_script

log = logging.getLogger("production")
MEDIA_DIR = ROOT / "data" / "videos"
MUSIC_DIR = ROOT / "data" / "music"
TELEGRAM_LIMIT = 49 * 1024 * 1024
MUSIC_FOR = {"drama": "tense", "suspense": "mystery", "funny": "funny"}  # when the script does not choose


def resolved_conf(session: Session) -> dict:
    conf = cfg.get_all(session)
    conf["_openai_tts_key"] = cfg.openai_key(session, "tts.openai_api_key")
    conf["_gemini_tts_key"] = cfg.provider_key(session, "tts.gemini_api_key", "gemini")
    conf["_openai_image_key"] = cfg.openai_key(session, "image.openai_api_key")
    conf["_replicate_clip_key"] = conf["clip.replicate_api_key"] or conf["image.replicate_api_key"]
    try:
        conf["_clip_extra"] = json.loads(conf["clip.replicate_input"] or "{}")
    except json.JSONDecodeError:
        raise ValueError("Cài đặt Clip video AI → Tham số thêm không phải JSON hợp lệ") from None
    return conf


def pick_music(mode: str) -> tuple[str, Path | None]:
    if mode == "folder":
        files = [p for p in MUSIC_DIR.glob("*") if p.suffix.lower() in (".mp3", ".wav", ".m4a", ".ogg")]
        return ("file", random.choice(files)) if files else ("synth", None)
    return (mode, None)


def clock(sec: float) -> str:
    s = round(sec)
    return f"{s // 60} phút {s % 60:02d} giây" if s >= 60 else f"{s} giây"


def _set_status(session: Session, video: Video, status: str) -> None:
    video.status, video.updated_at = status, utcnow()
    session.add(video)
    session.commit()


def run_produce_job(session: Session, video_id: int, revision: int | None = None) -> dict:
    video = session.get(Video, video_id)
    if video is None:
        raise ValueError(f"Không có video #{video_id}")
    if video.status == "rejected":
        return {"skipped": "video đã bị bỏ"}
    if revision and revision != video.current_revision:
        return {"skipped": f"bản {revision} đã cũ, bản mới nhất là {video.current_revision}"}
    script = current_script(session, video)
    if script is None:
        raise ValueError("Video chưa có kịch bản")
    conf = resolved_conf(session)
    rev = video.current_revision
    work = MEDIA_DIR / str(video.id) / f"r{rev}"
    work.mkdir(parents=True, exist_ok=True)
    _set_status(session, video, "producing")

    fmt = formats.get(video.format)
    canvas = Canvas(fmt.width, fmt.height)
    scenes = list(script.scenes)
    # Long videos: neighbouring scenes share a picture so a 20 minute video does not cost 100 images.
    ai_images = conf["image.provider"] not in ("builtin", "cartoon")
    limit = max(1, int(conf["image.max_per_video"] or 1))
    group = max(1, -(-len(scenes) // limit)) if ai_images else 1
    shared: dict | None = None
    max_clips = int(conf["clip.max_scenes"] or 0) if conf["clip.provider"] == "replicate" else 0
    warnings: list[str] = []
    inputs: list[SceneInput] = []
    acted = conf["image.provider"] != "builtin"  # directed camera, effects and sounds; also for AI pictures
    stages, looks = direction.direct([sc.model_dump() for sc in scenes], [m.model_dump() for m in script.cast],
                                     conf["render.mascot_color"] or "") if acted else ([None] * len(scenes), {})
    for i, sc in enumerate(scenes):
        text = sc.narration
        if i == 0 and script.hook and script.hook not in text:
            text = f"{script.hook} {text}"
        if i == len(scenes) - 1 and script.cta and script.cta not in sc.narration:
            text = f"{text} {script.cta}"
        wav = work / f"voice_{sc.n}.wav"
        tts.synthesize(text, wav, conf)
        if shared is not None and i % group and i >= max_clips:
            vis = {**shared, "warning": None}
        else:
            vis = visuals.make_scene_visual(sc.model_dump(), sc.n, work, conf, use_clip=i < max_clips, wide=canvas.wide)
            shared = vis if vis["kind"] == "image" else None
        if vis["warning"]:
            warnings.append(vis["warning"])
        inputs.append(SceneInput(narration=tts.clean(text), audio=wav,
                                 kind="stage" if acted and vis["kind"] == "builtin" else vis["kind"],
                                 visual=Path(vis["path"]) if vis["path"] else None,
                                 on_screen_text=sc.on_screen_text or "", mood=sc.mood, stage=stages[i]))
    if conf["image.provider"] == "comfyui":
        visuals.comfyui_free_memory(conf["image.comfyui_url"])

    session.refresh(video)
    if video.status == "rejected":  # dropped while voice and images were being made
        return {"skipped": "video đã bị bỏ"}
    _set_status(session, video, "rendering")
    music_mode, music_file = pick_music(conf["render.music"])
    out = work / "final.mp4"
    duration = render(inputs, out, RenderOptions(mascot_color=conf["render.mascot_color"] or "#ff9f45",
                                                 music=music_mode, music_file=music_file, seed=video.id or 0, canvas=canvas,
                                                 looks=looks, music_style=(script.music or MUSIC_FOR[conf["content.tone"]]) if acted else ""))
    preview = out
    if out.stat().st_size > TELEGRAM_LIMIT:
        preview = make_preview(out, work / "preview.mp4", duration)
        warnings.append("Bản trên Telegram đã nén nhỏ; bản đẹp xem và tải trên web.")
    if not fmt.min_sec * 0.9 <= duration <= fmt.max_sec * 1.1:
        warnings.append(f"Video dài {round(duration)} giây, ngoài khoảng {fmt.min_sec}–{fmt.max_sec} giây của {fmt.label}.")

    session.refresh(video)
    if video.status == "rejected":
        return {"skipped": "video đã bị bỏ"}
    video.title = video.title or script.title
    video.caption = video.caption or script.caption
    video.hashtags = video.hashtags or script.hashtags
    video.output_path = out.relative_to(ROOT).as_posix()
    video.preview_path = preview.relative_to(ROOT).as_posix() if preview.stat().st_size <= TELEGRAM_LIMIT else None
    video.duration_sec = round(duration, 1)
    video.status, video.error, video.failed_job_id = "review", None, None
    video.updated_at = utcnow()
    session.add(video)
    providers = f"giọng {conf['tts.provider']}, hình {conf['image.provider']}" + (
        f", clip {conf['clip.provider']}" if max_clips else "")
    text = (f"🎬 Video #{video.id} chờ duyệt · bản {rev} · {fmt.label} · {clock(duration)}\n{script.title}\n\n"
            f"Caption: {script.caption}\n{' '.join(script.hashtags)}\n\n({providers})")
    if warnings:
        text += "\n⚠️ " + "\n⚠️ ".join(warnings)
    text += "\n\n↩️ Reply để sửa nội dung (sẽ viết lại kịch bản), hoặc bấm nút bên dưới."
    if video.auto_publish:
        from .actions import schedule_publish
        schedule_publish(session, video)
    else:
        notify(session, "video_ready", text[:1000], video_id=video.id, revision=rev)
    session.commit()
    return {"video_id": video.id, "revision": rev, "duration": round(duration, 1), "warnings": warnings}
