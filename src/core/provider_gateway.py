"""Unified Provider Resilience Gateway (LiteLLM + FreeLLMAPI + Ollama + TTS/Image Fallbacks + Cache)."""
from __future__ import annotations
import logging

logger = logging.getLogger(__name__)

import hashlib
import json
import os
import re
import shutil
import socket
import subprocess
import time
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple
from urllib.parse import urlparse

import litellm
from PIL import Image, ImageDraw

from src.core.blueprints import load_blueprint
from src.core.episodic_memory import format_memory_prompt_context
from src.core.quota_guard import QuotaGuard, quota_guard

litellm.suppress_debug_info = True
litellm.drop_params = True

ROOT = Path(__file__).resolve().parent.parent.parent
LLM_CACHE_DIR = ROOT / "output" / ".cache" / "llm"
IMAGE_CACHE_DIR = ROOT / "output" / ".cache" / "images"

DEFAULT_LLM_CHAIN: List[str] = ["freellmapi", "gemini", "mistral", "groq", "openrouter", "ollama"]

# Approximate per-1M token USD rates for offline cost estimation fallback
_FALLBACK_TOKEN_RATES_USD_PER_M: Dict[str, Tuple[float, float]] = {
    "freellmapi": (0.0, 0.0),
    "ollama": (0.0, 0.0),
    "gemini": (0.075, 0.30),
    "mistral": (2.00, 6.00),
    "groq": (0.59, 0.79),
    "openrouter": (0.10, 0.40),
}


def _tcp_reachable(url: str, timeout: float = 0.6) -> bool:
    """Fast local port probe so offline FreeLLMAPI / Ollama fail in milliseconds."""
    try:
        parsed = urlparse(url)
        host = parsed.hostname or "127.0.0.1"
        if host not in ("127.0.0.1", "localhost", "0.0.0.0", "::1"):
            return True
        port = parsed.port or (443 if parsed.scheme == "https" else 80)
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except Exception:
        return False


def parse_json_resilient(raw_txt: str) -> Optional[Dict[str, Any]]:
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", (raw_txt or "").strip(), flags=re.I).strip()
    no_trailing = re.sub(r",\s*([}\]])", r"\1", cleaned)
    for cand in (cleaned, no_trailing):
        try:
            obj = json.loads(cand, strict=False)
            if isinstance(obj, dict):
                return obj
        except Exception:
            logger.debug("Suppressed non-fatal exception", exc_info=True)
    dec = json.JSONDecoder(strict=False)
    for m in re.finditer(r"\{", no_trailing):
        try:
            obj, _ = dec.raw_decode(no_trailing[m.start():])
            if isinstance(obj, dict):
                return obj
        except Exception:
            continue
    try:
        import json_repair
        obj = json_repair.loads(no_trailing)
        if isinstance(obj, dict):
            return obj
    except Exception:
        logger.debug("Suppressed non-fatal exception", exc_info=True)
    return None


def estimate_llm_cost_usd(provider: str, prompt_tokens: int, completion_tokens: int, resp: Any = None) -> float:
    if provider in ("freellmapi", "ollama"):
        return 0.0
    if resp is not None:
        try:
            c = float(litellm.completion_cost(completion_response=resp))
            if c >= 0:
                return round(c, 6)
        except Exception:
            logger.debug("Suppressed non-fatal exception", exc_info=True)
    in_r, out_r = _FALLBACK_TOKEN_RATES_USD_PER_M.get(provider, (0.15, 0.60))
    return round((prompt_tokens * in_r + completion_tokens * out_r) / 1_000_000.0, 6)


def _llm_cache_path(prompt: str, system_prompt: str, expect_json: bool) -> Path:
    h = hashlib.sha256(f"{system_prompt}||json={expect_json}||{prompt}".encode("utf-8")).hexdigest()[:24]
    return LLM_CACHE_DIR / f"{h}.json"


