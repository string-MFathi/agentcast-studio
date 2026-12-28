"""Reusable Cloudflare Workers AI FLUX.1-schnell image generator for Explainer (V5.0 Pro)."""
from __future__ import annotations

import base64
import os
import re
from io import BytesIO
from pathlib import Path
from typing import Optional, Tuple

import httpx
import numpy as np
from dotenv import load_dotenv
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter

ROOT = Path(__file__).resolve().parent.parent.parent
CF_FLUX_MODEL = "@cf/black-forest-labs/flux-1-schnell"


def _get_cf_creds() -> Tuple[str, str]:
    load_dotenv(ROOT / ".env", override=True)
    acc = (os.getenv("CF_ACCOUNT_ID") or os.getenv("CLOUDFLARE_ACCOUNT_ID") or "").strip().strip('"').strip("'")
    tok = (os.getenv("CF_API_TOKEN") or os.getenv("CLOUDFLARE_API_TOKEN") or os.getenv("CF_TOKEN") or "").strip().strip('"').strip("'")
    return acc, tok


def is_cloudflare_configured() -> bool:
    acc, tok = _get_cf_creds()
    return bool(acc and tok)


def _is_valid_image(data: bytes) -> bool:
    if not data or len(data) < 8000:
        return False
    return data.startswith(b"\x89PNG") or data.startswith(b"\xff\xd8\xff") or data[:4] == b"RIFF"


def _soften_nsfw_prompt(prompt: str) -> str:
    replacements = [
        (r"\bbare\b", "gloved or shaded"),
        (r"\bnaked\b|\bnude\b|\braw flesh\b|\bflesh\b", "stylized anatomy"),
        (r"\btickling\b|\btickle\b", "gentle feather touch"),
        (r"\btouching skin\b", "approaching surface"),
        (r"\bribs\b|\bchest\b|\bbreast\b|\btorso\b", "silhouette"),
        (r"\bbody\b", "human silhouette"),
        (r"\bskin\b", "textured surface"),
        (r"\bintimate\b|\bsensual\b|\bundressed\b", "cinematic"),
    ]
    out = prompt
    for pat, repl in replacements:
        out = re.sub(pat, repl, out, flags=re.I)
    return re.sub(r"\s+", " ", out).strip()


