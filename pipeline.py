"""Pipeline: tách tiếng -> nhận dạng (Whisper) -> dịch -> lồng tiếng Việt (Edge TTS)
-> khớp khẩu hình (Wav2Lip, tuỳ chọn) -> xuất mp4."""
import asyncio
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Callable, Dict, List


def sh(cmd, cwd=None) -> str:
    r = subprocess.run([str(c) for c in cmd], cwd=cwd, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"{Path(str(cmd[0])).name} lỗi: {r.stderr[-600:]}")
    return r.stdout


def duration(path) -> float:
    out = sh(["ffprobe", "-v", "error", "-show_entries", "format=duration",
              "-of", "default=nw=1:nk=1", path])
    return float(out.strip())


def has_cuda() -> bool:
    try:
        import torch
        return torch.cuda.is_available()
    except Exception:
        return False


# ---------- 1. Nhận dạng giọng nói ----------
_whisper = None


def transcribe(wav: Path):
    global _whisper
    from faster_whisper import WhisperModel
    if _whisper is None:
        cuda = has_cuda()
        _whisper = WhisperModel(
            os.getenv("WHISPER_MODEL", "large-v3" if cuda else "small"),
            device="cuda" if cuda else "cpu",
            compute_type="float16" if cuda else "int8",
        )
    segs, info = _whisper.transcribe(str(wav), vad_filter=True)
    out = [{"start": s.start, "end": s.end, "text": s.text.strip()} for s in segs if s.text.strip()]
    return out, info.language


# ---------- 2. Dịch sang tiếng Việt ----------
NLLB = {"en": "eng_Latn", "zh": "zho_Hans", "ja": "jpn_Jpan", "ko": "kor_Hang",
        "fr": "fra_Latn", "de": "deu_Latn", "es": "spa_Latn", "ru": "rus_Cyrl",
        "th": "tha_Thai", "id": "ind_Latn", "pt": "por_Latn", "it": "ita_Latn",
        "hi": "hin_Deva", "ar": "arb_Arab"}
_nllb = None


def _translate_nllb(texts: List[str], lang: str) -> List[str]:
    global _nllb
    from transformers import pipeline
    if _nllb is None:
        _nllb = pipeline("translation", model="facebook/nllb-200-distilled-600M",
                         device=0 if has_cuda() else -1)
    res = _nllb(texts, src_lang=NLLB.get(lang, "eng_Latn"), tgt_lang="vie_Latn", max_length=256)
    return [r["translation_text"] for r in res]


def _translate_claude(segs: List[Dict]) -> List[str]:
    import anthropic
    client = anthropic.Anthropic()
    result: List[str] = []
    for k in range(0, len(segs), 40):
        chunk = segs[k:k + 40]
        payload = [{"sec": round(s["end"] - s["start"], 1), "text": s["text"]} for s in chunk]
        prompt = (
            "Dịch các câu thoại sau sang tiếng Việt chuẩn, tự nhiên, để lồng tiếng. "
            "Giữ đúng nghĩa và giọng điệu, diễn đạt ngắn gọn sao cho đọc vừa số giây 'sec'. "
            "Chỉ trả về một mảng JSON các chuỗi, cùng thứ tự và cùng số phần tử.\n\n"
            + json.dumps(payload, ensure_ascii=False)
        )
        msg = client.messages.create(
            model=os.getenv("CLAUDE_MODEL", "claude-sonnet-5-5"),
            max_tokens=8000,
            messages=[{"role": "user", "content": prompt}],
        )
        text = msg.content[0].text
        arr = json.loads(text[text.index("["): text.rindex("]") + 1])
        if len(arr) != len(chunk):
            raise ValueError("Số câu dịch không khớp")
        result += [str(a) for a in arr]
    return result