def _read_llm_cache(cache_p: Path, ttl_sec: int) -> Optional[Tuple[Any, str]]:
    if not cache_p.exists():
        return None
    try:
        age = time.time() - cache_p.stat().st_mtime
        if ttl_sec > 0 and age > ttl_sec:
            return None
        payload = json.loads(cache_p.read_text(encoding="utf-8"))
        return payload["result"], f"cache({payload.get('model', 'unknown')})"
    except Exception:
        return None


def _write_llm_cache(cache_p: Path, result: Any, model_label: str) -> None:
    try:
        cache_p.parent.mkdir(parents=True, exist_ok=True)
        cache_p.write_text(
            json.dumps({"model": model_label, "result": result, "ts": time.time()}, ensure_ascii=False),
            encoding="utf-8",
        )
    except Exception:
        logger.debug("Suppressed non-fatal exception", exc_info=True)


def enrich_prompt_with_memory_and_blueprint(
    prompt: str,
    channel_key: Optional[str] = None,
    blueprint_id: Optional[str] = None,
) -> str:
    """Live wiring for Skill #8 (Episodic Memory) + Skill #10 (Reusable Blueprints)."""
    sections: List[str] = []
    if blueprint_id:
        try:
            bp = load_blueprint(blueprint_id)
            guards = bp.get("guardrails") or []
            if guards:
                sections.append(
                    f"[Channel Blueprint: {bp.get('blueprint_id')} | Min Critic Score: {bp.get('critic_min_score', 80)}]\n"
                    + "\n".join(f"- {g}" for g in guards)
                )
        except Exception:
            logger.debug("Suppressed non-fatal exception", exc_info=True)
    if channel_key:
        try:
            mem = format_memory_prompt_context(channel_key, limit=5)
            if mem and mem.strip():
                sections.append(mem.strip())
        except Exception:
            logger.debug("Suppressed non-fatal exception", exc_info=True)
    if not sections:
        return prompt
    return "\n\n".join(sections) + "\n\n" + prompt


def _resolve_chain(blueprint_id: Optional[str], custom_chain: Optional[Sequence[str]]) -> List[str]:
    if custom_chain:
        base = [str(p).strip().lower() for p in custom_chain if str(p).strip()]
    elif blueprint_id:
        try:
            bp = load_blueprint(blueprint_id)
            bp_chain = [str(p).strip().lower() for p in (bp.get("llm_chain") or []) if str(p).strip()]
            base = bp_chain + [p for p in DEFAULT_LLM_CHAIN if p not in bp_chain]
        except Exception:
            base = list(DEFAULT_LLM_CHAIN)
    else:
        env_chain = (os.getenv("AGENTCAST_LLM_CHAIN") or "").strip()
        if env_chain:
            base = [p.strip().lower() for p in env_chain.split(",") if p.strip()]
        else:
            base = list(DEFAULT_LLM_CHAIN)

    disabled = {
        p.strip().lower()
        for p in (os.getenv("AGENTCAST_SIMULATE_DOWN_PROVIDERS") or "").split(",")
        if p.strip()
    }
    return [p for p in base if p not in disabled]


def _record_telemetry(
    agent_name: str,
    model_label: str,
    prompt_tokens: int,
    completion_tokens: int,
    latency_ms: int,
    cost_usd: float,
    status: str = "ok",
) -> None:
    try:
        from src.core.observability import record_llm_event_local
        record_llm_event_local(
            agent_name=agent_name,
            model_name=model_label,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            latency_ms=latency_ms,
            cost_usd=cost_usd,
            status=status,
        )
    except Exception:
        logger.debug("Suppressed non-fatal exception", exc_info=True)
    if os.getenv("AGENTCAST_OBS_OFFLINE", "0") == "1":
        return
    try:
        from src.db.postgres_store import log_llm_telemetry
        log_llm_telemetry(
            run_id=None,
            agent_name=agent_name,
            model_name=model_label,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            latency_ms=latency_ms,
            cost_usd=cost_usd,
            status=status,
        )
    except Exception:
        logger.debug("Suppressed non-fatal exception", exc_info=True)


