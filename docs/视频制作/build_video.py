# encoding: utf-8
"""合成挑战杯演示视频：裁剪录屏 + 旁白 + 时间轴字幕 + 片头片尾。"""
import json
import subprocess
from pathlib import Path

WORK = Path("E:/现代信息/_github_push/video_work")
VID = WORK / "videos"
AUD = WORK / "audio"
OUT = WORK / "final"
OUT.mkdir(parents=True, exist_ok=True)

NARR = json.loads((WORK / "narration.json").read_text(encoding="utf-8"))
RECS = json.loads((WORK / "record_result.json").read_text(encoding="utf-8"))
DUR = {n["name"]: float(subprocess.check_output(
    ["ffprobe", "-v", "error", "-show_entries", "format=duration",
     "-of", "csv=p=0", n["file"]]).decode().strip()) for n in NARR}


def run(cmd, quiet=True):
    if quiet:
        cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y"] + cmd
    else:
        cmd = ["ffmpeg", "-y"] + cmd
    subprocess.run(cmd, check=True)


def srt_time(sec):
    h = int(sec // 3600); m = int((sec % 3600) // 60)
    s = sec % 60
    return f"{h:02d}:{m:02d}:{s:06.3f}".replace(".", ",")


def split_text(text, maxlen=18):
    """按标点切成字幕短句，保留标点。"""
    parts, cur = [], ""
    for ch in text:
        cur += ch
        if ch in "。！？；，" and len(cur) >= 8:
            parts.append(cur)
            cur = ""
    if cur:
        parts.append(cur)
    # 过长的再按长度切
    out = []
    for p in parts:
        while len(p) > maxlen:
            out.append(p[:maxlen]); p = p[maxlen:]
        if p: out.append(p)
    return [p for p in out if p.strip()]


def build_srt():
    """按每段旁白时长，把文案均分到短句，生成整条时间轴的 SRT。"""
    entries = []
    t = 0.0
    for n in NARR:
        lines = split_text(n["text"])
        d = DUR[n["name"]]
        step = d / len(lines)
        for i, line in enumerate(lines):
            start = t + i * step + 0.12
            end = t + (i + 1) * step - 0.12
            entries.append((start, end, line.strip()))
        t += d
    srt = "\n".join(
        f"{i}\n{srt_time(a)} --> {srt_time(b)}\n{txt}\n"
        for i, (a, b, txt) in enumerate(entries, 1)
    )
    p = WORK / "subtitle.srt"
    p.write_text(srt, encoding="utf-8")
    print(f"SRT: {len(entries)} 条, 总时长 {t:.1f}s")
    return p, t


def main():
    srt, total = build_srt()

    # 1) 每段录屏：从末尾倒推裁剪到旁白时长（保留箭头画面）
    clips = []
    for n in NARR:
        name = n["name"]
        src = next(r["file"] for r in RECS if r["name"] == name)
        d = DUR[name]
        # ffmpeg 从末尾取 d 秒：用 -sseof
        dst = OUT / f"{name}.mp4"
        run(["-sseof", f"-{d+0.2}", "-i", src, "-t", f"{d}",
             "-vf", "scale=1440:900:force_original_aspect_ratio=decrease,"
                    "pad=1440:900:(ow-iw)/2:(oh-ih)/2,setsar=1,fps=25",
             "-c:v", "libx264", "-preset", "veryfast", "-crf", "22",
             "-an", str(dst)])
        clips.append(dst)
        print(f"clip {name}: {d:.1f}s")

    # 2) 拼接视频
    listfile = OUT / "clips.txt"
    listfile.write_text("".join(f"file '{p.as_posix()}'\n" for p in clips), encoding="utf-8")
    video_only = OUT / "video_only.mp4"
    run(["-f", "concat", "-safe", "0", "-i", str(listfile),
         "-c", "copy", str(video_only)])

    # 3) 拼接音频（段间无空隙）
    alist = OUT / "audio.txt"
    alist.write_text("".join(
        f"file '{(AUD / (n['name'] + '.mp3')).as_posix()}'\n" for n in NARR),
        encoding="utf-8")
    audio = OUT / "narration_all.mp3"
    run(["-f", "concat", "-safe", "0", "-i", str(alist), "-c", "copy", str(audio)])

    # 4) 合成：视频 + 音频 + 字幕（ASS 样式：白色描边，底部居中，不遮挡关键区域）
    ass = OUT / "subtitle.ass"
    run(["-i", str(srt), str(ass)])
    # 调整 ASS 样式
    txt = ass.read_text(encoding="utf-8")
    txt = txt.replace("PlayResX: 384", "PlayResX: 1440").replace("PlayResY: 288", "PlayResY: 900")
    for line in txt.splitlines():
        if line.startswith("Style: Default"):
            old = line
            new = ("Style: Default,Microsoft YaHei,34,&H00FFFFFF,&H000000FF,&H00000000,"
                   "&H90000000,0,0,0,0,100,100,0,0,1,3,2,2,30,30,40,1")
            txt = txt.replace(old, new)
            break
    ass.write_text(txt, encoding="utf-8")

    final = Path("E:/现代信息/agri-smart-platform/慧眼农诊_挑战杯演示宣传视频.mp4")
    run(["-i", str(video_only), "-i", str(audio),
         "-vf", f"ass='{ass.as_posix()}'",
         "-c:v", "libx264", "-preset", "medium", "-crf", "21",
         "-c:a", "aac", "-b:a", "192k",
         "-shortest", "-movflags", "+faststart", str(final)])

    print("FINAL", final)
    print("duration", subprocess.check_output([
        "ffprobe", "-v", "error", "-show_entries", "format=duration",
        "-of", "csv=p=0", str(final)]).decode().strip())
    print("size", final.stat().st_size)


if __name__ == "__main__":
    main()
