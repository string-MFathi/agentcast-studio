import re
import shutil
from pathlib import Path
import httpx
from PIL import ImageFont

out_dir = Path("config/fonts")
out_dir.mkdir(parents=True, exist_ok=True)

def is_valid_ttf(p: Path) -> bool:
    try:
        ImageFont.truetype(str(p), size=40)
        return True
    except Exception:
        return False

def fetch_google_font(family_query: str) -> dict[str, str]:
    found = {}
    try:
        url = f"https://fonts.googleapis.com/css2?family={family_query}"
        resp = httpx.get(url, headers={"User-Agent": "Python-urllib/3.11"}, follow_redirects=True, timeout=30)
        for block in resp.text.split("@font-face"):
            w_m = re.search(r"font-weight:\s*(\d+)", block)
            u_m = re.search(r"url\((https://[^)]+\.ttf)\)", block)
            if w_m and u_m:
                found[w_m.group(1)] = u_m.group(1)
    except Exception as e:
        print(f"Font API note ({family_query}): {e}")
    return found

mont = fetch_google_font("Montserrat:wght@700;900")
bebas = fetch_google_font("Bebas+Neue:wght@400")

targets = [
    ("Montserrat-Bold.ttf", mont.get("700"), "/System/Library/Fonts/Supplemental/Arial Bold.ttf"),
    ("Montserrat-Black.ttf", mont.get("900"), "/System/Library/Fonts/Supplemental/Arial Black.ttf"),
    ("BebasNeue-Regular.ttf", bebas.get("400"), "/System/Library/Fonts/Supplemental/Impact.ttf"),
]

for fname, url, mac_fallback in targets:
    dest = out_dir / fname
    ok = False
    if url:
        try:
            r = httpx.get(url, follow_redirects=True, timeout=30)
            if r.status_code == 200 and len(r.content) > 15000:
                dest.write_bytes(r.content)
                if is_valid_ttf(dest):
                    print(f"OK [Google Fonts] -> {fname} ({len(r.content) // 1024} KB)")
                    ok = True
        except Exception as e:
            print(f"Download failed for {fname}: {e}")
    if not ok and Path(mac_fallback).exists():
        shutil.copy2(mac_fallback, dest)
        if is_valid_ttf(dest):
            print(f"OK [macOS System] -> {fname}")
            ok = True
    if not ok:
        raise RuntimeError(f"Could not provision font: {fname}")