def translate(segs: List[Dict], lang: str) -> List[Dict]:
    if lang == "vi":
        for s in segs:
            s["vi"] = s["text"]
        return segs
    texts = None
    if os.getenv("ANTHROPIC_API_KEY"):
        try:
            texts = _translate_claude(segs)
        except Exception as e:
            print("Dịch bằng Claude lỗi, chuyển sang NLLB:", e)
    if texts is None:
        texts = _translate_nllb([s["text"] for s in segs], lang)
    for s, t in zip(segs, texts):
        s["vi"] = t
    return segs


# ---------- 3. Lồng tiếng Việt ----------
def synth(segs: List[Dict], voice: str, job_dir: Path, total: float) -> Path:
    import edge_tts
    from pydub import AudioSegment

    track = AudioSegment.silent(duration=int(total * 1000), frame_rate=24000)
    for i, s in enumerate(segs):
        text = s["vi"].strip()
        if not text:
            continue
        mp3, wav = job_dir / f"seg{i}.mp3", job_dir / f"seg{i}.wav"
        asyncio.run(edge_tts.Communicate(text, voice).save(str(mp3)))
        d = duration(mp3)
        slot = max(s["end"] - s["start"], 0.3)
        nxt = segs[i + 1]["start"] if i + 1 < len(segs) else total
        target = max(slot, min(nxt - s["start"], slot * 1.25))
        tempo = min(max(d / target, 1.0), 1.6)
        flt = f"atempo={tempo:.3f}" if tempo > 1.01 else "anull"
        sh(["ffmpeg", "-y", "-i", mp3, "-af", flt, "-ar", "24000", "-ac", "1", wav])
        track = track.overlay(AudioSegment.from_wav(str(wav)), position=int(s["start"] * 1000))
    out = job_dir / "dub.wav"
    track.export(str(out), format="wav")
    return out


# ---------- 4. Khớp khẩu hình ----------
def lipsync_wav2lip(src: Path, dub: Path, out: Path):
    w2l = Path(os.getenv("WAV2LIP_DIR", "Wav2Lip")).resolve()
    ckpt = Path(os.getenv("WAV2LIP_CKPT", str(w2l / "checkpoints" / "wav2lip_gan.pth"))).resolve()
    if not (w2l / "inference.py").exists() or not ckpt.exists():
        raise FileNotFoundError("chưa cài Wav2Lip/checkpoint")
    py = os.getenv("WAV2LIP_PYTHON", sys.executable)
    sh([py, "inference.py", "--checkpoint_path", ckpt, "--face", src.resolve(),
        "--audio", dub.resolve(), "--outfile", out.resolve()], cwd=w2l)


def mux(src: Path, dub: Path, out: Path):
    sh(["ffmpeg", "-y", "-i", src, "-i", dub, "-map", "0:v:0", "-map", "1:a:0",
        "-c:v", "copy", "-c:a", "aac", "-shortest", out])


# ---------- Chạy toàn bộ ----------
def run_pipeline(job_dir: Path, src: Path, voice: str, lipsync: bool,
                 progress: Callable[[int, str], None]) -> str:
    total = duration(src)
    progress(5, "Tách âm thanh")
    wav = job_dir / "audio.wav"
    sh(["ffmpeg", "-y", "-i", src, "-vn", "-ac", "1", "-ar", "16000", wav])

    progress(15, "Nhận dạng giọng nói")
    segs, lang = transcribe(wav)
    if not segs:
        raise RuntimeError("Không phát hiện giọng nói trong video")

    progress(40, "Dịch sang tiếng Việt")
    segs = translate(segs, lang)

    progress(55, "Lồng tiếng Việt")
    dub = synth(segs, voice, job_dir, total)

    out = job_dir / "result.mp4"
    warn = ""
    if lipsync:
        progress(75, "Khớp khẩu hình")
        try:
            lipsync_wav2lip(src, dub, out)
        except Exception as e:
            warn = f"không khớp được khẩu hình: {str(e)[:120]}"
            mux(src, dub, out)
    else:
        progress(85, "Ghép âm thanh")
        mux(src, dub, out)
    return warn
