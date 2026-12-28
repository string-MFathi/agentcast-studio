import fcntl
import functools
import json
import threading
from pathlib import Path
from src.core.config import PROJECT_ROOT

TOKEN_FILE = PROJECT_ROOT / "data" / "token_usage.json"
_INSTALLED = False
_TLS = threading.local()

def _default_stats() -> dict:
    return {"total_tokens": 0, "prompt_tokens": 0, "completion_tokens": 0, "requests": 0}

def get_token_stats() -> dict:
    try:
        if TOKEN_FILE.exists():
            data = json.loads(TOKEN_FILE.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return {
                    "total_tokens": int(data.get("total_tokens", 0)),
                    "prompt_tokens": int(data.get("prompt_tokens", 0)),
                    "completion_tokens": int(data.get("completion_tokens", 0)),
                    "requests": int(data.get("requests", 0)),
                }
    except Exception:
        pass
    return _default_stats()

def record_tokens(prompt_tokens: int = 0, completion_tokens: int = 0, total_tokens: int | None = None, requests: int = 1) -> dict:
    p_tok = max(0, int(prompt_tokens or 0))
    c_tok = max(0, int(completion_tokens or 0))
    t_tok = int(total_tokens) if (total_tokens is not None and int(total_tokens) > 0) else (p_tok + c_tok)
    if t_tok <= 0:
        return get_token_stats()

    TOKEN_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(TOKEN_FILE, "a+", encoding="utf-8") as fh:
        fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
        fh.seek(0)
        raw = fh.read().strip()
        try:
            cur = json.loads(raw) if raw else _default_stats()
        except Exception:
            cur = _default_stats()
        cur["prompt_tokens"] = int(cur.get("prompt_tokens", 0)) + p_tok
        cur["completion_tokens"] = int(cur.get("completion_tokens", 0)) + c_tok
        cur["total_tokens"] = int(cur.get("total_tokens", 0)) + t_tok
        cur["requests"] = int(cur.get("requests", 0)) + max(0, int(requests))
        fh.seek(0)
        fh.truncate()
        fh.write(json.dumps(cur, indent=2))
        fh.flush()
        fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
    return cur

def _estimate_tokens(obj) -> int:
    try:
        s = obj if isinstance(obj, str) else json.dumps(obj, ensure_ascii=False, default=str)
        # Strip base64 data blobs from estimation so image bytes don't inflate text token estimates
        if "base64," in s:
            parts = s.split("base64,")
            s = parts[0] + "".join(p[min(len(p), 2000):] for p in parts[1:])
            return max(256, len(parts[0]) // 4 + 256 * (len(parts) - 1))
        return max(1, len(s) // 4)
    except Exception:
        return 120

def install_token_hooks() -> None:
    global _INSTALLED
    if _INSTALLED:
        return
    _INSTALLED = True

    # Hook 1: OpenAI SDK chat completions
    try:
        from openai.resources.chat.completions import Completions
        orig_create = Completions.create

        @functools.wraps(orig_create)
        def _wrapped_create(self, *args, **kwargs):
            res = orig_create(self, *args, **kwargs)
            try:
                usage = getattr(res, "usage", None)
                pt = int(getattr(usage, "prompt_tokens", 0) or 0) if usage else 0
                ct = int(getattr(usage, "completion_tokens", 0) or 0) if usage else 0
                tt = int(getattr(usage, "total_tokens", 0) or 0) if usage else 0
                if tt <= 0:
                    pt = _estimate_tokens(kwargs.get("messages", args))
                    choices = getattr(res, "choices", None) or []
                    out_txt = getattr(getattr(choices[0], "message", None), "content", "") if choices else ""
                    ct = _estimate_tokens(out_txt)
                    tt = pt + ct
                record_tokens(pt, ct, tt, 1)
                _TLS.captured = True
            except Exception:
                pass
            return res

        Completions.create = _wrapped_create
    except Exception:
        pass

    # Hook 2: Direct httpx.Client.post & httpx.post calls to /chat/completions
    try:
        import httpx
        orig_client_post = httpx.Client.post

        @functools.wraps(orig_client_post)
        def _wrapped_client_post(self, url, *args, **kwargs):
            resp = orig_client_post(self, url, *args, **kwargs)
            try:
                u_str = str(url)
                if "/chat/completions" in u_str and resp.status_code == 200 and not getattr(_TLS, "captured", False):
                    body = resp.json()
                    usage = body.get("usage") or {}
                    pt = int(usage.get("prompt_tokens", 0) or 0)
                    ct = int(usage.get("completion_tokens", 0) or 0)
                    tt = int(usage.get("total_tokens", 0) or 0)
                    if tt <= 0:
                        pt = _estimate_tokens(kwargs.get("json", ""))
                        choices = body.get("choices") or []
                        out_txt = (choices[0].get("message") or {}).get("content", "") if choices else ""
                        ct = _estimate_tokens(out_txt)
                        tt = pt + ct
                    record_tokens(pt, ct, tt, 1)
                    _TLS.captured = True
            except Exception:
                pass
            return resp

        httpx.Client.post = _wrapped_client_post
    except Exception:
        pass

def attach_router_fallback(router_cls) -> None:
    """Guarantees token counting on DualBrainRouter even if a custom transport is used, with zero double-counting."""
    for m_name in ("ask_director", "ask_vision"):
        orig = getattr(router_cls, m_name, None)
        if not orig or getattr(orig, "_token_wrapped", False):
            continue

        @functools.wraps(orig)
        def _wrapped_method(self, *args, _orig=orig, _is_vision=(m_name == "ask_vision"), **kwargs):
            _TLS.captured = False
            res = _orig(self, *args, **kwargs)
            if not getattr(_TLS, "captured", False):
                pt = _estimate_tokens(args) + _estimate_tokens(kwargs) + (280 if _is_vision else 0)
                ct = _estimate_tokens(res)
                record_tokens(pt, ct, pt + ct, 1)
            return res

        _wrapped_method._token_wrapped = True
        setattr(router_cls, m_name, _wrapped_method)
