"""AgentCast Studio Security Layer: Signed Session Auth, Rate Limiting, Path-Traversal Guard & Security Headers."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import threading
import time
from collections import defaultdict, deque
from pathlib import Path
from typing import Any, Deque, Dict, List, Optional, Tuple
from urllib.parse import quote

from dotenv import load_dotenv
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from pydantic import BaseModel
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import Response

ROOT = Path(__file__).resolve().parent.parent.parent
load_dotenv(ROOT / ".env", override=False)

SESSION_COOKIE_NAME = "agentcast_session"
SESSION_TTL_SEC = int(os.getenv("AGENTCAST_SESSION_TTL_SEC", "86400"))

PUBLIC_PATHS = {
    "/health",
    "/login",
    "/logout",
    "/api/auth/login",
    "/api/auth/logout",
    "/api/auth/status",
    "/favicon.ico",
}

EXPENSIVE_POST_KEYWORDS = (
    "/generate",
    "/render",
    "/start",
    "/scout",
    "/produce",
    "/suggest",
    "/retry-failed",
    "/curate",
    "/analyze",
    "/evolve",
    "/chat",
    "/radar/scan",
    "/episodes/create",
    "/generate-extras",
)


def is_auth_enabled() -> bool:
    return (os.getenv("AGENTCAST_AUTH_ENABLED", "true").strip().lower() in ("1", "true", "yes", "on"))


_PLACEHOLDER_SECRETS = {
    "replace_with_64_char_random_hex",
    "changeme",
    "change_me",
    "secret",
}


def is_session_secret_configured() -> bool:
    secret = (os.getenv("AGENTCAST_SESSION_SECRET") or "").strip()
    return len(secret) >= 16 and secret.lower() not in _PLACEHOLDER_SECRETS


def _get_session_secret() -> bytes:
    secret = (os.getenv("AGENTCAST_SESSION_SECRET") or "").strip()
    if len(secret) < 16 or secret.lower() in _PLACEHOLDER_SECRETS:
        raise RuntimeError(
            "AGENTCAST_SESSION_SECRET must be set to a strong random value (>= 16 chars) when authentication is enabled."
        )
    return secret.encode("utf-8")


def _get_admin_creds() -> Tuple[str, str]:
    user = (os.getenv("AGENTCAST_ADMIN_USER") or "admin").strip()
    pwd = (os.getenv("AGENTCAST_ADMIN_PASSWORD") or "").strip()
    return user, pwd


def _get_api_key() -> str:
    return (os.getenv("AGENTCAST_API_KEY") or "").strip()


def get_allowed_cors_origins() -> List[str]:
    raw = (os.getenv("AGENTCAST_CORS_ORIGINS") or "http://127.0.0.1:8080,http://localhost:8080").strip()
    origins = [o.strip().rstrip("/") for o in raw.split(",") if o.strip() and o.strip() != "*"]
    return origins or ["http://127.0.0.1:8080", "http://localhost:8080"]


def sanitize_next_url(next_url: str) -> str:
    """Prevents Open Redirect vulnerabilities by permitting only relative local paths."""
    u = (next_url or "/").strip()
    if not u.startswith("/") or u.startswith("//") or "://" in u or "\\" in u:
        return "/"
    return u


def safe_resolve_under(base_dir: Path, raw_path: str) -> Path:
    """Hardened Path-Traversal guard using Path.resolve() + Path.is_relative_to() + is_file()."""
    if not raw_path or "\x00" in raw_path:
        raise HTTPException(status_code=400, detail="مسار ملف غير صالح.")
    allowed_root = base_dir.resolve()
    raw_clean = raw_path.strip()
    candidate = Path(raw_clean)
    if not candidate.is_absolute():
        proj_cand = (ROOT / candidate).resolve()
        if proj_cand.is_relative_to(allowed_root):
            target = proj_cand
        else:
            target = (allowed_root / candidate).resolve()
    else:
        target = candidate.resolve()

    if not target.is_relative_to(allowed_root) or not target.is_file():
        raise HTTPException(status_code=404, detail="الملف غير موجود أو خارج المسار المسموح.")
    return target


# ---------------------------------------------------------------------------
# Signed Session Tokens (HMAC-SHA256)
# ---------------------------------------------------------------------------
def create_session_token(username: str, ttl_sec: Optional[int] = None) -> str:
    now = int(time.time())
    exp = now + int(ttl_sec if ttl_sec is not None else SESSION_TTL_SEC)
    payload = json.dumps({"u": username, "iat": now, "exp": exp}, separators=(",", ":")).encode("utf-8")
    b64 = base64.urlsafe_b64encode(payload).decode("ascii").rstrip("=")
    sig = hmac.new(_get_session_secret(), b64.encode("ascii"), hashlib.sha256).hexdigest()
    return f"{b64}.{sig}"


def verify_session_token(token: str) -> Optional[str]:
    if not token or "." not in token or not is_session_secret_configured():
        return None
    b64, sig = token.rsplit(".", 1)
    try:
        secret = _get_session_secret()
    except RuntimeError:
        return None
    expected = hmac.new(secret, b64.encode("ascii"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(sig, expected):
        return None
    try:
        pad = "=" * (-len(b64) % 4)
        data = json.loads(base64.urlsafe_b64decode(b64 + pad).decode("utf-8"))
        if int(data.get("exp", 0)) < int(time.time()):
            return None
        user = str(data.get("u") or "").strip()
        return user or None
    except Exception:
        return None


def get_authenticated_user(request: Request) -> Optional[str]:
    cookie_tok = request.cookies.get(SESSION_COOKIE_NAME, "")
    user = verify_session_token(cookie_tok)
    if user:
        return user

    expected_key = _get_api_key()
    if expected_key:
        hdr_key = (request.headers.get("x-api-key") or "").strip()
        if hdr_key and hmac.compare_digest(hdr_key, expected_key):
            return "api_key_client"
        auth_hdr = (request.headers.get("authorization") or "").strip()
        if auth_hdr.lower().startswith("bearer "):
            bearer = auth_hdr[7:].strip()
            if bearer and hmac.compare_digest(bearer, expected_key):
                return "api_key_client"
    return None


# ---------------------------------------------------------------------------
# Sliding-Window Rate Limiter (Thread-Safe)
# ---------------------------------------------------------------------------
class SlidingWindowRateLimiter:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._hits: Dict[str, Deque[float]] = defaultdict(deque)

    def check(self, bucket_key: str, limit: int, window_sec: int) -> Tuple[bool, int, int]:
        """Returns (allowed, remaining, retry_after_sec)."""
        if limit <= 0:
            return True, 999, 0
        now = time.monotonic()
        cutoff = now - window_sec
        with self._lock:
            dq = self._hits[bucket_key]
            while dq and dq[0] <= cutoff:
                dq.popleft()
            if len(dq) >= limit:
                retry_after = max(1, int(window_sec - (now - dq[0])) + 1)
                return False, 0, retry_after
            dq.append(now)
            return True, max(0, limit - len(dq)), 0

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


rate_limiter = SlidingWindowRateLimiter()


def _trust_proxy_headers() -> bool:
    return os.getenv("AGENTCAST_TRUST_PROXY", "false").strip().lower() in ("1", "true", "yes", "on")


def _client_ip(request: Request) -> str:
    if _trust_proxy_headers():
        fwd = (request.headers.get("x-forwarded-for") or "").split(",")[0].strip()
        if fwd:
            return fwd
    return request.client.host if request.client else "127.0.0.1"


def _is_expensive_generation_request(method: str, path: str) -> bool:
    if method.upper() != "POST":
        return False
    return any(kw in path for kw in EXPENSIVE_POST_KEYWORDS)


class AgentCastSecurityMiddleware(BaseHTTPMiddleware):
    """Enforces signed session auth, expensive-endpoint rate limiting, and hardened security headers."""

    async def dispatch(self, request: Request, call_next) -> Response:
        path = request.url.path
        method = request.method.upper()
        ip = _client_ip(request)

        if method == "POST" and path in ("/api/auth/login", "/login"):
            login_limit = int(os.getenv("AGENTCAST_LOGIN_RATE_LIMIT", "10"))
            ok, rem, retry_after = rate_limiter.check(f"login:{ip}", limit=login_limit, window_sec=300)
            if not ok:
                return JSONResponse(
                    status_code=429,
                    content={"detail": f"تم تجاوز حد محاولات تسجيل الدخول. حاول بعد {retry_after} ثانية."},
                    headers={"Retry-After": str(retry_after)},
                )

        if is_auth_enabled() and path not in PUBLIC_PATHS and method != "OPTIONS":
            user = get_authenticated_user(request)
            if not user and not is_session_secret_configured():
                resp = JSONResponse(
                    status_code=503,
                    content={"detail": "Authentication misconfigured: set AGENTCAST_SESSION_SECRET (>= 16 chars) in .env."},
                )
                self._apply_security_headers(resp)
                return resp
            if not user:
                if path.startswith("/api/"):
                    resp = JSONResponse(
                        status_code=401,
                        content={"detail": "Authentication required. Please sign in at /login."},
                    )
                else:
                    nxt = quote(sanitize_next_url(path), safe="/")
                    resp = RedirectResponse(url=f"/login?next={nxt}", status_code=302)
                self._apply_security_headers(resp)
                return resp
            request.state.user = user

        rl_headers: Dict[str, str] = {}
        if _is_expensive_generation_request(method, path):
            gen_limit = int(os.getenv("AGENTCAST_GEN_RATE_LIMIT_PER_MIN", "15"))
            ok, rem, retry_after = rate_limiter.check(f"gen:{ip}", limit=gen_limit, window_sec=60)
            rl_headers = {
                "X-RateLimit-Limit": str(gen_limit),
                "X-RateLimit-Remaining": str(rem),
            }
            if not ok:
                resp = JSONResponse(
                    status_code=429,
                    content={"detail": f"تم تجاوز حد طلبات التوليد/الرندر ({gen_limit}/دقيقة). أعد المحاولة بعد {retry_after} ثانية."},
                    headers={**rl_headers, "Retry-After": str(retry_after)},
                )
                self._apply_security_headers(resp)
                return resp

        response = await call_next(request)
        for hk, hv in rl_headers.items():
            response.headers[hk] = hv
        self._apply_security_headers(response)
        return response

    @staticmethod
    def _apply_security_headers(response: Response) -> None:
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        response.headers.setdefault("X-XSS-Protection", "1; mode=block")


# ---------------------------------------------------------------------------
# Auth Router (/login, /logout, /api/auth/login, /api/auth/logout, /api/auth/status)
# ---------------------------------------------------------------------------
auth_router = APIRouter(tags=["auth"])


class LoginReq(BaseModel):
    username: str
    password: str
    next: str = "/"


LOGIN_HTML = """<!DOCTYPE html>
<html lang="ar" dir="rtl">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>AgentCast Studio — تسجيل الدخول</title>
<style>
  :root { --bg:#071318; --card:#0D2028; --border:#1B3B47; --accent:#10B981; --orange:#F97316; --text:#F1F5F9; --muted:#94A3B8; }
  * { box-sizing: border-box; }
  body { margin:0; min-height:100vh; display:flex; align-items:center; justify-content:center; background:radial-gradient(circle at top,#0F2C38,#071318 70%); color:var(--text); font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Tahoma,sans-serif; padding:20px; }
  .box { width:100%; max-width:410px; background:var(--card); border:1px solid var(--border); border-radius:18px; padding:28px; box-shadow:0 24px 60px rgba(0,0,0,0.45); }
  .badge { display:inline-block; font-size:12px; padding:4px 10px; border-radius:999px; background:rgba(16,185,129,0.14); color:#6EE7B7; border:1px solid rgba(16,185,129,0.35); margin-bottom:10px; }
  h1 { margin:0 0 6px; font-size:22px; }
  p { margin:0 0 20px; font-size:13px; color:var(--muted); line-height:1.6; }
  label { display:block; font-size:13px; color:#CBD5E1; margin-bottom:6px; }
  input { width:100%; padding:11px 13px; border-radius:10px; border:1px solid var(--border); background:#07151B; color:var(--text); font-size:14px; margin-bottom:14px; outline:none; }
  input:focus { border-color:var(--accent); }
  button { width:100%; padding:12px; border:none; border-radius:10px; background:linear-gradient(135deg,#10B981,#059669); color:#fff; font-weight:700; font-size:15px; cursor:pointer; }
  button:hover { filter:brightness(1.06); }
  .err { display:none; background:rgba(239,68,68,0.14); border:1px solid rgba(239,68,68,0.4); color:#FCA5A5; border-radius:10px; padding:10px 12px; font-size:13px; margin-bottom:14px; }
  .hint { margin-top:16px; font-size:11px; color:var(--muted); text-align:center; }
</style>
</head>
<body>
  <div class="box">
    <span class="badge">🔐 Production Control Plane</span>
    <h1>AgentCast Studio</h1>
    <p>سجّل الدخول لإدارة قنوات الإنتاج (Explainer • استوديو الشورتس • استوديو الأخبار) وحماية حصص الـ APIs.</p>
    <div id="errBox" class="err"></div>
    <form id="loginForm">
      <label for="username">اسم المستخدم</label>
      <input id="username" name="username" autocomplete="username" value="admin" required />
      <label for="password">كلمة المرور</label>
      <input id="password" name="password" type="password" autocomplete="current-password" placeholder="أدخل كلمة المرور من ملف .env" required />
      <button type="submit">دخول إلى الاستوديو</button>
    </form>
    <div class="hint">HMAC-SHA256 Signed HttpOnly Session • Rate-Limited Endpoints</div>
  </div>
<script>
const params = new URLSearchParams(window.location.search);
const nextPath = params.get('next') || '/';
document.getElementById('loginForm').addEventListener('submit', async (e) => {
  e.preventDefault();
  const errBox = document.getElementById('errBox');
  errBox.style.display = 'none';
  const username = document.getElementById('username').value.trim();
  const password = document.getElementById('password').value;
  try {
    const r = await fetch('/api/auth/login', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({username, password, next: nextPath})
    });
    const d = await r.json();
    if (!r.ok) {
      errBox.textContent = d.detail || 'بيانات الدخول غير صحيحة.';
      errBox.style.display = 'block';
      return;
    }
    window.location.href = d.next || '/';
  } catch (ex) {
    errBox.textContent = 'تعذر الاتصال بالسيرفر المحلي.';
    errBox.style.display = 'block';
  }
});
</script>
</body>
</html>"""


@auth_router.get("/login", response_class=HTMLResponse)
def page_login(request: Request, next: str = "/") -> Response:
    if not is_auth_enabled() or get_authenticated_user(request):
        return RedirectResponse(url=sanitize_next_url(next), status_code=302)
    return HTMLResponse(content=LOGIN_HTML)


@auth_router.post("/api/auth/login")
def api_login(req: LoginReq) -> JSONResponse:
    expected_user, expected_pwd = _get_admin_creds()
    if not expected_pwd:
        raise HTTPException(status_code=503, detail="AGENTCAST_ADMIN_PASSWORD is not configured in .env.")
    ok_user = hmac.compare_digest(req.username.strip(), expected_user)
    ok_pwd = hmac.compare_digest(req.password, expected_pwd)
    if not (ok_user and ok_pwd):
        raise HTTPException(status_code=401, detail="اسم المستخدم أو كلمة المرور غير صحيحة.")

    if not is_session_secret_configured():
        raise HTTPException(
            status_code=503,
            detail="AGENTCAST_SESSION_SECRET is not configured (>= 16 random chars required in .env).",
        )
    token = create_session_token(expected_user)
    safe_next = sanitize_next_url(req.next)
    resp = JSONResponse({"ok": True, "user": expected_user, "next": safe_next})
    resp.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        max_age=SESSION_TTL_SEC,
        httponly=True,
        samesite="lax",
        secure=(os.getenv("AGENTCAST_COOKIE_SECURE", "false").strip().lower() in ("1", "true", "yes")),
        path="/",
    )
    return resp


@auth_router.post("/api/auth/logout")
def api_logout() -> JSONResponse:
    resp = JSONResponse({"ok": True})
    resp.delete_cookie(SESSION_COOKIE_NAME, path="/")
    return resp


@auth_router.get("/logout")
def page_logout() -> RedirectResponse:
    resp = RedirectResponse(url="/login", status_code=302)
    resp.delete_cookie(SESSION_COOKIE_NAME, path="/")
    return resp


@auth_router.get("/api/auth/status")
def api_auth_status(request: Request) -> Dict[str, Any]:
    user = get_authenticated_user(request)
    return {
        "auth_enabled": is_auth_enabled(),
        "authenticated": bool(user) or (not is_auth_enabled()),
        "user": user,
    }
