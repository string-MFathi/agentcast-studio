# Remote Access Guide (Tailscale & Cloudflare Tunnel)

AgentCast Studio binds to `127.0.0.1:8080` by default and enforces signed `HttpOnly` cookie auth (`/login`), `X-API-Key`, and per-IP rate limiting. Never expose port `8080` directly via router port-forwarding.

## Option 1: Tailscale (Recommended for Private Mobile / Laptop Access)

Tailscale creates an encrypted WireGuard mesh VPN so only your signed-in devices can reach the dashboard.

1. Install and sign in on your Mac and phone:
```bash
brew install --cask tailscale
# Open Tailscale from Applications and sign in, then verify your Tailnet IP:
tailscale ip -4
```

2. Serve your local FastAPI control plane privately over HTTPS inside your Tailnet (no public internet exposure):
```bash
tailscale serve --bg http://127.0.0.1:8080
tailscale serve status
```

3. Add your Tailscale HTTPS hostname to `.env` and restart the dashboard:
```bash
# Example in .env:
AGENTCAST_CORS_ORIGINS=http://127.0.0.1:8080,http://localhost:8080,https://<your-mac-name>.<your-tailnet>.ts.net
AGENTCAST_COOKIE_SECURE=true
```

---

## Option 2: Cloudflare Tunnel (Custom Domain with Zero Trust)

Use this if you want a custom HTTPS subdomain protected behind Cloudflare Access.

1. Install `cloudflared` and authenticate:
```bash
brew install cloudflared
cloudflared tunnel login
```

2. Create a named tunnel and route it to `http://127.0.0.1:8080`:
```bash
cloudflared tunnel create agentcast-studio
cloudflared tunnel route dns agentcast-studio studio.yourdomain.com
cloudflared tunnel run --url http://127.0.0.1:8080 agentcast-studio
```

3. Update `.env`:
```bash
AGENTCAST_CORS_ORIGINS=http://127.0.0.1:8080,https://studio.yourdomain.com
AGENTCAST_COOKIE_SECURE=true
```

4. Recommended: add a **Cloudflare Access** policy (Email OTP) in front of `studio.yourdomain.com` for defense-in-depth alongside AgentCast Studio's `/login` gate.