def _call_single_provider_litellm(
    provider: str,
    messages: List[Dict[str, str]],
    expect_json: bool,
    temperature: float,
    max_tokens: int,
) -> Tuple[str, str, int, int, float]:
    """Dispatches a single provider through LiteLLM and returns (text, model_label, p_tok, c_tok, cost_usd)."""
    common: Dict[str, Any] = {
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
        "num_retries": 0,
    }
    if expect_json:
        common["response_format"] = {"type": "json_object"}

    if provider == "freellmapi":
        base = (os.getenv("FREELM_BASE_URL") or os.getenv("FREELLM_BASE_URL") or "http://127.0.0.1:3001/v1").rstrip("/")
        if not _tcp_reachable(base, timeout=0.6):
            raise ConnectionError(f"FreeLLMAPI unreachable at {base}")
        key = (os.getenv("FREELM_API_KEY") or os.getenv("FREELLM_API_KEY") or "local-key").strip()
        model = (os.getenv("FREELM_DEFAULT_MODEL") or os.getenv("FREELLM_MODEL") or "auto").strip()
        resp = litellm.completion(
            model=f"openai/{model}",
            api_base=base,
            api_key=key,
            timeout=55.0,
            **common,
        )
        label = f"FreeLLM({model})"

    elif provider == "gemini":
        try:
            from dotenv import load_dotenv
            load_dotenv(ROOT / ".env", override=False)
        except Exception:
            logger.debug("Suppressed non-fatal exception", exc_info=True)
        gem_key = (os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY") or "").strip()
        if not gem_key:
            raise ValueError("GEMINI_API_KEY not configured")
        candidates = [
            "gemini-2.5-flash-lite",
            "gemini-flash-lite-latest",
            os.getenv("DIRECTOR_MODEL") or "gemini-2.5-flash",
            "gemini-2.5-flash",
            "gemini-2.0-flash",
        ]
        seen: List[str] = []
        for c in candidates:
            cm = c.strip()
            if cm and cm not in seen:
                seen.append(cm)
        last_exc: Optional[Exception] = None
        resp = None
        label = ""
        for m in seen:
            try:
                resp = litellm.completion(
                    model=f"gemini/{m}",
                    api_key=gem_key,
                    timeout=90.0,
                    **common,
                )
                label = f"Gemini/{m}"
                break
            except Exception as exc:
                last_exc = exc
                err_s = str(exc).lower()
                if "429" in err_s and ("quota" in err_s or "resource_exhausted" in err_s or "daily" in err_s):
                    raise RuntimeError(f"429_RPD_EXHAUSTED: {exc}") from exc
                continue
        if resp is None:
            raise last_exc or RuntimeError("All Gemini models failed")

    elif provider == "mistral":
        key = (os.getenv("MISTRAL_API_KEY") or "").strip()
        if not key:
            raise ValueError("MISTRAL_API_KEY not configured")
        model = os.getenv("MISTRAL_MODEL", "mistral-large-latest").strip()
        resp = litellm.completion(
            model=f"mistral/{model}",
            api_key=key,
            timeout=90.0,
            **{**common, "max_tokens": min(max_tokens, 8000)},
        )
        label = f"Mistral/{model}"

    elif provider == "groq":
        key = (os.getenv("GROQ_API_KEY") or "").strip()
        if not key:
            raise ValueError("GROQ_API_KEY not configured")
        model = os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile").strip()
        resp = litellm.completion(
            model=f"groq/{model}",
            api_key=key,
            timeout=60.0,
            **{**common, "max_tokens": min(max_tokens, 8000)},
        )
        label = f"Groq/{model}"

    elif provider == "openrouter":
        key = (os.getenv("OPENROUTER_API_KEY") or "").strip()
        if not key:
            raise ValueError("OPENROUTER_API_KEY not configured")
        model = os.getenv("OPENROUTER_MODEL", "google/gemini-2.0-flash-001").strip()
        resp = litellm.completion(
            model=f"openrouter/{model}",
            api_key=key,
            timeout=90.0,
            **{**common, "max_tokens": min(max_tokens, 8000)},
        )
        label = f"OpenRouter/{model}"

    elif provider == "ollama":
        base = (os.getenv("OLLAMA_BASE_URL") or "http://127.0.0.1:11434").rstrip("/")
        if not _tcp_reachable(base, timeout=0.6):
            raise ConnectionError(f"Ollama unreachable at {base}")
        model = (os.getenv("OLLAMA_MODEL") or "llama3.1:8b").strip()
        ollama_common = dict(common)
        if expect_json:
            ollama_common["format"] = "json"
            ollama_common.pop("response_format", None)
        resp = litellm.completion(
            model=f"ollama/{model}",
            api_base=base,
            timeout=120.0,
            **ollama_common,
        )
        label = f"Ollama/{model}"

    else:
        raise ValueError(f"Unknown LLM provider: {provider}")

    txt = (resp.choices[0].message.content or "").strip()
    usage = getattr(resp, "usage", None)
    p_tok = int(getattr(usage, "prompt_tokens", 0) or 0)
    c_tok = int(getattr(usage, "completion_tokens", 0) or 0)
    cost = estimate_llm_cost_usd(provider, p_tok, c_tok, resp=resp)
    return txt, label, p_tok, c_tok, cost


def call_llm_resilient(
    prompt: str,
    agent_name: str,
    *,
    system_prompt: str = "",
    expect_json: bool = True,
    temperature: float = 0.4,
    max_tokens: int = 8192,
    blueprint_id: Optional[str] = None,
    channel_key: Optional[str] = None,
    provider_chain: Optional[Sequence[str]] = None,
    use_cache: bool = False,
    cache_ttl_sec: int = 86400,
    guard: Optional[QuotaGuard] = None,
    custom_invoker: Optional[Callable[[str, List[Dict[str, str]], bool, float, int], Tuple[str, str, int, int, float]]] = None,
) -> Tuple[Any, str]:
    """
    Unified LiteLLM Resilience Gateway:
    - Applies Blueprint guardrails + Episodic Memory (optional)
    - Checks disk cache (optional)
    - Checks daily QuotaGuard before every provider attempt
    - Fails over cleanly across FreeLLMAPI -> Gemini -> Mistral -> Groq -> OpenRouter -> Ollama
    - Auto-marks exhausted providers on 429 RPD so subsequent calls skip them immediately
    """
    active_guard = guard or quota_guard
    final_prompt = enrich_prompt_with_memory_and_blueprint(prompt, channel_key=channel_key, blueprint_id=blueprint_id)

    cache_p = _llm_cache_path(final_prompt, system_prompt, expect_json)
    if use_cache:
        cached = _read_llm_cache(cache_p, ttl_sec=cache_ttl_sec)
        if cached is not None:
            return cached

    messages: List[Dict[str, str]] = []
    if system_prompt:
        messages.append({"role": "system", "content": system_prompt})
    messages.append({"role": "user", "content": final_prompt})

    chain = _resolve_chain(blueprint_id=blueprint_id, custom_chain=provider_chain)
    invoker = custom_invoker or _call_single_provider_litellm
    errors: List[str] = []
    t0 = time.time()

    for provider in chain:
        allowed, reason = active_guard.can_use(provider, units=1)
        if not allowed:
            errors.append(f"{provider}: skipped ({reason})")
            continue

        try:
            txt, label, p_tok, c_tok, cost = invoker(provider, messages, expect_json, temperature, max_tokens)
            if expect_json:
                parsed = parse_json_resilient(txt)
                if parsed is None:
                    errors.append(f"{provider}: invalid JSON response")
                    continue
                result: Any = parsed
            else:
                if not txt:
                    errors.append(f"{provider}: empty text response")
                    continue
                result = txt

            active_guard.consume(provider, units=1, tokens=p_tok + c_tok, cost_usd=cost)
            _record_telemetry(
                agent_name=agent_name,
                model_label=label,
                prompt_tokens=p_tok,
                completion_tokens=c_tok,
                latency_ms=int((time.time() - t0) * 1000),
                cost_usd=cost,
                status="ok",
            )
            if use_cache:
                _write_llm_cache(cache_p, result, label)
            return result, label

        except Exception as exc:
            err_s = str(exc)
            errors.append(f"{provider}: {err_s[:110]}")
            low = err_s.lower()
            if "429_rpd_exhausted" in low or ("429" in low and ("daily" in low or "quota" in low or "resource_exhausted" in low)):
                active_guard.mark_exhausted(provider, reason=err_s[:140])

    _record_telemetry(
        agent_name=agent_name,
        model_label="ALL_FAILED",
        prompt_tokens=0,
        completion_tokens=0,
        latency_ms=int((time.time() - t0) * 1000),
        cost_usd=0.0,
        status="error",
    )
    raise RuntimeError("All LLM providers in fallback chain failed: " + " | ".join(errors[:8]))


# ---------------------------------------------------------------------------
# Unified TTS Fallback Adapter (Gemini TTS -> Edge-TTS -> Local Piper/macOS say)
# ---------------------------------------------------------------------------
def _synthesize_local_offline_tts(text: str, out_mp3: Path, lang: str = "en") -> Tuple[Path, str]:
    out_mp3.parent.mkdir(parents=True, exist_ok=True)
    ffmpeg_bin = shutil.which("ffmpeg") or str(ROOT / "bin" / "ffmpeg")

    # 1) Try Piper CLI if installed
    piper_bin = shutil.which("piper")
    piper_model = (os.getenv("PIPER_VOICE_MODEL") or "").strip()
    if piper_bin and piper_model and Path(piper_model).exists():
        wav_tmp = out_mp3.with_suffix(".piper.wav")
        subprocess.run([piper_bin, "--model", piper_model, "--output_file", str(wav_tmp)], input=text, text=True, check=True)
        subprocess.run([ffmpeg_bin, "-y", "-i", str(wav_tmp), "-c:a", "libmp3lame", "-q:a", "4", str(out_mp3)], capture_output=True, check=True)
        wav_tmp.unlink(missing_ok=True)
        return out_mp3, "local:piper"

    # 2) macOS built-in `say` CLI (zero network dependency)
    say_bin = shutil.which("say")
    if say_bin:
        aiff_tmp = out_mp3.with_suffix(".say.aiff")
        voice = "Majed" if lang.startswith("ar") else "Samantha"
        cmd = [say_bin, "-o", str(aiff_tmp), text]
        res = subprocess.run([say_bin, "-v", voice, "-o", str(aiff_tmp), text], capture_output=True)
        if res.returncode != 0 or not aiff_tmp.exists():
            subprocess.run(cmd, capture_output=True, check=True)
            voice = "default"
        subprocess.run([ffmpeg_bin, "-y", "-i", str(aiff_tmp), "-c:a", "libmp3lame", "-q:a", "4", str(out_mp3)], capture_output=True, check=True)
        aiff_tmp.unlink(missing_ok=True)
        return out_mp3, f"local:macos_say({voice})"

    raise RuntimeError("No local offline TTS binary available (install piper or run on macOS).")


def synthesize_tts_resilient(
    text: str,
    out_mp3: Path,
    *,
    lang: str = "en",
    playlist_key: str = "strange_but_true",
    guard: Optional[QuotaGuard] = None,
) -> Tuple[Path, str]:
    """Unified TTS adapter: Cache -> Primary Cloud TTS -> Edge-TTS -> Local Offline TTS."""
    active_guard = guard or quota_guard
    if out_mp3.exists() and out_mp3.stat().st_size > 2048:
        return out_mp3, "cache:mp3"

    errors: List[str] = []

    # 1) Arabic ShortsStudio primary: Gemini Saudi TTS (guarded by quota_guard)
    if lang.startswith("ar"):
        ok_gem, why_gem = active_guard.can_use("gemini_tts")
        if ok_gem:
            try:
                from src.shorts_studio.shorts_video_engine import _synthesize_gemini_saudi_mp3
                if _synthesize_gemini_saudi_mp3(text, "shorts_studio", out_mp3):
                    active_guard.consume("gemini_tts", units=1)
                    return out_mp3, "gemini_tts"
                errors.append("gemini_tts: returned False")
            except Exception as exc:
                errors.append(f"gemini_tts: {str(exc)[:100]}")
        else:
            errors.append(f"gemini_tts: skipped ({why_gem})")

    # 2) Edge-TTS fallback (English or Arabic)
    ok_edge, why_edge = active_guard.can_use("edge_tts")
    if ok_edge:
        try:
            if lang.startswith("en"):
                from src.explainer.voice_engine import synthesize_english_scene_audio
                synthesize_english_scene_audio(text, out_mp3, playlist_key=playlist_key)
                active_guard.consume("edge_tts", units=1)
                return out_mp3, "edge_tts(en)"
            else:
                import asyncio, edge_tts
                async def _ar_edge():
                    comm = edge_tts.Communicate(text=text, voice="ar-SA-HamedNeural", rate="+2%")
                    await comm.save(str(out_mp3))
                out_mp3.parent.mkdir(parents=True, exist_ok=True)
                asyncio.run(_ar_edge())
                if out_mp3.exists() and out_mp3.stat().st_size > 1024:
                    active_guard.consume("edge_tts", units=1)
                    return out_mp3, "edge_tts(ar-SA)"
        except Exception as exc:
            errors.append(f"edge_tts: {str(exc)[:100]}")
    else:
        errors.append(f"edge_tts: skipped ({why_edge})")

    # 3) Local Offline TTS emergency fallback
    try:
        p, prov = _synthesize_local_offline_tts(text, out_mp3, lang=lang)
        active_guard.consume("local_tts", units=1)
        return p, prov
    except Exception as exc:
        errors.append(f"local_tts: {str(exc)[:100]}")

    raise RuntimeError("All TTS providers failed: " + " | ".join(errors))


# ---------------------------------------------------------------------------
# Unified Image Fallback Adapter (Prompt Cache -> Cloudflare FLUX -> Local Graphic)
# ---------------------------------------------------------------------------
def _render_procedural_fallback_image(
    prompt: str,
    out_path: Path,
    size: Tuple[int, int] = (1920, 1080),
    theme: str = "dark",
) -> Path:
    """Deterministic zero-text procedural graphic fallback so image API outages never crash rendering."""
    w, h = size
    seed = int(hashlib.sha256(prompt.encode("utf-8")).hexdigest()[:8], 16)
    img = Image.new("RGB", (w, h), (10, 16, 28) if theme == "dark" else (248, 245, 238))
    draw = ImageDraw.Draw(img)

    if theme == "dark":
        c1 = (12 + (seed % 20), 22 + ((seed >> 4) % 28), 44 + ((seed >> 8) % 36))
        c2 = (30 + ((seed >> 12) % 45), 70 + ((seed >> 16) % 60), 115 + ((seed >> 20) % 70))
    else:
        c1 = (246, 242, 234)
        c2 = (224, 233, 236)

    for y in range(0, h, 4):
        t = y / max(1, h - 1)
        col = tuple(int(c1[i] * (1 - t) + c2[i] * t) for i in range(3))
        draw.rectangle([0, y, w, min(h, y + 4)], fill=col)

    # Geometric rings / grid motifs (purely visual, no gibberish text)
    accent = (56, 189, 248) if theme == "dark" else (14, 58, 64)
    cx = int(w * (0.3 + ((seed % 40) / 100.0)))
    cy = int(h * (0.35 + (((seed >> 6) % 30) / 100.0)))
    for rad in (120, 210, 320, 440):
        draw.ellipse([cx - rad, cy - rad, cx + rad, cy + rad], outline=accent, width=3)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, format="JPEG", quality=92)
    return out_path


