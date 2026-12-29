"""Turn a script somebody already wrote into scenes, keeping every spoken word exactly as written.

Understands: this app's own JSON; documents with "Cảnh 1 … Lời đọc: … Prompt: … Âm thanh: …" (also when a copy
lost its line breaks); and plain text, which is cut into scenes at paragraphs and sentences.
No AI here. Pictures are directed afterwards by scripts.direct_script.
"""
from __future__ import annotations

import json
import re

from .scripts import Script

MIN_SCENES, MAX_SCENES = 3, 200
SCENE_WORDS = 38      # plain text: about 11 seconds of speech per scene
MAX_CHARS = 200_000
_TIME = r"\(?\s*\d{1,2}:\d{2}(?::\d{2})?\s*[-–—]\s*\d{1,2}:\d{2}(?::\d{2})?\s*\)?"
_SCENE = re.compile(rf"(?:^|(?<=\s))[#*\s]*(?:Cảnh|CẢNH|Phân cảnh|PHÂN CẢNH|Scene|SCENE)\s+\d+\s*(?:[*]*\s*[·:.|\-–—]\s*(?:{_TIME})?|{_TIME}|(?=\*)|(?=\n)|(?=$))[ \t]*[:.]?[*]*")
_LABELS = {
    "voice": r"lời đọc|lời thoại|lời bình|lời dẫn|lời kể|thuyết minh|người dẫn chuyện|giọng đọc|voice[- ]?over|vo|narration|narrator",
    "visual": r"prompt hình ảnh|prompt hình|prompt video|prompt|mô tả hình ảnh|mô tả hình|hình ảnh|hình|visual prompt|visual|image",
    "sound": r"âm thanh|âm nhạc|nhạc nền|nhạc|hiệu ứng âm thanh|sound|audio|sfx|music",
    "text": r"chữ trên màn hình|text trên màn hình|on[- ]screen text|chữ",
}
_LABEL = re.compile(r"(?:^|(?<=[\s*]))(?:" + "|".join(f"(?P<{k}>{v})" for k, v in _LABELS.items()) + r")\s*[*]*\s*:[*]*", re.I)
_VIET = re.compile(r"[àáảãạăằắẳẵặâầấẩẫậèéẻẽẹêềếểễệìíỉĩịòóỏõọôồốổỗộơờớởỡợùúủũụưừứửữựỳýỷỹỵđ]", re.I)
_CHAPTER = re.compile(r"(?m)^\s*#*\s*(?:Phần|Chương|Hồi|Part)\s+\d+\s*[:.–-].*$")


class ImportProblem(ValueError):
    pass


def _clean(s: str) -> str:
    """Drop markdown decoration, keep the words."""
    s = re.sub(r"```\w*|[*_`]{1,3}(?=\S)|(?<=\S)[*_`]{1,3}", "", s)
    s = re.sub(r"(?m)^\s*(?:#+|[-•>]|\d+[.)])\s+", "", s)
    return re.sub(r"\s+", " ", s).strip()


def _split_english(s: str) -> tuple[str, str]:
    """Narration followed by an English picture prompt without a label: cut where Vietnamese ends."""
    blocks = [b for b in re.split(r"\n\s*\n|```\w*", s) if b.strip()]
    say, show = [], []
    for b in blocks:
        plain = _clean(b)
        (show if say and len(plain.split()) >= 6 and not _VIET.search(plain) else say).append(plain)
    text = " ".join(say)
    if not show and _VIET.search(text):
        for m in re.finditer(r"[.?!…][”\"’']?\s+(?=[A-Z\d])", text):
            rest = text[m.end():]
            if len(rest.split()) < 6:
                break
            if not _VIET.search(rest):
                return text[:m.end()].strip(), rest.strip()
    return text, " ".join(show)


def _scene(chunk: str) -> dict:
    chunk = _CHAPTER.sub("", chunk)
    marks = list(_LABEL.finditer(chunk))
    parts: dict[str, str] = {}
    if any(m.lastgroup == "voice" for m in marks):
        for m, nxt in zip(marks, [*marks[1:], None]):
            body = chunk[m.end():nxt.start() if nxt else len(chunk)]
            if m.lastgroup == "voice":
                body, prompt = _split_english(body)
                parts["visual"] = f"{parts.get('visual', '')} {prompt}".strip()
            parts[m.lastgroup] = f"{parts.get(m.lastgroup, '')} {_clean(body)}".strip()
    else:  # no "Lời đọc:": what stands before the first label is spoken
        body, prompt = _split_english(chunk[:marks[0].start()] if marks else chunk)
        parts = {"voice": body, "visual": prompt}
        for m, nxt in zip(marks, [*marks[1:], None]):
            parts[m.lastgroup] = f"{parts.get(m.lastgroup, '')} {_clean(chunk[m.end():nxt.start() if nxt else len(chunk)])}".strip()
    return parts


