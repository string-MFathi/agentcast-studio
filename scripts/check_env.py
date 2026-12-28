import os
import shutil
import subprocess
import sys
from pathlib import Path

def find_binary(name: str):
    local_bin = Path("bin") / name
    if local_bin.exists() and os.access(local_bin, os.X_OK):
        return str(local_bin.resolve())
    return shutil.which(name)

def main():
    print("=== sea-youtube-ai-agent Environment Check ===\n")
    print(f"Python : {sys.version.split()[0]} ({sys.executable})")

    ffmpeg = find_binary("ffmpeg")
    ffprobe = find_binary("ffprobe")
    print(f"FFmpeg : {'OK -> ' + ffmpeg if ffmpeg else 'MISSING'}")
    print(f"FFprobe: {'OK -> ' + ffprobe if ffprobe else 'MISSING'}")

    if ffmpeg:
        enc = subprocess.run([ffmpeg, "-hide_banner", "-encoders"], capture_output=True, text=True).stdout
        print(f"VideoToolbox: {'OK (Hardware)' if 'h264_videotoolbox' in enc else 'Software (libx264)'}")
        flt = subprocess.run([ffmpeg, "-hide_banner", "-filters"], capture_output=True, text=True).stdout
        for f in ["lut3d", "loudnorm", "zoompan", "xfade", "drawtext"]:
            print(f"Filter [{f:8s}]: {'OK' if f in flt else 'MISSING'}")

    print("\n--- Arabic Fonts ---")
    for font in ["config/fonts/Cairo-Bold.ttf", "config/fonts/Cairo-Black.ttf"]:
        p = Path(font)
        ok = p.exists() and p.stat().st_size > 50000
        print(f"{'OK' if ok else 'MISSING'} -> {font} ({p.stat().st_size // 1024 if p.exists() else 0} KB)")

    print("\n--- Python Packages ---")
    packages = [
        ("langgraph", "LangGraph"),
        ("openai", "OpenAI SDK"),
        ("cv2", "OpenCV"),
        ("scenedetect", "PySceneDetect"),
        ("librosa", "Librosa"),
        ("onnxruntime", "ONNX Runtime 1.19.2"),
        ("rembg", "Rembg"),
        ("arabic_reshaper", "Arabic Reshaper"),
        ("bidi", "Python-Bidi"),
    ]
    for mod, label in packages:
        try:
            __import__(mod)
            print(f"OK      -> {label}")
        except Exception as e:
            print(f"MISSING -> {label} ({e})")

if __name__ == "__main__":
    main()
