"""AgentCast Studio Unified Production Shell: Linear/Vercel Dark Aesthetic, Bilingual EN|AR (LTR/RTL), ⌘K Palette & Cost X-Ray Modal."""
from __future__ import annotations

STUDIO_CSS = """
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Cairo:wght@500;700;800&family=Inter:wght@400;500;600;700;800&family=JetBrains+Mono:wght@400;600&display=swap" rel="stylesheet">
<style id="agentcast-studio-polish">
  :root {
    --ac-bg: #070D14;
    --ac-sidebar: #09111A;
    --ac-surface: #0D1722;
    --ac-surface-2: #111F2E;
    --ac-border: rgba(148, 163, 184, 0.16);
    --ac-border-hi: rgba(56, 189, 248, 0.42);
    --ac-text: #F1F5F9;
    --ac-muted: #94A3B8;
    --ac-emerald: #10B981;
    --ac-cyan: #38BDF8;
    --ac-amber: #F59E0B;
    --ac-red: #EF4444;
    --ac-sb-w: 248px;
    --ac-tb-h: 56px;
  }

  ::-webkit-scrollbar { width: 7px; height: 7px; }
  ::-webkit-scrollbar-track { background: #070D14; }
  ::-webkit-scrollbar-thumb { background: rgba(148, 163, 184, 0.28); border-radius: 999px; }
  ::-webkit-scrollbar-thumb:hover { background: rgba(148, 163, 184, 0.48); }

  body.ac-shell-active {
    background: var(--ac-bg) !important;
    color: var(--ac-text);
    padding-top: var(--ac-tb-h) !important;
    transition: padding 0.18s ease;
  }
  html[dir="ltr"] body.ac-shell-active { padding-left: var(--ac-sb-w) !important; padding-right: 0 !important; }
  html[dir="rtl"] body.ac-shell-active { padding-right: var(--ac-sb-w) !important; padding-left: 0 !important; }

  /* Hide legacy redundant topbars inside wrapped channel studios for one cohesive app feel */
  body.ac-wrapped-channel > .topbar,
  body.ac-wrapped-channel > header {
    display: none !important;
  }

  /* Unified Fixed Sidebar */
  .ac-sidebar {
    position: fixed; top: 0; bottom: 0; width: var(--ac-sb-w); z-index: 9980;
    background: var(--ac-sidebar);
    border-inline-end: 1px solid var(--ac-border);
    display: flex; flex-direction: column; justify-content: space-between;
    font-family: 'Inter', 'Cairo', -apple-system, BlinkMacSystemFont, sans-serif;
    user-select: none;
  }
  html[dir="ltr"] .ac-sidebar { left: 0; right: auto; }
  html[dir="rtl"] .ac-sidebar { right: 0; left: auto; }

  .ac-sb-top { padding: 14px 14px 10px; border-bottom: 1px solid var(--ac-border); display: flex; align-items: center; gap: 10px; }
  .ac-logo-box {
    width: 32px; height: 32px; border-radius: 9px; flex-shrink: 0;
    background: linear-gradient(135deg, rgba(16,185,129,0.22), rgba(56,189,248,0.22));
    border: 1px solid rgba(56,189,248,0.4);
    display: flex; align-items: center; justify-content: center; font-size: 16px; color: #38BDF8; font-weight: 800;
  }
  .ac-sb-title { font-size: 13.5px; font-weight: 800; color: #F8FAFC; line-height: 1.2; display: flex; align-items: center; gap: 6px; }
  .ac-sb-ver { font-size: 10px; font-weight: 700; padding: 1px 6px; border-radius: 999px; background: rgba(56,189,248,0.14); color: #7DD3FC; border: 1px solid rgba(56,189,248,0.3); font-family: 'JetBrains Mono', monospace; }
  .ac-sb-sub { font-size: 11px; color: var(--ac-muted); margin-top: 2px; }

  .ac-sb-scroll { padding: 12px 10px; overflow-y: auto; flex: 1; }
  .ac-sb-group { font-size: 10.5px; font-weight: 700; letter-spacing: 0.08em; text-transform: uppercase; color: #64748B; padding: 12px 10px 6px; }
  .ac-nav-item {
    display: flex; align-items: center; justify-content: space-between; gap: 8px;
    padding: 8px 10px; margin-bottom: 3px; border-radius: 9px;
    text-decoration: none; color: #CBD5E1; font-size: 13px; font-weight: 600;
    border: 1px solid transparent; transition: all 0.14s ease; cursor: pointer;
  }
  .ac-nav-item:hover { background: rgba(148, 163, 184, 0.09); color: #FFFFFF; }
  .ac-nav-item.ac-active {
    background: linear-gradient(135deg, rgba(16,185,129,0.16), rgba(56,189,248,0.12));
    border-color: rgba(16,185,129,0.38); color: #ECFDF5;
  }
  .ac-nav-left { display: flex; align-items: center; gap: 9px; min-width: 0; }
  .ac-nav-dot { width: 7px; height: 7px; border-radius: 50%; flex-shrink: 0; }
  .ac-nav-badge {
    font-size: 10.5px; font-weight: 700; padding: 1px 7px; border-radius: 999px;
    background: rgba(245, 158, 11, 0.18); color: #FCD34D; border: 1px solid rgba(245, 158, 11, 0.35);
    font-family: 'JetBrains Mono', monospace;
  }

  .ac-sb-foot {
    padding: 11px 14px; border-top: 1px solid var(--ac-border);
    font-size: 11px; color: var(--ac-muted); display: flex; align-items: center; justify-content: space-between;
    font-family: 'JetBrains Mono', monospace;
  }
  .ac-dot-live { width: 7px; height: 7px; border-radius: 50%; background: var(--ac-emerald); display: inline-block; box-shadow: 0 0 8px var(--ac-emerald); }

  /* Unified Fixed Topbar (keeps id="agentcastStudioBar" for test compatibility) */
  .ac-studio-bar {
    position: fixed; top: 0; height: var(--ac-tb-h); z-index: 9975;
    display: flex; align-items: center; justify-content: space-between; gap: 12px;
    padding: 0 20px;
    background: rgba(7, 13, 20, 0.88); backdrop-filter: blur(12px);
    border-bottom: 1px solid var(--ac-border);
    font-family: 'Inter', 'Cairo', -apple-system, BlinkMacSystemFont, sans-serif;
  }
  html[dir="ltr"] .ac-studio-bar { left: var(--ac-sb-w); right: 0; }
  html[dir="rtl"] .ac-studio-bar { right: var(--ac-sb-w); left: 0; }

  .ac-crumb { display: flex; align-items: center; gap: 8px; font-size: 13.5px; font-weight: 700; color: #F8FAFC; white-space: nowrap; }
  .ac-crumb span.muted { color: #64748B; font-weight: 600; }

  .ac-cmd-trigger {
    flex: 1; max-width: 340px; min-width: 170px;
    display: flex; align-items: center; justify-content: space-between; gap: 8px;
    padding: 6px 12px; border-radius: 9px;
    background: var(--ac-surface); border: 1px solid var(--ac-border);
    color: var(--ac-muted); font-size: 12.5px; cursor: pointer; transition: border-color 0.15s ease;
    font-family: inherit;
  }
  .ac-cmd-trigger:hover { border-color: var(--ac-border-hi); color: #E2E8F0; }
  .ac-kbd { font-family: 'JetBrains Mono', monospace; font-size: 11px; padding: 2px 6px; border-radius: 5px; background: rgba(148,163,184,0.12); border: 1px solid var(--ac-border); color: #CBD5E1; }

  .ac-actions { display: flex; align-items: center; gap: 8px; }
  .ac-lang-pill {
    display: inline-flex; padding: 2px; border-radius: 9px;
    background: var(--ac-surface); border: 1px solid var(--ac-border);
  }
  .ac-lang-btn {
    border: none; background: transparent; color: var(--ac-muted);
    font-size: 11.5px; font-weight: 800; padding: 4px 9px; border-radius: 7px; cursor: pointer;
    font-family: 'Inter', sans-serif; transition: all 0.14s ease;
  }
  .ac-lang-btn.active { background: rgba(56, 189, 248, 0.22); color: #BAE6FD; }

  .ac-pill {
    font-size: 11.5px; font-weight: 700; padding: 5px 10px; border-radius: 999px;
    background: rgba(16, 185, 129, 0.12); color: #6EE7B7; border: 1px solid rgba(16, 185, 129, 0.32);
    white-space: nowrap; display: inline-flex; align-items: center; gap: 6px;
  }
  .ac-pill.standby { background: rgba(245, 158, 11, 0.12); color: #FCD34D; border-color: rgba(245, 158, 11, 0.35); }

  .ac-btn {
    border: 1px solid var(--ac-border); background: var(--ac-surface); color: #E2E8F0;
    padding: 6px 11px; border-radius: 9px; font-size: 12px; font-weight: 700; cursor: pointer;
    text-decoration: none; display: inline-flex; align-items: center; gap: 5px; transition: all 0.14s ease;
    font-family: inherit; white-space: nowrap;
  }
  .ac-btn:hover { border-color: var(--ac-cyan); color: #FFFFFF; }
  .ac-btn.xray { border-color: rgba(56, 189, 248, 0.38); background: rgba(14, 116, 144, 0.18); color: #BAE6FD; }
  .ac-btn.logout { border-color: rgba(239, 68, 68, 0.35); color: #FCA5A5; }
  .ac-btn.logout:hover { background: rgba(239, 68, 68, 0.16); border-color: #EF4444; }

  pre, .log-box, .logs-box, #liveLogs, #workerLogs {
    font-family: 'JetBrains Mono', ui-monospace, SFMono-Regular, Menlo, monospace !important;
    line-height: 1.55 !important;
  }

  /* Cost X-Ray Modal & ⌘K Command Palette */
  #acXrayOverlay, #acCmdOverlay {
    display: none; position: fixed; inset: 0; z-index: 10000;
    background: rgba(2, 6, 23, 0.78); backdrop-filter: blur(6px);
    align-items: center; justify-content: center; padding: 20px;
    font-family: 'Inter', 'Cairo', -apple-system, BlinkMacSystemFont, sans-serif;
  }
  #acXrayOverlay.open, #acCmdOverlay.open { display: flex; }
  .ac-modal {
    width: 100%; max-width: 880px; max-height: 88vh; overflow-y: auto;
    background: #0B141E; border: 1px solid rgba(56, 189, 248, 0.32); border-radius: 14px;
    padding: 20px 22px; color: #F1F5F9; box-shadow: 0 28px 70px rgba(0, 0, 0, 0.7);
  }
  .ac-modal-hdr { display: flex; justify-content: space-between; align-items: center; margin-bottom: 14px; border-bottom: 1px solid var(--ac-border); padding-bottom: 10px; gap: 12px; }
  .ac-kpis { display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 10px; margin-bottom: 16px; }
  .ac-kpi { background: #070F17; border: 1px solid var(--ac-border); border-radius: 11px; padding: 11px 13px; }
  .ac-kpi small { display: block; font-size: 11px; color: var(--ac-muted); margin-bottom: 4px; }
  .ac-kpi strong { font-size: 18px; color: var(--ac-cyan); font-family: 'JetBrains Mono', monospace; }
  .ac-tbl { width: 100%; border-collapse: collapse; font-size: 12.5px; margin-top: 8px; }
  .ac-tbl th, .ac-tbl td { padding: 8px 10px; border-bottom: 1px solid var(--ac-border); text-align: start; }
  .ac-tbl th { color: var(--ac-muted); font-weight: 700; background: rgba(15, 23, 42, 0.55); font-size: 11.5px; }
  .ac-chip { display: inline-block; padding: 2px 8px; border-radius: 999px; font-size: 11px; font-weight: 700; margin: 2px; background: rgba(56, 189, 248, 0.14); color: #7DD3FC; border: 1px solid rgba(56, 189, 248, 0.28); font-family: 'JetBrains Mono', monospace; }
  .ac-chip.ok { background: rgba(16, 185, 129, 0.15); color: #6EE7B7; border-color: rgba(16, 185, 129, 0.35); }
  .ac-chip.off { background: rgba(148, 163, 184, 0.12); color: #94A3B8; border-color: rgba(148, 163, 184, 0.25); }

  .ac-cmd-box {
    width: 100%; max-width: 560px; background: #0B141E; border: 1px solid rgba(56,189,248,0.38);
    border-radius: 14px; overflow: hidden; box-shadow: 0 28px 80px rgba(0,0,0,0.75);
  }
  .ac-cmd-input {
    width: 100%; border: none; outline: none; background: #070F17; color: #F8FAFC;
    padding: 14px 16px; font-size: 14px; border-bottom: 1px solid var(--ac-border); font-family: inherit;
  }
  .ac-cmd-list { max-height: 320px; overflow-y: auto; padding: 8px; }
  .ac-cmd-item {
    display: flex; align-items: center; justify-content: space-between; padding: 9px 12px;
    border-radius: 9px; color: #E2E8F0; text-decoration: none; font-size: 13px; font-weight: 600; cursor: pointer;
  }
  .ac-cmd-item:hover { background: rgba(56, 189, 248, 0.14); color: #FFFFFF; }

  @media (max-width: 960px) {
    .ac-sidebar { display: none; }
    html[dir="ltr"] body.ac-shell-active, html[dir="rtl"] body.ac-shell-active { padding-left: 0 !important; padding-right: 0 !important; }
    html[dir="ltr"] .ac-studio-bar, html[dir="rtl"] .ac-studio-bar { left: 0; right: 0; }
  }
</style>
"""