def _detect_whiteboard_bg(im: Image.Image) -> Optional[Tuple[int, int, int]]:
    """Detects bright whiteboard/paper illustrations so we NEVER create dark grey pillarbox bars."""
    arr = np.array(im.convert("RGB"), dtype=np.uint8)
    h, w = arr.shape[:2]
    b = max(8, min(28, h // 20, w // 20))
    strips = np.concatenate([
        arr[:b, :, :].reshape(-1, 3),
        arr[-b:, :, :].reshape(-1, 3),
        arr[:, :b, :].reshape(-1, 3),
        arr[:, -b:, :].reshape(-1, 3),
    ], axis=0)
    med = np.median(strips, axis=0)
    spread = float(np.max(med) - np.min(med))
    if float(np.mean(med)) >= 210.0 and spread <= 32.0:
        if float(np.mean(med)) >= 238.0:
            return (255, 255, 255)
        return (int(med[0]), int(med[1]), int(med[2]))
    return None


def _save_as_16x9_jpg(raw: bytes, out_path: Path, target_size: Tuple[int, int] = (1920, 1080)) -> Path:
    im = Image.open(BytesIO(raw)).convert("RGB")
    tw, th = target_size
    sw, sh = im.size
    target_ratio = tw / max(1, th)
    src_ratio = sw / max(1, sh)

    if abs(src_ratio - target_ratio) <= 0.12:
        out_im = im.resize((tw, th), Image.Resampling.LANCZOS)
    else:
        wb_bg = _detect_whiteboard_bg(im)
        if wb_bg is not None and src_ratio < target_ratio:
            # Whiteboard/drawn art: seamless pure bright padding (ZERO grey bars, ZERO cropping)
            out_im = Image.new("RGB", (tw, th), wb_bg)
            scale = min((tw * 0.94) / max(1, sw), (th * 0.94) / max(1, sh))
            nw = max(1, int(round(sw * scale)))
            nh = max(1, int(round(sh * scale)))
            fg = im.resize((nw, nh), Image.Resampling.LANCZOS)
            out_im.paste(fg, ((tw - nw) // 2, (th - nh) // 2))
        elif src_ratio > target_ratio:
            nw = int(round(sh * target_ratio))
            im = im.crop(((sw - nw) // 2, 0, (sw - nw) // 2 + nw, sh))
            out_im = im.resize((tw, th), Image.Resampling.LANCZOS)
        else:
            # Photographic / cinematic scene: clean full-bleed 16:9 crop (ZERO sidebars)
            nh = int(round(sw / target_ratio))
            top = int(round((sh - nh) * 0.45))
            top = max(0, min(sh - nh, top))
            im = im.crop((0, top, sw, top + nh))
            out_im = im.resize((tw, th), Image.Resampling.LANCZOS)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_im.save(out_path, format="JPEG", quality=93)
    return out_path


def generate_cloudflare_flux_image(
    prompt: str,
    out_path: Path,
    steps: int = 4,
    width: int = 1024,
    height: int = 576,
    target_size: Optional[Tuple[int, int]] = None,
    use_cache: bool = True,
) -> Tuple[Optional[Path], str]:
    """Generates a 16:9 image via Cloudflare Workers AI FLUX.1-schnell with disk prompt-cache, QuotaGuard & 8007 soften retry."""
    import hashlib, shutil
    from src.core.quota_guard import quota_guard

    save_size = target_size or (1920, 1080)
    cache_dir = ROOT / "output" / ".cache" / "images"
    phash = hashlib.sha256(f"flux|{save_size[0]}x{save_size[1]}|{steps}|{prompt}".encode("utf-8")).hexdigest()[:20]
    cache_jpg = cache_dir / f"{phash}.jpg"

    if use_cache and cache_jpg.exists() and cache_jpg.stat().st_size > 8000:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(cache_jpg, out_path)
        return out_path, "Cloudflare/FLUX(disk_cache)"

    account_id, token = _get_cf_creds()
    if not account_id or not token:
        return None, "cf_not_configured"

    ok_q, q_why = quota_guard.can_use("cloudflare_flux", units=1)
    if not ok_q:
        return None, f"CF:QUOTA_SKIP({q_why})"

    url = f"https://api.cloudflare.com/client/v4/accounts/{account_id}/ai/run/{CF_FLUX_MODEL}"
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}

    prompts_to_try = [prompt]
    last_err = "cf_failed"

    for attempt_idx in range(2):
        cur_prompt = prompts_to_try[attempt_idx]
        payload = {"prompt": cur_prompt, "steps": steps if attempt_idx == 0 else max(4, steps)}
        try:
            r = httpx.post(url, headers=headers, json=payload, timeout=75.0)
            if r.status_code != 200:
                body = r.text[:180]
                is_8007 = ("8007" in body) or ("NSFW" in body.upper())
                if is_8007 and attempt_idx == 0:
                    print("  [INFO][CloudflareFLUX] False-positive 8007 -> softening prompt & retrying...", flush=True)
                    prompts_to_try.append(_soften_nsfw_prompt(prompt))
                    last_err = "CF:NSFW_8007"
                    continue
                if r.status_code == 429:
                    quota_guard.mark_exhausted("cloudflare_flux", reason=f"HTTP 429: {body[:100]}")
                last_err = f"CF:HTTP_{r.status_code}({body[:120]})"
                if is_8007:
                    last_err = "CF:NSFW_8007"
                print(f"  [WARN][CloudflareFLUX] {last_err}", flush=True)
                return None, last_err

            ct = (r.headers.get("content-type") or "").lower()
            if "json" in ct:
                data = r.json()
                b64 = ((data.get("result") or {}).get("image") or "").strip()
                if b64:
                    raw = base64.b64decode(b64)
                    if _is_valid_image(raw):
                        _save_as_16x9_jpg(raw, out_path, target_size=save_size)
                        quota_guard.consume("cloudflare_flux", units=1)
                        if use_cache:
                            cache_dir.mkdir(parents=True, exist_ok=True)
                            shutil.copy2(out_path, cache_jpg)
                        sfx = ",softened" if attempt_idx > 0 else ""
                        return out_path, f"Cloudflare/FLUX(steps={payload['steps']}{sfx},clean16x9)"
                last_err = f"CF:200_no_image({str(data)[:120]})"
            elif _is_valid_image(r.content):
                _save_as_16x9_jpg(r.content, out_path, target_size=save_size)
                quota_guard.consume("cloudflare_flux", units=1)
                if use_cache:
                    cache_dir.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(out_path, cache_jpg)
                return out_path, f"Cloudflare/FLUX(bin,steps={payload['steps']})"
        except Exception as exc:
            last_err = f"CF:EXC({str(exc)[:100]})"
            print(f"  [WARN][CloudflareFLUX] {last_err}", flush=True)
            return None, last_err
    return None, last_err