def sentences(text: str) -> list[str]:
    return [s for s in re.split(r"(?<=[.?!…])(?=\s)\s+|(?<=[.?!…][”\"’'])\s+", text) if s.strip()]


def _cut(text: str, size: int = SCENE_WORDS) -> list[str]:
    out: list[str] = []
    for s in sentences(text):
        if out and len(out[-1].split()) + len(s.split()) <= size:
            out[-1] += f" {s}"
        else:
            out.append(s)
    if len(out) > 1 and len(out[-1].split()) < 6:
        out[-2:] = [f"{out[-2]} {out[-1]}"]
    return out


def _meta(text: str, label: str) -> str:
    m = re.search(rf"(?:^|[\s*])(?:{label})\s*[*]*\s*:[*]*\s*(.+?)(?=\n|\s•\s|\s-\s+[*]*(?:Mô tả|Hashtag|Chữ)|$)", text)
    return _clean(m.group(1)) if m else ""


def parse(text: str, title: str = "") -> Script:
    text = (text or "").replace("\r\n", "\n").replace("\u00a0", " ").strip()
    if len(text) > MAX_CHARS:
        raise ImportProblem("Kịch bản quá dài (trên 200.000 ký tự). Hãy chia thành nhiều tập.")
    if text.startswith("{"):
        try:
            s = Script.model_validate(json.loads(text))
            return s.model_copy(update={"title": title}) if title else s
        except ValueError:
            raise ImportProblem("Nội dung giống JSON nhưng không đúng định dạng kịch bản của tool.") from None
    marks = list(_SCENE.finditer(text))
    scenes: list[dict] = []
    head = text[:marks[0].start()] if marks else ""
    if marks:
        for m, nxt in zip(marks, [*marks[1:], None]):
            scenes.append(_scene(text[m.end():nxt.start() if nxt else len(text)]))
    else:
        labelled = _scene(text) if _LABEL.search(text) and re.search(_LABELS["voice"], text, re.I) else None
        body = _CHAPTER.sub("", text)
        first = body.split("\n", 1)[0]
        if first.startswith("#"):
            head, body = first, body[len(first):]
        for p in ([labelled["voice"]] if labelled else [_clean(x) for x in re.split(r"\n\s*\n", body)]):
            scenes += [{"voice": c} for c in (_cut(p) if len(p.split()) > SCENE_WORDS * 1.6 else [p])]
        merged: list[dict] = []
        for s in scenes:  # join one-line paragraphs, so a dialogue is not twenty tiny scenes
            if merged and len(merged[-1]["voice"].split()) + len(s["voice"].split()) <= SCENE_WORDS * 0.8:
                merged[-1]["voice"] += f" {s['voice']}"
            elif s["voice"]:
                merged.append(s)
        scenes = merged
    scenes = [s for s in scenes if re.search(r"\w", s.get("voice", ""))]
    if not scenes:
        raise ImportProblem("Không tìm thấy lời đọc. Mỗi cảnh cần có lời đọc, ví dụ \"Lời đọc: …\".")
    if len(scenes) < MIN_SCENES:  # too few to be a video: cut the longest ones
        whole = " ".join(s["voice"] for s in scenes)
        scenes = [{"voice": c} for c in _cut(whole, max(5, len(whole.split()) // 4))]
    if len(scenes) < MIN_SCENES:
        raise ImportProblem("Kịch bản quá ngắn: cần ít nhất 3 câu hoặc 3 cảnh.")
    if len(scenes) > MAX_SCENES:
        raise ImportProblem(f"Kịch bản có {len(scenes)} cảnh, tối đa {MAX_SCENES}. Hãy chia thành nhiều tập.")
    hook = sentences(scenes[0]["voice"])[0]  # part of scene 1, so it is not read twice
    h1 = re.search(r"(?m)^#\s+(.+)$", head)
    name = title or _meta(text, "Tiêu đề|Title") or (_clean(h1.group(1)) if h1 else "") or hook
    tags = re.findall(r"#[^\s#.,;]+", _meta(text, "Hashtags?|Hashtag"))
    return Script.model_validate({
        "title": name[:117] + "…" if len(name) > 118 else name, "caption": _meta(text, "Mô tả|Caption")[:2000], "hashtags": tags,
        "hook": hook, "scenes": [{"narration": s["voice"], "visual_prompt": s.get("visual") or "-",
                                  "on_screen_text": (s.get("text") or "")[:60] or None} for s in scenes]})