STUDIO_MODAL_AND_JS = """
<div id="acXrayOverlay" onclick="if(event.target===this) acCloseXray()">
  <div class="ac-modal">
    <div class="ac-modal-hdr">
      <div>
        <strong style="font-size:16px;color:#38BDF8;" data-i18n="xray_title">Cost X-Ray &amp; Provider Resilience</strong>
        <div style="font-size:12px;color:#94A3B8;" data-i18n="xray_sub">Live token usage, estimated USD cost, render latency, QuotaGuard budgets &amp; LiteLLM chain</div>
      </div>
      <div style="display:flex;gap:8px;">
        <button class="ac-btn" onclick="acLoadXray()" data-i18n="btn_refresh">Refresh</button>
        <button class="ac-btn logout" onclick="acCloseXray()" data-i18n="btn_close">Close</button>
      </div>
    </div>
    <div id="acXrayBody" style="font-size:13px;color:#CBD5E1;">Loading telemetry...</div>
  </div>
</div>

<div id="acCmdOverlay" onclick="if(event.target===this) acCloseCmd()">
  <div class="ac-cmd-box">
    <input id="acCmdInput" class="ac-cmd-input" type="text" placeholder="Jump to agent, view, or action..." oninput="acFilterCmd(this.value)" />
    <div class="ac-cmd-list" id="acCmdList"></div>
  </div>
</div>

<script id="agentcast-studio-js">
const AC_I18N_CHROME = {
  en: {
    nav_cmd: "Command Center",
    nav_topo: "Agent Topology (24h)",
    grp_fleet: "Agent Fleet",
    grp_eng: "Engineering",
    nav_explainer: "Explainer EN",
    nav_shorts_studio: "Shorts Studio AR",
    nav_newsroom: "Newsroom Media",
    nav_xray: "Cost X-Ray",
    nav_gateway: "Provider Gateway",
    nav_hitl: "HITL Reviews",
    nav_backups: "Backups",
    search_ph: "Search or run command...",
    btn_xray: "Cost X-Ray",
    btn_logout: "Logout",
    btn_refresh: "Refresh",
    btn_close: "Close",
    xray_title: "Cost X-Ray & Provider Resilience",
    xray_sub: "Live token usage, estimated USD cost, render latency, QuotaGuard budgets & LiteLLM chain",
    sb_sub: "AI Engineer Control Plane",
    crumb_home: "Command Center",
    crumb_explainer: "Explainer EN Workspace",
    crumb_shorts_studio: "Shorts Studio AR Workspace",
    crumb_newsroom: "Newsroom Media Workspace",
    status_awake: "Awake • Postgres OK",
    status_waking: "Waking...",
    status_standby: "Standby Mode"
  },
  ar: {
    nav_cmd: "غرفة العمليات",
    nav_topo: "خريطة الوكلاء (24س)",
    grp_fleet: "أسطول الوكلاء",
    grp_eng: "الهندسة والمراقبة",
    nav_explainer: "Explainer (إنجليزي)",
    nav_shorts_studio: "استوديو الشورتس (عربي)",
    nav_newsroom: "استوديو الأخبار",
    nav_xray: "تحليل التكلفة",
    nav_gateway: "بوابة المزوّدين",
    nav_hitl: "مراجعات الاعتماد",
    nav_backups: "النسخ الاحتياطي",
    search_ph: "ابحث أو شغّل أمر...",
    btn_xray: "Cost X-Ray",
    btn_logout: "خروج",
    btn_refresh: "تحديث",
    btn_close: "إغلاق",
    xray_title: "تحليل التكلفة ومرونة المزوّدين (Cost X-Ray)",
    xray_sub: "مراقبة حية للتوكنز والتكلفة وزمن الرندر وحصص QuotaGuard وسلسلة بدائل LiteLLM",
    sb_sub: "لوحة تحكم مهندس الذكاء الاصطناعي",
    crumb_home: "غرفة العمليات",
    crumb_explainer: "بيئة وكيل Explainer EN",
    crumb_shorts_studio: "بيئة وكيل استوديو الشورتس",
    crumb_newsroom: "بيئة وكيل استوديو الأخبار",
    status_awake: "نشط • Postgres متصل",
    status_waking: "جاري التشغيل...",
    status_standby: "وضع السكون"
  }
};

function acGetLang() {
  const qp = new URLSearchParams(window.location.search).get('lang');
  if (qp === 'en' || qp === 'ar') {
    try { localStorage.setItem('agentcast_lang', qp); } catch (e) {}
    return qp;
  }
  try {
    const saved = localStorage.getItem('agentcast_lang');
    if (saved === 'en' || saved === 'ar') return saved;
  } catch (e) {}
  return 'en';
}

function acApplyLang(lang) {
  const L = (lang === 'ar') ? 'ar' : 'en';
  try { localStorage.setItem('agentcast_lang', L); } catch (e) {}
  document.documentElement.lang = L;
  document.documentElement.dir = (L === 'ar') ? 'rtl' : 'ltr';
  document.getElementById('acLangEn')?.classList.toggle('active', L === 'en');
  document.getElementById('acLangAr')?.classList.toggle('active', L === 'ar');

  const dict = Object.assign({}, AC_I18N_CHROME[L] || {}, (window.AC_PAGE_I18N && window.AC_PAGE_I18N[L]) || {});
  document.querySelectorAll('[data-i18n]').forEach(el => {
    const k = el.getAttribute('data-i18n');
    if (k && dict[k] !== undefined) el.textContent = dict[k];
  });
  document.querySelectorAll('[data-i18n-ph]').forEach(el => {
    const k = el.getAttribute('data-i18n-ph');
    if (k && dict[k] !== undefined) el.setAttribute('placeholder', dict[k]);
  });
  if (typeof window.acOnLangChange === 'function') window.acOnLangChange(L);
  acRefreshHealthPill();
}

async function acRefreshHealthPill() {
  const el = document.getElementById('acHealthPill');
  if (!el) return;
  try {
    const r = await fetch('/health');
    if (!r.ok) return;
    const h = await r.json();
    const L = acGetLang();
    const d = AC_I18N_CHROME[L] || AC_I18N_CHROME.en;
    el.classList.toggle('standby', h.mode !== 'awake');
    const lbl = h.mode === 'awake' ? d.status_awake : (h.mode === 'waking' ? d.status_waking : d.status_standby);
    el.innerHTML = `<span class="ac-dot-live" style="background:${h.mode === 'awake' ? '#10B981' : '#F59E0B'}"></span> ${lbl}`;
  } catch (e) {}
}

function acOpenXray() {
  document.getElementById('acXrayOverlay')?.classList.add('open');
  acLoadXray();
}
function acCloseXray() {
  document.getElementById('acXrayOverlay')?.classList.remove('open');
}

async function acLoadXray() {
  const box = document.getElementById('acXrayBody');
  if (!box) return;
  const L = acGetLang();
  box.innerHTML = L === 'ar' ? '⏳ جاري تحميل بيانات Cost X-Ray...' : 'Loading Cost X-Ray & QuotaGuard telemetry...';
  try {
    const [rCx, rRes] = await Promise.all([fetch('/api/system/cost-xray?limit=10'), fetch('/api/system/resilience')]);
    if (rCx.status === 401 || rRes.status === 401) { window.location.href = '/login'; return; }
    const cx = await rCx.json();
    const rs = await rRes.json();
    const t = cx.totals || {};
    const chainHtml = (rs.llm_chain || []).map(p => `<span class="ac-chip">${p}</span>`).join(' &rarr; ');
    const qProviders = (rs.quota_daily && rs.quota_daily.providers) ? rs.quota_daily.providers : {};
    const qRows = Object.entries(qProviders).map(([k, v]) => `
      <tr>
        <td><strong>${k}</strong></td>
        <td>${v.calls} / ${v.limit} (${v.usage_pct}%)</td>
        <td>${Number(v.tokens || 0).toLocaleString()}</td>
        <td>$${Number(v.cost_usd || 0).toFixed(5)}</td>
        <td><span class="ac-chip ${v.exhausted ? 'off' : 'ok'}">${v.exhausted ? (L==='ar'?'مستنفد':'Exhausted') : (L==='ar'?'متاح':'Ready')}</span></td>
      </tr>`).join('');
    const mRows = (cx.by_model || []).slice(0, 8).map(m => `
      <tr>
        <td>${m.model}</td>
        <td>${m.calls}</td>
        <td>${Number(m.tokens || 0).toLocaleString()}</td>
        <td>$${Number(m.cost_usd || 0).toFixed(5)}</td>
        <td>${Math.round(m.avg_latency_ms || 0)} ms</td>
      </tr>`).join('') || '<tr><td colspan="5" style="color:#94A3B8;">No telemetry rows yet.</td></tr>';

    box.innerHTML = `
      <div class="ac-kpis">
        <div class="ac-kpi"><small>${L==='ar'?'استدعاءات LLM':'LLM Calls'}</small><strong>${Number(t.llm_calls || 0).toLocaleString()}</strong></div>
        <div class="ac-kpi"><small>${L==='ar'?'إجمالي التوكنز':'Total Tokens'}</small><strong>${Number(t.total_tokens || 0).toLocaleString()}</strong></div>
        <div class="ac-kpi"><small>${L==='ar'?'التكلفة التقديرية':'Estimated Cost'}</small><strong style="color:#10B981;">$${Number(t.total_cost_usd || 0).toFixed(4)}</strong></div>
        <div class="ac-kpi"><small>${L==='ar'?'متوسط زمن الرندر':'Avg Render Step'}</small><strong style="color:#F59E0B;">${Number(t.avg_render_sec || 0).toFixed(1)}s</strong></div>
      </div>
      <div style="margin-bottom:14px;">
        <div style="font-size:12px;color:#94A3B8;margin-bottom:6px;">LiteLLM Chain (${cx.source || 'db'} | LLM Cache: ${rs.cache?.llm_entries || 0} | Image Cache: ${rs.cache?.image_entries || 0}):</div>
        <div>${chainHtml}</div>
      </div>
      <strong style="color:#BAE6FD;font-size:13px;">${L==='ar'?'استهلاك النماذج (Top Models)':'Top Models Usage'}</strong>
      <table class="ac-tbl">
        <thead><tr><th>${L==='ar'?'النموذج':'Model'}</th><th>${L==='ar'?'الطلبات':'Calls'}</th><th>${L==='ar'?'التوكنز':'Tokens'}</th><th>${L==='ar'?'التكلفة':'Cost'}</th><th>${L==='ar'?'الاستجابة':'Latency'}</th></tr></thead>
        <tbody>${mRows}</tbody>
      </table>
      <div style="margin-top:16px;">
        <strong style="color:#6EE7B7;font-size:13px;">QuotaGuard Daily Budget (${rs.quota_daily?.date || ''})</strong>
        <table class="ac-tbl">
          <thead><tr><th>${L==='ar'?'المزوّد':'Provider'}</th><th>${L==='ar'?'الاستهلاك':'Usage'}</th><th>${L==='ar'?'التوكنز':'Tokens'}</th><th>${L==='ar'?'التكلفة':'Cost'}</th><th>${L==='ar'?'الحالة':'Status'}</th></tr></thead>
          <tbody>${qRows}</tbody>
        </table>
      </div>`;
  } catch (err) {
    box.innerHTML = `<div style="color:#FCA5A5;">Failed to load Cost X-Ray: ${err}</div>`;
  }
}

const AC_COMMANDS = [
  { label: "Command Center — Daily Ops Overview", url: "/", tag: "View" },
  { label: "Interactive AI Agent Topology & 24h Map", url: "/#topology", tag: "Agents" },
  { label: "Explainer EN — Science Video Agent Workspace", url: "/explainer", tag: "Agent" },
  { label: "Shorts Studio AR — Dev & GitHub Radar Workspace", url: "/shorts", tag: "Agent" },
  { label: "Newsroom Media — Documentary & HITL News Room", url: "/newsroom", tag: "Agent" },
  { label: "Open Live Cost X-Ray & QuotaGuard Modal", action: "xray", tag: "Telemetry" },
  { label: "Switch Language (EN <-> AR / LTR <-> RTL)", action: "toggle_lang", tag: "UI" },
  { label: "HITL Reviews & Backup Operations", url: "/#hitl", tag: "Ops" }
];

function acOpenCmd() {
  const ov = document.getElementById('acCmdOverlay');
  if (!ov) return;
  ov.classList.add('open');
  const inp = document.getElementById('acCmdInput');
  if (inp) { inp.value = ''; inp.focus(); }
  acFilterCmd('');
}
function acCloseCmd() {
  document.getElementById('acCmdOverlay')?.classList.remove('open');
}
function acFilterCmd(q) {
  const list = document.getElementById('acCmdList');
  if (!list) return;
  const ql = (q || '').trim().toLowerCase();
  const items = AC_COMMANDS.filter(c => !ql || c.label.toLowerCase().includes(ql) || c.tag.toLowerCase().includes(ql));
  list.innerHTML = items.map((c, idx) => `
    <div class="ac-cmd-item" onclick="acExecCmd(${idx}, '${ql.replace(/'/g, '')}')">
      <span>${c.label}</span>
      <span class="ac-kbd">${c.tag}</span>
    </div>`).join('') || '<div style="padding:12px;color:#94A3B8;font-size:12.5px;">No matching commands</div>';
}
function acExecCmd(idx, ql) {
  const items = AC_COMMANDS.filter(c => !ql || c.label.toLowerCase().includes(ql) || c.tag.toLowerCase().includes(ql));
  const c = items[idx];
  acCloseCmd();
  if (!c) return;
  if (c.action === 'xray') { acOpenXray(); return; }
  if (c.action === 'toggle_lang') { acApplyLang(acGetLang() === 'en' ? 'ar' : 'en'); return; }
  if (c.url) window.location.href = c.url;
}

document.addEventListener('keydown', (e) => {
  if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
    e.preventDefault();
    acOpenCmd();
  } else if (e.key === 'Escape') {
    acCloseCmd();
    acCloseXray();
  }
});

document.addEventListener('DOMContentLoaded', () => {
  acApplyLang(acGetLang());
  setInterval(acRefreshHealthPill, 15000);
});
</script>
"""