def generate_image_resilient(
    prompt: str,
    out_path: Path,
    *,
    theme: str = "dark",
    size: Tuple[int, int] = (1920, 1080),
    use_cache: bool = True,
    allow_local_fallback: bool = True,
    guard: Optional[QuotaGuard] = None,
) -> Tuple[Optional[Path], str]:
    """Unified Image Adapter: Prompt-Hash Cache -> Cloudflare FLUX (Quota Guarded) -> Procedural Local Graphic."""
    active_guard = guard or quota_guard
    phash = hashlib.sha256(f"{theme}|{size[0]}x{size[1]}|{prompt}".encode("utf-8")).hexdigest()[:20]
    cache_jpg = IMAGE_CACHE_DIR / f"{phash}.jpg"

    if use_cache and cache_jpg.exists() and cache_jpg.stat().st_size > 8000:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(cache_jpg, out_path)
        return out_path, "cache:image"

    if os.getenv("DISABLE_AI_IMAGES", "false").lower() not in ("1", "true", "yes"):
        ok_cf, why_cf = active_guard.can_use("cloudflare_flux")
        if ok_cf:
            try:
                from src.explainer.cf_image_gen import generate_cloudflare_flux_image, is_cloudflare_configured
                if is_cloudflare_configured():
                    p, status = generate_cloudflare_flux_image(prompt, out_path, target_size=size)
                    if p and p.exists():
                        active_guard.consume("cloudflare_flux", units=1)
                        if use_cache:
                            IMAGE_CACHE_DIR.mkdir(parents=True, exist_ok=True)
                            shutil.copy2(p, cache_jpg)
                        return p, f"cloudflare_flux({status})"
            except Exception:
                logger.debug("Suppressed non-fatal exception", exc_info=True)

    if allow_local_fallback:
        p = _render_procedural_fallback_image(prompt, out_path, size=size, theme=theme)
        active_guard.consume("local_image", units=1)
        return p, "local:procedural_graphic"

    return None, "image_unavailable"