def _build_shell(active_channel: str) -> str:
    crumb_key = {
        "command_center": "crumb_home",
        "explainer": "crumb_explainer",
        "shorts_studio": "crumb_shorts_studio",
        "newsroom": "crumb_newsroom",
    }.get(active_channel, "crumb_home")

    def _cls(k: str) -> str:
        return "ac-nav-item ac-active" if active_channel == k else "ac-nav-item"

    return f"""
<aside class="ac-sidebar" id="agentcastSidebar" aria-label="AgentCast Navigation">
  <div>
    <div class="ac-sb-top">
      <div class="ac-logo-box">⚡</div>
      <div>
        <div class="ac-sb-title">AgentCast Studio <span class="ac-sb-ver">v2.0.0</span></div>
        <div class="ac-sb-sub" data-i18n="sb_sub">AI Engineer Control Plane</div>
      </div>
    </div>
    <div class="ac-sb-scroll">
      <a href="/" class="{_cls('command_center')}" id="sbNavOverview" onclick="if(window.acSwitchView){{event.preventDefault();window.acSwitchView('overview');}}">
        <span class="ac-nav-left"><span>⌘</span> <span data-i18n="nav_cmd">Command Center</span></span>
      </a>
      <a href="/#topology" class="ac-nav-item" id="sbNavTopology" onclick="if(window.acSwitchView){{event.preventDefault();window.acSwitchView('topology');}}">
        <span class="ac-nav-left"><span>🕸️</span> <span data-i18n="nav_topo">Agent Topology (24h)</span></span>
        <span class="ac-nav-dot" style="background:#38BDF8;"></span>
      </a>

      <div class="ac-sb-group" data-i18n="grp_fleet">Agent Fleet</div>
      <a href="/explainer" class="{_cls('explainer')}">
        <span class="ac-nav-left"><span class="ac-nav-dot" style="background:#10B981;"></span> <span data-i18n="nav_explainer">Explainer EN</span></span>
      </a>
      <a href="/shorts" class="{_cls('shorts_studio')}">
        <span class="ac-nav-left"><span class="ac-nav-dot" style="background:#F59E0B;"></span> <span data-i18n="nav_shorts_studio">Shorts Studio AR</span></span>
      </a>
      <a href="/newsroom" class="{_cls('newsroom')}">
        <span class="ac-nav-left"><span class="ac-nav-dot" style="background:#38BDF8;"></span> <span data-i18n="nav_newsroom">Newsroom Media</span></span>
      </a>

      <div class="ac-sb-group" data-i18n="grp_eng">Engineering</div>
      <a href="/#xray" class="ac-nav-item" id="sbNavXray" onclick="if(window.acSwitchView){{event.preventDefault();window.acSwitchView('xray');}}else{{event.preventDefault();acOpenXray();}}">
        <span class="ac-nav-left"><span>📊</span> <span data-i18n="nav_xray">Cost X-Ray</span></span>
      </a>
      <a href="/#hitl" class="ac-nav-item" id="sbNavHitl" onclick="if(window.acSwitchView){{event.preventDefault();window.acSwitchView('hitl');}}">
        <span class="ac-nav-left"><span>🛡️</span> <span data-i18n="nav_hitl">HITL Reviews</span></span>
        <span class="ac-nav-badge" id="sbHitlBadge" style="display:none;">0</span>
      </a>
      <a href="/#backups" class="ac-nav-item" id="sbNavBackups" onclick="if(window.acSwitchView){{event.preventDefault();window.acSwitchView('hitl');}}">
        <span class="ac-nav-left"><span>💾</span> <span data-i18n="nav_backups">Backups</span></span>
      </a>
    </div>
  </div>
  <div class="ac-sb-foot">
    <span><span class="ac-dot-live"></span> PostgreSQL 16</span>
    <span>33/33 tests</span>
  </div>
</aside>

<div class="ac-studio-bar" id="agentcastStudioBar">
  <div class="ac-crumb">
    <span class="muted">AgentCast</span>
    <span class="muted">/</span>
    <span id="acCrumbTitle" data-i18n="{crumb_key}">Command Center</span>
  </div>

  <button type="button" class="ac-cmd-trigger" onclick="acOpenCmd()">
    <span data-i18n="search_ph">Search or run command...</span>
    <span class="ac-kbd">⌘K</span>
  </button>

  <div class="ac-actions">
    <div class="ac-lang-pill" role="group" aria-label="Dashboard Language">
      <button type="button" id="acLangEn" class="ac-lang-btn active" onclick="acApplyLang('en')">EN</button>
      <button type="button" id="acLangAr" class="ac-lang-btn" onclick="acApplyLang('ar')">AR</button>
    </div>
    <span id="acHealthPill" class="ac-pill"><span class="ac-dot-live"></span> ...</span>
    <button type="button" class="ac-btn xray" onclick="acOpenXray()">📊 <span data-i18n="btn_xray">Cost X-Ray</span></button>
    <a href="/logout" class="ac-btn logout">🚪 <span data-i18n="btn_logout">Logout</span></a>
  </div>
</div>
"""


def inject_studio_chrome(html: str, active_channel: str, wrapped_channel: bool = True) -> str:
    """Injects the unified Linear/Vercel AgentCast Studio sidebar, topbar, EN|AR engine & Cost X-Ray modal."""
    if "agentcastStudioBar" in html:
        return html
    out = html
    if "</head>" in out:
        out = out.replace("</head>", STUDIO_CSS + "\n</head>", 1)

    body_cls = "ac-shell-active ac-wrapped-channel" if wrapped_channel else "ac-shell-active"
    shell_html = _build_shell(active_channel)
    if "<body>" in out:
        out = out.replace("<body>", f'<body class="{body_cls}">\n' + shell_html, 1)
    elif "<body " in out:
        out = out.replace("<body ", f'<body class="{body_cls}" ', 1)
        idx = out.find(">", out.find("<body "))
        if idx != -1:
            out = out[: idx + 1] + "\n" + shell_html + out[idx + 1 :]

    if "</body>" in out:
        out = out.replace("</body>", STUDIO_MODAL_AND_JS + "\n</body>", 1)
    return out