def get_resilience_status() -> Dict[str, Any]:
    """Summary payload for /api/system/resilience and observability dashboards."""
    fl_base = (os.getenv("FREELM_BASE_URL") or os.getenv("FREELLM_BASE_URL") or "http://127.0.0.1:3001/v1").rstrip("/")
    ol_base = (os.getenv("OLLAMA_BASE_URL") or "http://127.0.0.1:11434").rstrip("/")
    llm_cache_count = len(list(LLM_CACHE_DIR.glob("*.json"))) if LLM_CACHE_DIR.exists() else 0
    img_cache_count = len(list(IMAGE_CACHE_DIR.glob("*.jpg"))) if IMAGE_CACHE_DIR.exists() else 0

    return {
        "llm_chain": _resolve_chain(None, None),
        "providers_configured": {
            "freellmapi_reachable": _tcp_reachable(fl_base, timeout=0.4),
            "gemini_key": bool((os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY") or "").strip()),
            "mistral_key": bool((os.getenv("MISTRAL_API_KEY") or "").strip()),
            "groq_key": bool((os.getenv("GROQ_API_KEY") or "").strip()),
            "openrouter_key": bool((os.getenv("OPENROUTER_API_KEY") or "").strip()),
            "ollama_reachable": _tcp_reachable(ol_base, timeout=0.4),
            "cloudflare_flux": bool(
                (os.getenv("CF_ACCOUNT_ID") or os.getenv("CLOUDFLARE_ACCOUNT_ID") or "").strip()
                and (os.getenv("CF_API_TOKEN") or os.getenv("CLOUDFLARE_API_TOKEN") or os.getenv("CF_TOKEN") or "").strip()
            ),
        },
        "cache": {
            "llm_entries": llm_cache_count,
            "image_entries": img_cache_count,
        },
        "quota_daily": quota_guard.get_daily_snapshot(),
    }
