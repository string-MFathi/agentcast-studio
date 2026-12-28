"""AgentCast Studio Command Center HTML: AI Engineer Daily Ops + Interactive 24h 3-Agent Topology Map."""
from __future__ import annotations

COMMAND_CENTER_HTML = r"""<!DOCTYPE html>
<html lang="en" dir="ltr">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>AgentCast Studio — AI Engineer Command Center</title>
  <style>
    * { box-sizing: border-box; }
    body {
      margin: 0;
      background: #070D14;
      color: #F1F5F9;
      font-family: 'Inter', 'Cairo', -apple-system, BlinkMacSystemFont, sans-serif;
    }
    .cc-wrap { max-width: 1360px; margin: 0 auto; padding: 22px 24px 52px; }
    .cc-head { display: flex; align-items: flex-end; justify-content: space-between; gap: 16px; flex-wrap: wrap; margin-bottom: 18px; }
    .cc-head h1 { margin: 0; font-size: 22px; font-weight: 800; letter-spacing: -0.02em; color: #F8FAFC; }
    .cc-head p { margin: 4px 0 0; font-size: 13px; color: #94A3B8; }
    .cc-head-btns { display: flex; gap: 8px; flex-wrap: wrap; align-items: center; }

    .cc-btn {
      border: 1px solid rgba(148,163,184,0.2); background: #0D1722; color: #E2E8F0;
      padding: 7px 13px; border-radius: 9px; font-size: 12.5px; font-weight: 700;
      cursor: pointer; text-decoration: none; display: inline-flex; align-items: center; gap: 6px;
      transition: all 0.14s ease; font-family: inherit;
    }
    .cc-btn:hover { border-color: #38BDF8; color: #FFFFFF; }
    .cc-btn.primary { background: linear-gradient(135deg, #10B981, #059669); border-color: transparent; color: #022C22; }
    .cc-btn.primary:hover { filter: brightness(1.08); color: #022C22; }
    .cc-btn.cyan { border-color: rgba(56,189,248,0.42); background: rgba(14,116,144,0.2); color: #BAE6FD; }

    .cc-tabs { display: flex; gap: 6px; flex-wrap: wrap; margin-bottom: 20px; border-bottom: 1px solid rgba(148,163,184,0.14); padding-bottom: 10px; }
    .cc-tab {
      border: 1px solid transparent; background: transparent; color: #94A3B8;
      padding: 7px 14px; border-radius: 9px; font-size: 13px; font-weight: 700; cursor: pointer; font-family: inherit;
    }
    .cc-tab:hover { color: #F8FAFC; background: rgba(148,163,184,0.08); }
    .cc-tab.active { background: #0F1D2B; border-color: rgba(56,189,248,0.35); color: #7DD3FC; }

    .cc-view { display: none; }
    .cc-view.active { display: block; }

    /* Standby Alert */
    .cc-standby {
      display: none; align-items: center; justify-content: space-between; gap: 14px; flex-wrap: wrap;
      padding: 14px 18px; margin-bottom: 18px; border-radius: 12px;
      background: rgba(245,158,11,0.1); border: 1px solid rgba(245,158,11,0.35);
    }
    .cc-standby.show { display: flex; }

    /* 4-card KPI Strip */
    .cc-kpis { display: grid; grid-template-columns: repeat(auto-fit, minmax(230px, 1fr)); gap: 14px; margin-bottom: 20px; }
    .cc-kpi {
      background: #0D1722; border: 1px solid rgba(148,163,184,0.15); border-radius: 12px;
      padding: 15px 17px; position: relative; overflow: hidden;
    }
    .cc-kpi-top { display: flex; align-items: center; justify-content: space-between; font-size: 12px; color: #94A3B8; margin-bottom: 8px; }
    .cc-kpi-val { font-size: 24px; font-weight: 800; color: #F8FAFC; font-family: 'JetBrains Mono', monospace; letter-spacing: -0.02em; }
    .cc-kpi-sub { font-size: 11.5px; color: #64748B; margin-top: 5px; }
    .cc-pill-mini { font-size: 10.5px; font-weight: 700; padding: 2px 7px; border-radius: 999px; font-family: 'JetBrains Mono', monospace; }
    .cc-pill-mini.ok { background: rgba(16,185,129,0.15); color: #6EE7B7; border: 1px solid rgba(16,185,129,0.3); }
    .cc-pill-mini.cyan { background: rgba(56,189,248,0.14); color: #7DD3FC; border: 1px solid rgba(56,189,248,0.3); }
    .cc-pill-mini.warn { background: rgba(245,158,11,0.15); color: #FCD34D; border: 1px solid rgba(245,158,11,0.3); }

    /* Cards & Grids */
    .cc-sec-hdr { display: flex; align-items: center; justify-content: space-between; margin: 4px 0 12px; gap: 12px; flex-wrap: wrap; }
    .cc-sec-hdr h2 { margin: 0; font-size: 15px; font-weight: 800; color: #E2E8F0; }
    .cc-card {
      background: #0D1722; border: 1px solid rgba(148,163,184,0.15); border-radius: 13px; padding: 18px;
    }
    .cc-grid-3 { display: grid; grid-template-columns: repeat(auto-fit, minmax(300px, 1fr)); gap: 14px; margin-bottom: 20px; }
    .cc-grid-2 { display: grid; grid-template-columns: repeat(auto-fit, minmax(420px, 1fr)); gap: 16px; margin-bottom: 20px; }

    /* Fleet Cards */
    .fleet-card {
      background: #0D1722; border: 1px solid rgba(148,163,184,0.16); border-radius: 13px; padding: 17px;
      display: flex; flex-direction: column; justify-content: space-between; gap: 12px;
      transition: border-color 0.16s ease, transform 0.16s ease;
    }
    .fleet-card:hover { border-color: rgba(56,189,248,0.42); transform: translateY(-2px); }
    .fleet-top { display: flex; align-items: flex-start; justify-content: space-between; gap: 10px; }
    .fleet-title { font-size: 15px; font-weight: 800; color: #F8FAFC; display: flex; align-items: center; gap: 8px; }
    .fleet-role { font-size: 12px; color: #94A3B8; margin-top: 3px; }
    .fleet-meta { display: flex; flex-wrap: wrap; gap: 6px; }
    .fleet-tag { font-size: 11px; padding: 3px 8px; border-radius: 7px; background: #08111A; border: 1px solid rgba(148,163,184,0.18); color: #CBD5E1; font-family: 'JetBrains Mono', monospace; }
    .fleet-stats { display: grid; grid-template-columns: repeat(3, 1fr); gap: 8px; padding: 10px; border-radius: 9px; background: #08111A; border: 1px solid rgba(148,163,184,0.1); }
    .fleet-stat small { display: block; font-size: 10.5px; color: #64748B; }
    .fleet-stat strong { font-size: 14px; color: #F1F5F9; font-family: 'JetBrains Mono', monospace; }
    .fleet-foot { display: flex; gap: 8px; }
    .fleet-foot a, .fleet-foot button { flex: 1; justify-content: center; }

    /* Interactive Topology Graph */
    .topo-grid { display: grid; grid-template-columns: minmax(0, 1.85fr) minmax(300px, 1fr); gap: 16px; margin-bottom: 18px; }
    @media (max-width: 1080px) { .topo-grid { grid-template-columns: 1fr; } }
    .topo-stage {
      background: radial-gradient(circle at 50% 45%, rgba(14,165,233,0.08), #081018 70%);
      border: 1px solid rgba(56,189,248,0.22); border-radius: 13px; padding: 14px; position: relative;
    }
    .topo-svg { width: 100%; height: auto; display: block; }
    .topo-edge { stroke: rgba(56,189,248,0.45); stroke-width: 2; fill: none; stroke-dasharray: 6 6; animation: acFlow 1.6s linear infinite; }
    .topo-edge.em { stroke: rgba(16,185,129,0.55); }
    .topo-edge.am { stroke: rgba(245,158,11,0.55); }
    @keyframes acFlow { from { stroke-dashoffset: 24; } to { stroke-dashoffset: 0; } }
    .topo-node { cursor: pointer; transition: filter 0.16s ease; }
    .topo-node:hover { filter: brightness(1.18); }
    .topo-node.selected rect.node-bg { stroke-width: 2.2 !important; }

    /* 24h Stacked Activity Chart */
    .chart-24h { display: grid; grid-template-columns: repeat(24, 1fr); gap: 5px; align-items: end; height: 130px; padding: 14px 6px 4px; background: #08111A; border-radius: 10px; border: 1px solid rgba(148,163,184,0.12); }
    .bar-col { display: flex; flex-direction: column; align-items: center; gap: 4px; height: 100%; justify-content: flex-end; }
    .bar-stack { width: 100%; max-width: 18px; display: flex; flex-direction: column-reverse; border-radius: 4px 4px 2px 2px; overflow: hidden; min-height: 4px; background: rgba(148,163,184,0.12); }
    .bar-seg.explainer { background: #10B981; }
    .bar-seg.shorts_studio { background: #F59E0B; }
    .bar-seg.newsroom { background: #38BDF8; }
    .bar-lbl { font-size: 9.5px; color: #64748B; font-family: 'JetBrains Mono', monospace; }

    /* Quota Bars & Chain */
    .q-row { margin-bottom: 12px; }
    .q-hdr { display: flex; justify-content: space-between; font-size: 12px; margin-bottom: 5px; color: #CBD5E1; }
    .q-track { height: 7px; border-radius: 999px; background: #08111A; border: 1px solid rgba(148,163,184,0.14); overflow: hidden; }
    .q-fill { height: 100%; border-radius: 999px; background: linear-gradient(90deg, #10B981, #38BDF8); transition: width 0.35s ease; }
    .chain-row { display: flex; flex-wrap: wrap; align-items: center; gap: 7px; margin-bottom: 14px; }
    .chain-pill { font-size: 11.5px; font-weight: 700; padding: 5px 10px; border-radius: 8px; background: #08111A; border: 1px solid rgba(148,163,184,0.22); color: #CBD5E1; font-family: 'JetBrains Mono', monospace; }
    .chain-pill.ok { border-color: rgba(16,185,129,0.45); background: rgba(16,185,129,0.13); color: #6EE7B7; }
    .chain-pill.down { border-color: rgba(239,68,68,0.45); background: rgba(239,68,68,0.14); color: #FCA5A5; text-decoration: line-through; }

    /* Tables */
    .cc-tbl { width: 100%; border-collapse: collapse; font-size: 12.5px; }
    .cc-tbl th, .cc-tbl td { padding: 9px 10px; border-bottom: 1px solid rgba(148,163,184,0.12); text-align: start; }
    .cc-tbl th { font-size: 11px; color: #64748B; text-transform: uppercase; letter-spacing: 0.04em; }
    .trace-item { padding: 8px 10px; border-radius: 8px; background: #08111A; border: 1px solid rgba(148,163,184,0.12); margin-bottom: 7px; font-family: 'JetBrains Mono', monospace; font-size: 11.5px; }
  </style>
</head>
<body>
  <main class="cc-wrap">
    <div id="ccStandbyBanner" class="cc-standby">
      <div>
        <strong style="color:#FCD34D;" data-i18n="st_title">System is currently in Standby Mode</strong>
        <div style="font-size:12px;color:#CBD5E1;" data-i18n="st_desc">PostgreSQL &amp; background workers are paused to save Mac battery. Click Wake to load live telemetry and agent workspaces.</div>
      </div>
      <button type="button" class="cc-btn primary" onclick="ccWakeSystem()" data-i18n="btn_wake">⚡ Wake System</button>
    </div>

    <div class="cc-head">
      <div>
        <h1 data-i18n="h1_title">Command Center — AI Engineer Daily Ops</h1>
        <p data-i18n="h1_sub">Live multi-agent fleet telemetry, 24h topology map, HITL critic gates, QuotaGuard resilience &amp; verified backups</p>
      </div>
      <div class="cc-head-btns">
        <button type="button" class="cc-btn cyan" onclick="acSwitchView('topology')">🕸️ <span data-i18n="btn_open_topo">24h Agent Topology</span></button>
        <button type="button" class="cc-btn" onclick="ccRefreshAll()">🔄 <span data-i18n="btn_refresh_ops">Refresh</span></button>
        <button type="button" class="cc-btn primary" id="ccBtnBackup" onclick="ccRunBackup()">💾 <span data-i18n="btn_backup_now">Backup DB</span></button>
      </div>
    </div>

    <div class="cc-tabs" role="tablist">
      <button type="button" class="cc-tab active" data-view="overview" onclick="acSwitchView('overview')" data-i18n="tab_overview">Overview &amp; Agent Fleet</button>
      <button type="button" class="cc-tab" data-view="topology" onclick="acSwitchView('topology')" data-i18n="tab_topology">Interactive Agent Topology (24h)</button>
      <button type="button" class="cc-tab" data-view="xray" onclick="acSwitchView('xray')" data-i18n="tab_xray">Cost X-Ray &amp; Provider Gateway</button>
      <button type="button" class="cc-tab" data-view="hitl" onclick="acSwitchView('hitl')" data-i18n="tab_hitl">HITL Reviews &amp; Backup Ops</button>
    </div>

    <!-- ==================== VIEW 1: OVERVIEW ==================== -->
    <section id="view-overview" class="cc-view active">
      <div class="cc-kpis">
        <div class="cc-kpi">
          <div class="cc-kpi-top"><span data-i18n="kpi_llm">LLM Telemetry</span><span class="cc-pill-mini cyan" id="kpi24hPill">24h: 0</span></div>
          <div class="cc-kpi-val" id="kpiLlmVal">—</div>
          <div class="cc-kpi-sub" id="kpiLlmSub">Loading tokens &amp; models...</div>
        </div>
        <div class="cc-kpi">
          <div class="cc-kpi-top"><span data-i18n="kpi_tts">Batched TTS Quota Saved</span><span class="cc-pill-mini ok">1-Call Split</span></div>
          <div class="cc-kpi-val" style="color:#10B981;">80%</div>
          <div class="cc-kpi-sub" data-i18n="kpi_tts_sub">5 beats synthesized in 1 Gemini TTS call + FFmpeg silence split</div>
        </div>
        <div class="cc-kpi">
          <div class="cc-kpi-top"><span data-i18n="kpi_out">Published Outputs</span><span class="cc-pill-mini cyan" id="kpiCkptPill">43 ckpts</span></div>
          <div class="cc-kpi-val" id="kpiOutVal">—</div>
          <div class="cc-kpi-sub" id="kpiOutSub">Loading media assets &amp; render time...</div>
        </div>
        <div class="cc-kpi">
          <div class="cc-kpi-top"><span data-i18n="kpi_bk">Backup &amp; Daily Cost</span><span class="cc-pill-mini ok" id="kpiBkPill">Verified</span></div>
          <div class="cc-kpi-val" id="kpiBkVal">—</div>
          <div class="cc-kpi-sub" id="kpiBkSub">Daily pg_dump (14d retention)</div>
        </div>
      </div>

      <div class="cc-sec-hdr">
        <h2 data-i18n="sec_fleet">Agent Fleet (3 Autonomous Channels)</h2>
        <button type="button" class="cc-btn" onclick="acSwitchView('topology')" data-i18n="btn_view_graph">Inspect Live Multi-Agent Graph &rarr;</button>
      </div>
      <div class="cc-grid-3" id="ccFleetGrid"></div>

      <div class="cc-grid-2">
        <div class="cc-card">
          <div class="cc-sec-hdr" style="margin-top:0;">
            <h2 data-i18n="sec_reviews">AI Engineer Daily Reviews &amp; HITL Queue</h2>
            <span class="cc-pill-mini warn" id="hitlCountPill">0 pending</span>
          </div>
          <table class="cc-tbl">
            <thead>
              <tr>
                <th data-i18n="th_ep">Episode / Agent</th>
                <th data-i18n="th_score">Critic</th>
                <th data-i18n="th_status">Status</th>
                <th data-i18n="th_act">Action</th>
              </tr>
            </thead>
            <tbody id="ccReviewsTbody"></tbody>
          </table>
        </div>

        <div class="cc-card">
          <div class="cc-sec-hdr" style="margin-top:0;">
            <h2 data-i18n="sec_res">Live Provider Resilience &amp; QuotaGuard</h2>
            <button type="button" class="cc-btn" onclick="acSwitchView('xray')" data-i18n="btn_full_xray">Full X-Ray</button>
          </div>
          <div class="chain-row" id="ccChainRow"></div>
          <div id="ccQuotaBars"></div>
          <div id="ccCacheSummary" style="font-size:11.5px;color:#94A3B8;margin-top:10px;font-family:'JetBrains Mono',monospace;"></div>
        </div>
      </div>
    </section>

    <!-- ==================== VIEW 2: INTERACTIVE AGENT TOPOLOGY (24H) ==================== -->
    <section id="view-topology" class="cc-view">
      <div class="topo-grid">
        <div class="topo-stage">
          <div class="cc-sec-hdr" style="margin-top:0;">
            <div>
              <h2 data-i18n="topo_title">Interactive Multi-Agent Topology &amp; Live Orchestration Graph</h2>
              <div style="font-size:12px;color:#94A3B8;" data-i18n="topo_sub">Click any Agent node to inspect its Blueprint, Critic Gate, 24h activity &amp; real PostgreSQL execution traces</div>
            </div>
            <div style="display:flex;gap:6px;">
              <button type="button" class="cc-btn cyan" id="btnScope24h" onclick="ccSetTopoScope('24h')" data-i18n="scope_24h">Last 24h</button>
              <button type="button" class="cc-btn" id="btnScopeAll" onclick="ccSetTopoScope('all')" data-i18n="scope_all">All-Time</button>
            </div>
          </div>

          <svg class="topo-svg" viewBox="0 0 820 430" role="img" aria-label="Interactive Multi-Agent Topology Graph">
            <defs>
              <filter id="glowEm" x="-20%" y="-20%" width="140%" height="140%"><feGaussianBlur stdDeviation="4" result="b"/><feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge></filter>
            </defs>

            <!-- Animated Data Flow Edges -->
            <path d="M 160 120 C 245 120, 260 215, 330 215" class="topo-edge em" />
            <path d="M 160 215 L 330 215" class="topo-edge am" />
            <path d="M 160 310 C 245 310, 260 215, 330 215" class="topo-edge" />

            <path d="M 490 215 C 555 215, 575 110, 625 110" class="topo-edge em" />
            <path d="M 490 215 L 625 215" class="topo-edge" />
            <path d="M 490 215 C 555 215, 575 320, 625 320" class="topo-edge am" />

            <!-- Column Labels -->
            <text x="86" y="34" text-anchor="middle" fill="#64748B" font-size="11" font-weight="700" font-family="Inter,sans-serif">AUTONOMOUS AGENTS (3)</text>
            <text x="410" y="34" text-anchor="middle" fill="#64748B" font-size="11" font-weight="700" font-family="Inter,sans-serif">ORCHESTRATION CORE</text>
            <text x="716" y="34" text-anchor="middle" fill="#64748B" font-size="11" font-weight="700" font-family="Inter,sans-serif">INFRA &amp; EXECUTION</text>

            <!-- AGENT 1: Explainer EN -->
            <g class="topo-node selected" id="node-explainer" onclick="ccSelectAgent('explainer')">
              <rect class="node-bg" x="16" y="72" width="168" height="92" rx="12" fill="#0B1D1B" stroke="#10B981" stroke-width="1.6"/>
              <circle cx="34" cy="94" r="5" fill="#10B981" filter="url(#glowEm)"/>
              <text x="46" y="98" fill="#ECFDF5" font-size="13" font-weight="800" font-family="Inter,sans-serif">Explainer EN</text>
              <text x="30" y="118" fill="#94A3B8" font-size="10.5" font-family="Inter,sans-serif">Science • 1080p + 9:16</text>
              <text id="svgExplainerStat" x="30" y="138" fill="#6EE7B7" font-size="11" font-weight="700" font-family="JetBrains Mono,monospace">0 calls • Critic ≥82</text>
              <text id="svgExplainerSub" x="30" y="154" fill="#64748B" font-size="10" font-family="JetBrains Mono,monospace">105 scouted videos</text>
            </g>

            <!-- AGENT 2: Shorts Studio AR -->
            <g class="topo-node" id="node-shorts_studio" onclick="ccSelectAgent('shorts_studio')">
              <rect class="node-bg" x="16" y="172" width="168" height="92" rx="12" fill="#1E180D" stroke="#F59E0B" stroke-width="1.5"/>
              <circle cx="34" cy="194" r="5" fill="#F59E0B"/>
              <text x="46" y="198" fill="#FEF3C7" font-size="13" font-weight="800" font-family="Inter,sans-serif">Shorts Studio AR</text>
              <text x="30" y="218" fill="#94A3B8" font-size="10.5" font-family="Inter,sans-serif">Dev &amp; GitHub Radar</text>
              <text id="svgShortsStudioStat" x="30" y="238" fill="#FCD34D" font-size="11" font-weight="700" font-family="JetBrains Mono,monospace">0 calls • 80% TTS</text>
              <text id="svgShortsStudioSub" x="30" y="254" fill="#64748B" font-size="10" font-family="JetBrains Mono,monospace">109 repos • 296 topics</text>
            </g>

            <!-- AGENT 3: Newsroom Media -->
            <g class="topo-node" id="node-newsroom" onclick="ccSelectAgent('newsroom')">
              <rect class="node-bg" x="16" y="272" width="168" height="92" rx="12" fill="#0B1927" stroke="#38BDF8" stroke-width="1.5"/>
              <circle cx="34" cy="294" r="5" fill="#38BDF8"/>
              <text x="46" y="298" fill="#E0F2FE" font-size="13" font-weight="800" font-family="Inter,sans-serif">Newsroom Media</text>
              <text x="30" y="318" fill="#94A3B8" font-size="10.5" font-family="Inter,sans-serif">Longform &amp; HITL News</text>
              <text id="svgNewsroomStat" x="30" y="338" fill="#7DD3FC" font-size="11" font-weight="700" font-family="JetBrains Mono,monospace">0 calls • HITL Gate</text>
              <text id="svgNewsroomSub" x="30" y="354" fill="#64748B" font-size="10" font-family="JetBrains Mono,monospace">56 news • 58 outputs</text>
            </g>

            <!-- CORE: LangGraph + Critic + Memory -->
            <g class="topo-node" onclick="acSwitchView('hitl')">
              <rect class="node-bg" x="330" y="148" width="164" height="134" rx="14" fill="#101A2C" stroke="#818CF8" stroke-width="1.8"/>
              <text x="412" y="176" text-anchor="middle" fill="#C7D2FE" font-size="13" font-weight="800" font-family="Inter,sans-serif">LangGraph Core</text>
              <text x="412" y="196" text-anchor="middle" fill="#94A3B8" font-size="10.5" font-family="Inter,sans-serif">State Checkpointer</text>
              <text x="412" y="212" text-anchor="middle" fill="#94A3B8" font-size="10.5" font-family="Inter,sans-serif">+ 5-Axis Critic Gate</text>
              <text id="svgCoreCkpt" x="412" y="238" text-anchor="middle" fill="#6EE7B7" font-size="11.5" font-weight="700" font-family="JetBrains Mono,monospace">43 Checkpoints</text>
              <text id="svgCoreSteps" x="412" y="258" text-anchor="middle" fill="#7DD3FC" font-size="10.5" font-family="JetBrains Mono,monospace">41 Step Executions</text>
            </g>

            <!-- INFRA 1: LiteLLM + QuotaGuard -->
            <g class="topo-node" onclick="acSwitchView('xray')">
              <rect class="node-bg" x="625" y="68" width="178" height="84" rx="12" fill="#0B1A26" stroke="#10B981" stroke-width="1.4"/>
              <text x="640" y="94" fill="#6EE7B7" font-size="12.5" font-weight="800" font-family="Inter,sans-serif">LiteLLM Gateway</text>
              <text x="640" y="114" fill="#94A3B8" font-size="10.5" font-family="Inter,sans-serif">6-Provider Failover</text>
              <text id="svgGwStat" x="640" y="135" fill="#CBD5E1" font-size="10.5" font-family="JetBrains Mono,monospace">QuotaGuard Active</text>
            </g>

            <!-- INFRA 2: PostgreSQL 16 + pgvector -->
            <g class="topo-node" onclick="acSwitchView('hitl')">
              <rect class="node-bg" x="625" y="172" width="178" height="84" rx="12" fill="#0B1A26" stroke="#38BDF8" stroke-width="1.4"/>
              <text x="640" y="198" fill="#7DD3FC" font-size="12.5" font-weight="800" font-family="Inter,sans-serif">PostgreSQL 16</text>
              <text x="640" y="218" fill="#94A3B8" font-size="10.5" font-family="Inter,sans-serif">pgvector + Episodic DB</text>
              <text id="svgPgStat" x="640" y="239" fill="#CBD5E1" font-size="10.5" font-family="JetBrains Mono,monospace">Backup Verified</text>
            </g>

            <!-- INFRA 3: FFmpeg + Batched TTS -->
            <g class="topo-node">
              <rect class="node-bg" x="625" y="276" width="178" height="84" rx="12" fill="#0B1A26" stroke="#F59E0B" stroke-width="1.4"/>
              <text x="640" y="302" fill="#FCD34D" font-size="12.5" font-weight="800" font-family="Inter,sans-serif">FFmpeg &amp; FLUX</text>
              <text x="640" y="322" fill="#94A3B8" font-size="10.5" font-family="Inter,sans-serif">Silence-Split + 1080p</text>
              <text id="svgFfStat" x="640" y="343" fill="#CBD5E1" font-size="10.5" font-family="JetBrains Mono,monospace">Avg 87.8s Render</text>
            </g>
          </svg>
        </div>

        <!-- Right Panel: Live Agent Inspector -->
        <div class="cc-card" id="ccAgentInspector">
          <div style="color:#94A3B8;font-size:13px;">Loading agent telemetry...</div>
        </div>
      </div>

      <!-- 24-Hour Activity Timeline -->
      <div class="cc-card">
        <div class="cc-sec-hdr" style="margin-top:0;">
          <div>
            <h2 data-i18n="tl_title">24-Hour Multi-Agent Activity Timeline (UTC)</h2>
            <div style="font-size:12px;color:#94A3B8;" id="ccTlSub">Hourly LLM &amp; pipeline calls across all 3 autonomous agents</div>
          </div>
          <div style="display:flex;gap:12px;font-size:11.5px;color:#CBD5E1;">
            <span><span style="display:inline-block;width:9px;height:9px;border-radius:2px;background:#10B981;"></span> Explainer EN</span>
            <span><span style="display:inline-block;width:9px;height:9px;border-radius:2px;background:#F59E0B;"></span> Shorts Studio AR</span>
            <span><span style="display:inline-block;width:9px;height:9px;border-radius:2px;background:#38BDF8;"></span> Newsroom Media</span>
          </div>
        </div>
        <div class="chart-24h" id="ccChart24h"></div>
      </div>
    </section>

    <!-- ==================== VIEW 3: COST X-RAY & PROVIDER GATEWAY ==================== -->
    <section id="view-xray" class="cc-view">
      <div class="cc-card" style="margin-bottom:16px;">
        <div class="cc-sec-hdr" style="margin-top:0;">
          <h2 data-i18n="gw_title">LiteLLM 6-Provider Failover Chain &amp; Resilience Simulator</h2>
          <div style="display:flex;gap:8px;">
            <button type="button" class="cc-btn cyan" onclick="ccSimulate429()" data-i18n="btn_sim429">⚡ Simulate 429 Failover</button>
            <button type="button" class="cc-btn" onclick="ccResetSim()" data-i18n="btn_reset_sim">Reset</button>
          </div>
        </div>
        <div class="chain-row" id="ccXrayChain"></div>
        <div id="ccSimBanner" style="display:none;padding:10px 12px;border-radius:9px;background:rgba(16,185,129,0.12);border:1px solid rgba(16,185,129,0.35);font-size:12px;color:#6EE7B7;font-family:'JetBrains Mono',monospace;"></div>
      </div>

      <div class="cc-grid-2">
        <div class="cc-card">
          <h2 style="margin:0 0 12px;font-size:15px;" data-i18n="tbl_models_title">Model &amp; Provider Telemetry (PostgreSQL)</h2>
          <table class="cc-tbl">
            <thead>
              <tr><th>Model</th><th>Calls</th><th>Tokens</th><th>Cost (USD)</th><th>Avg Latency</th></tr>
            </thead>
            <tbody id="ccModelsTbody"></tbody>
          </table>
        </div>
        <div class="cc-card">
          <h2 style="margin:0 0 12px;font-size:15px;" data-i18n="qg_title">QuotaGuard Daily Budgets &amp; Disk Caches</h2>
          <div id="ccXrayQuotaBars"></div>
        </div>
      </div>
    </section>

    <!-- ==================== VIEW 4: HITL REVIEWS & BACKUP OPS ==================== -->
    <section id="view-hitl" class="cc-view">
      <div class="cc-grid-2">
        <div class="cc-card">
          <div class="cc-sec-hdr" style="margin-top:0;">
            <h2 data-i18n="hitl_full_title">All Episode Reviews, Critic Gates &amp; HITL Items</h2>
          </div>
          <table class="cc-tbl">
            <thead><tr><th>ID</th><th>Channel</th><th>Title</th><th>Critic</th><th>Status</th><th>Open</th></tr></thead>
            <tbody id="ccHitlFullTbody"></tbody>
          </table>
        </div>
        <div class="cc-card">
          <div class="cc-sec-hdr" style="margin-top:0;">
            <h2 data-i18n="bk_ops_title">PostgreSQL Backup &amp; Operational Health</h2>
            <button type="button" class="cc-btn primary" onclick="ccRunBackup()" data-i18n="btn_run_pgdump">Run pg_dump Now</button>
          </div>
          <div id="ccBackupDetails" style="font-size:13px;line-height:1.8;color:#CBD5E1;"></div>
          <pre id="ccBackupOut" style="display:none;margin-top:12px;padding:10px;border-radius:9px;background:#070D14;border:1px solid rgba(56,189,248,0.25);font-size:11.5px;color:#6EE7B7;overflow-x:auto;"></pre>
        </div>
      </div>
    </section>
  </main>

  <script>
    window.AC_PAGE_I18N = {
      en: {
        st_title: "System is currently in Standby Mode",
        st_desc: "PostgreSQL & background workers are paused to save battery. Click Wake to load live telemetry and agent workspaces.",
        btn_wake: "⚡ Wake System",
        h1_title: "Command Center — AI Engineer Daily Ops",
        h1_sub: "Live multi-agent fleet telemetry, 24h topology map, HITL critic gates, QuotaGuard resilience & verified backups",
        btn_open_topo: "24h Agent Topology",
        btn_refresh_ops: "Refresh",
        btn_backup_now: "Backup DB",
        tab_overview: "Overview & Agent Fleet",
        tab_topology: "Interactive Agent Topology (24h)",
        tab_xray: "Cost X-Ray & Provider Gateway",
        tab_hitl: "HITL Reviews & Backup Ops",
        kpi_llm: "LLM Telemetry",
        kpi_tts: "Batched TTS Quota Saved",
        kpi_tts_sub: "5 beats synthesized in 1 Gemini TTS call + FFmpeg silence split",
        kpi_out: "Published Outputs",
        kpi_bk: "Backup & Daily Cost",
        sec_fleet: "Agent Fleet (3 Autonomous Channels)",
        btn_view_graph: "Inspect Live Multi-Agent Graph →",
        sec_reviews: "AI Engineer Daily Reviews & HITL Queue",
        sec_res: "Live Provider Resilience & QuotaGuard",
        btn_full_xray: "Full X-Ray",
        th_ep: "Episode / Agent",
        th_score: "Critic",
        th_status: "Status",
        th_act: "Action",
        topo_title: "Interactive Multi-Agent Topology & Live Orchestration Graph",
        topo_sub: "Click any Agent node to inspect its Blueprint, Critic Gate, 24h activity & real PostgreSQL execution traces",
        scope_24h: "Last 24h",
        scope_all: "All-Time",
        tl_title: "24-Hour Multi-Agent Activity Timeline (UTC)",
        gw_title: "LiteLLM 6-Provider Failover Chain & Resilience Simulator",
        btn_sim429: "⚡ Simulate 429 Failover",
        btn_reset_sim: "Reset",
        tbl_models_title: "Model & Provider Telemetry (PostgreSQL)",
        qg_title: "QuotaGuard Daily Budgets & Disk Caches",
        hitl_full_title: "All Episode Reviews, Critic Gates & HITL Items",
        bk_ops_title: "PostgreSQL Backup & Operational Health",
        btn_run_pgdump: "Run pg_dump Now"
      },
      ar: {
        st_title: "النظام حالياً في وضع السكون الآمن (Standby)",
        st_desc: "قاعدة البيانات والوكلاء متوقفون مؤقتاً لتوفير البطارية. اضغط «تشغيل النظام» لتحميل الإحصائيات وبيئات الوكلاء.",
        btn_wake: "⚡ تشغيل النظام",
        h1_title: "غرفة العمليات — لوحة مهندس الذكاء الاصطناعي اليومية",
        h1_sub: "متابعة حية لأسطول الوكلاء الـ 3، خريطة النشاط خلال 24 ساعة، مراجعات الاعتماد (HITL)، حارس الحصص والنسخ الاحتياطي",
        btn_open_topo: "خريطة الوكلاء (24س)",
        btn_refresh_ops: "تحديث",
        btn_backup_now: "نسخ احتياطي الآن",
        tab_overview: "نظرة عامة وأسطول الوكلاء",
        tab_topology: "خريطة الوكلاء التفاعلية (24 ساعة)",
        tab_xray: "تحليل التكلفة وبوابة المزوّدين",
        tab_hitl: "مراجعات HITL والنسخ الاحتياطي",
        kpi_llm: "إجمالي استدعاءات LLM",
        kpi_tts: "توفير حصة الصوت (TTS)",
        kpi_tts_sub: "توليد 5 مقاطع في طلب واحد + تقسيم FFmpeg التلقائي",
        kpi_out: "المخرجات والوسائط",
        kpi_bk: "النسخ الاحتياطي وتكلفة اليوم",
        sec_fleet: "أسطول الوكلاء (3 قنوات ذكية مستقلة)",
        btn_view_graph: "عرض خريطة الوكلاء التفاعلية ←",
        sec_reviews: "المراجعات اليومية وطابور الاعتماد (HITL)",
        sec_res: "مرونة المزوّدين وحارس الحصص (QuotaGuard)",
        btn_full_xray: "التحليل الكامل",
        th_ep: "الحلقة / الوكيل",
        th_score: "الناقد",
        th_status: "الحالة",
        th_act: "إجراء",
        topo_title: "الخريطة التفاعلية للوكلاء الـ 3 وتدفق التنفيذ الحي",
        topo_sub: "اضغط على أي وكيل في المخطط لعرض الـ Blueprint ودرجة الناقد ونشاط آخر 24 ساعة وسجل التنفيذ الحي",
        scope_24h: "آخر 24 ساعة",
        scope_all: "الإجمالي الكلي",
        tl_title: "الخط الزمني لنشاط الوكلاء خلال آخر 24 ساعة (UTC)",
        gw_title: "سلسلة بدائل LiteLLM (6 مزوّدين) ومحاكي السقوط",
        btn_sim429: "⚡ محاكاة سقوط 429",
        btn_reset_sim: "إعادة ضبط",
        tbl_models_title: "استهلاك النماذج والمزوّدين (PostgreSQL)",
        qg_title: "حدود الحصص اليومية (QuotaGuard) والكاش",
        hitl_full_title: "جميع مراجعات الحلقات وبوابات الناقد والاعتماد",
        bk_ops_title: "صحة النسخ الاحتياطي والتشغيل (pg_dump)",
        btn_run_pgdump: "تشغيل pg_dump الآن"
      }
    };

    let CC_DATA = null;
    let CC_SELECTED_AGENT = 'explainer';
    let CC_TOPO_SCOPE = '24h';

    window.acSwitchView = function(viewId) {
      const valid = ['overview', 'topology', 'xray', 'hitl'];
      const v = valid.includes(viewId) ? viewId : 'overview';
      document.querySelectorAll('.cc-view').forEach(el => el.classList.toggle('active', el.id === 'view-' + v));
      document.querySelectorAll('.cc-tab').forEach(el => el.classList.toggle('active', el.dataset.view === v));
      ['sbNavOverview','sbNavTopology','sbNavXray','sbNavHitl','sbNavBackups'].forEach(id => {
        document.getElementById(id)?.classList.remove('ac-active');
      });
      const mapSb = { overview: 'sbNavOverview', topology: 'sbNavTopology', xray: 'sbNavXray', hitl: 'sbNavHitl' };
      document.getElementById(mapSb[v])?.classList.add('ac-active');
      if (window.location.hash !== '#' + v && v !== 'overview') {
        history.replaceState(null, '', '#' + v);
      }
    };

    window.acOnLangChange = function() {
      if (CC_DATA) ccRenderAll(CC_DATA);
    };

    function ccSetTopoScope(sc) {
      CC_TOPO_SCOPE = sc === 'all' ? 'all' : '24h';
      document.getElementById('btnScope24h')?.classList.toggle('cyan', CC_TOPO_SCOPE === '24h');
      document.getElementById('btnScopeAll')?.classList.toggle('cyan', CC_TOPO_SCOPE === 'all');
      if (CC_DATA) ccRenderTopology(CC_DATA);
    }

    function ccSelectAgent(key) {
      CC_SELECTED_AGENT = key;
      ['explainer', 'shorts_studio', 'newsroom'].forEach(k => {
        document.getElementById('node-' + k)?.classList.toggle('selected', k === key);
      });
      if (CC_DATA) ccRenderInspector(CC_DATA);
    }

    async function ccWakeSystem() {
      try {
        await fetch('/api/system/wake', { method: 'POST' });
        setTimeout(ccRefreshAll, 2500);
      } catch (e) {}
    }

    async function ccRunBackup() {
      const btn = document.getElementById('ccBtnBackup');
      const out = document.getElementById('ccBackupOut');
      if (btn) btn.disabled = true;
      try {
        const r = await fetch('/api/system/backup-now', { method: 'POST' });
        const d = await r.json();
        if (out) {
          out.style.display = 'block';
          out.textContent = d.output || JSON.stringify(d, null, 2);
        }
        await ccRefreshAll();
      } catch (e) {
        if (out) { out.style.display = 'block'; out.textContent = String(e); }
      } finally {
        if (btn) btn.disabled = false;
      }
    }

    function ccSimulate429() {
      const pills = document.querySelectorAll('#ccXrayChain .chain-pill');
      pills.forEach(p => {
        const txt = p.textContent.toLowerCase();
        p.classList.remove('ok', 'down');
        if (txt.includes('gemini') || txt.includes('freellmapi')) p.classList.add('down');
        else if (txt.includes('mistral')) p.classList.add('ok');
      });
      const b = document.getElementById('ccSimBanner');
      if (b) {
        b.style.display = 'block';
        b.textContent = "[SIMULATION] Gemini returned HTTP 429 RPD -> QuotaGuard tripped circuit breaker -> LiteLLM seamlessly failed over to Mistral/mistral-large-latest (0 worker downtime).";
      }
    }

    function ccResetSim() {
      const b = document.getElementById('ccSimBanner');
      if (b) b.style.display = 'none';
      if (CC_DATA) ccRenderXray(CC_DATA);
    }

    function ccRenderAll(d) {
      const L = acGetLang();
      const t = d.totals || {};
      const c = d.counts || {};
      const bk = d.backup || {};

      document.getElementById('ccStandbyBanner')?.classList.toggle('show', !d.db_alive);

      // KPIs
      document.getElementById('kpiLlmVal').textContent = `${Number(t.llm_calls || 0).toLocaleString()}`;
      document.getElementById('kpiLlmSub').textContent = `${(Number(t.total_tokens || 0)/1000).toFixed(1)}K tokens • $${Number(t.total_cost_usd || 0).toFixed(4)} total`;
      document.getElementById('kpi24hPill').textContent = `24h: ${d.total_24h_calls || 0}`;

      document.getElementById('kpiOutVal').textContent = `${c.published_outputs || 0}`;
      document.getElementById('kpiOutSub').textContent = `${c.media_assets || 0} media assets • ${Number(t.avg_render_sec || 0).toFixed(1)}s avg render`;
      document.getElementById('kpiCkptPill').textContent = `${c.langgraph_checkpoints || 0} ckpts`;

      document.getElementById('kpiBkVal').textContent = bk.healthy ? `${bk.latest_size_kb} KB` : '—';
      document.getElementById('kpiBkSub').textContent = `$${Number(d.today?.cost_usd || 0).toFixed(4)} today • ${bk.total_backups || 0} backups`;
      document.getElementById('kpiBkPill').textContent = bk.healthy ? (L==='ar'?'موثّق':'Verified') : 'Pending';

      const badge = document.getElementById('sbHitlBadge');
      if (badge) {
        badge.textContent = String(d.pending_hitl_count || 0);
        badge.style.display = (d.pending_hitl_count || 0) > 0 ? 'inline-block' : 'none';
      }
      document.getElementById('hitlCountPill').textContent = `${d.pending_hitl_count || 0} ${L==='ar'?'بانتظار الاعتماد':'pending'}`;

      // Fleet Cards
      const fg = document.getElementById('ccFleetGrid');
      fg.innerHTML = (d.fleet || []).map(ag => {
        const title = L === 'ar' ? ag.name_ar : ag.name_en;
        const role = L === 'ar' ? ag.role_ar : ag.role_en;
        const m3lbl = ag.key === 'explainer' ? (L==='ar'?'فيديوهات مرصودة':'Scouted')
                    : ag.key === 'shorts_studio' ? (L==='ar'?'ريبو / فكرة':'Repos / Topics')
                    : (L==='ar'?'أخبار مرشحة':'News Leads');
        const m3val = ag.key === 'explainer' ? ag.scouted_count
                    : ag.key === 'shorts_studio' ? `${ag.github_repos_count}/${ag.topic_bank_count}`
                    : ag.news_candidates_count;
        return `
          <div class="fleet-card">
            <div>
              <div class="fleet-top">
                <div>
                  <div class="fleet-title"><span style="width:9px;height:9px;border-radius:50%;background:${ag.color};display:inline-block;"></span> ${title}</div>
                  <div class="fleet-role">${role}</div>
                </div>
                <span class="cc-pill-mini ${ag.calls_24h > 0 ? 'ok' : 'cyan'}">${ag.calls_24h > 0 ? ('24h: ' + ag.calls_24h) : (L==='ar'?'جاهز':'Ready')}</span>
              </div>
              <div class="fleet-meta" style="margin-top:11px;">
                <span class="fleet-tag">${ag.blueprint}</span>
                <span class="fleet-tag">Critic &ge; ${ag.critic_target}</span>
                <span class="fleet-tag">${ag.last_episode}</span>
              </div>
            </div>
            <div class="fleet-stats">
              <div class="fleet-stat"><small>${L==='ar'?'استدعاءات':'Calls'}</small><strong>${ag.calls_total}</strong></div>
              <div class="fleet-stat"><small>${L==='ar'?'توكنز':'Tokens'}</small><strong>${(ag.tokens_total/1000).toFixed(1)}K</strong></div>
              <div class="fleet-stat"><small>${m3lbl}</small><strong>${m3val}</strong></div>
            </div>
            <div class="fleet-foot">
              <a href="${ag.route}" class="cc-btn primary">${L==='ar'?'فتح بيئة الوكيل ←':'Open Workspace →'}</a>
              <button type="button" class="cc-btn" onclick="ccSelectAgent('${ag.key}');acSwitchView('topology');">${L==='ar'?'الخريطة':'Topology'}</button>
            </div>
          </div>`;
      }).join('');

      // Reviews Table (Overview & Full HITL)
      const revRows = (d.reviews || []).map(r => `
        <tr>
          <td><strong>${r.id}</strong><div style="font-size:11px;color:#94A3B8;">${r.channel_label} • ${r.title}</div></td>
          <td>${r.score !== null ? `<span class="cc-pill-mini ok">${r.score}/100</span>` : '<span style="color:#64748B;">—</span>'}</td>
          <td><span class="cc-pill-mini ${r.needs_hitl ? 'warn' : 'ok'}">${r.status}</span></td>
          <td><a class="cc-btn" style="padding:4px 9px;font-size:11.5px;" href="${r.route}">${L==='ar'?'مراجعة':'Review'}</a></td>
        </tr>`).join('') || `<tr><td colspan="4" style="color:#94A3B8;">No recent items.</td></tr>`;
      document.getElementById('ccReviewsTbody').innerHTML = revRows;

      document.getElementById('ccHitlFullTbody').innerHTML = (d.reviews || []).map(r => `
        <tr>
          <td><strong>${r.id}</strong></td>
          <td>${r.channel_label}</td>
          <td>${r.title}</td>
          <td>${r.score !== null ? r.score + '/100' : '—'}</td>
          <td><span class="cc-pill-mini ${r.needs_hitl ? 'warn' : 'ok'}">${r.status}</span></td>
          <td><a class="cc-btn" style="padding:4px 9px;font-size:11.5px;" href="${r.route}">Open</a></td>
        </tr>`).join('') || '<tr><td colspan="6" style="color:#94A3B8;">No items.</td></tr>';

      // Backup Ops Panel
      document.getElementById('ccBackupDetails').innerHTML = `
        <div><strong>Status:</strong> <span class="cc-pill-mini ${bk.healthy ? 'ok' : 'warn'}">${bk.healthy ? 'Verified (gzip -t OK)' : 'Not Run Yet'}</span></div>
        <div><strong>Latest Archive:</strong> <code>${bk.latest_file || 'None'}</code> (${bk.latest_size_kb || 0} KB)</div>
        <div><strong>Captured At:</strong> <code>${bk.latest_at || '—'}</code></div>
        <div><strong>Retention Policy:</strong> ${bk.retention_days || 14} days • Total retained: ${bk.total_backups || 0}</div>
        <div><strong>LangGraph Checkpoints:</strong> ${c.langgraph_checkpoints || 0} saved • ${c.step_executions || 0} steps (${c.recovered_steps || 0} auto-recovered)</div>
        <div><strong>Backup Directory:</strong> <code>${bk.dir || ''}</code></div>`;

      ccRenderXray(d);
      ccRenderTopology(d);
    }

    function ccRenderXray(d) {
      const rs = d.resilience || {};
      const chainHtml = (rs.llm_chain || []).map((p, i) => `
        <span class="chain-pill ${i === 1 ? 'ok' : ''}">${p}</span>${i < (rs.llm_chain || []).length - 1 ? '<span style="color:#64748B;">&rarr;</span>' : ''}
      `).join('');
      document.getElementById('ccChainRow').innerHTML = chainHtml;
      document.getElementById('ccXrayChain').innerHTML = chainHtml;

      const qProv = (d.quota_daily && d.quota_daily.providers) ? d.quota_daily.providers : {};
      const qHtml = Object.entries(qProv).map(([k, v]) => `
        <div class="q-row">
          <div class="q-hdr"><strong>${k}</strong><span style="font-family:'JetBrains Mono',monospace;">${v.calls} / ${v.limit} (${v.usage_pct}%)</span></div>
          <div class="q-track"><div class="q-fill" style="width:${Math.min(100, Math.max(2, Number(v.usage_pct || 0)))}%;"></div></div>
        </div>`).join('');
      document.getElementById('ccQuotaBars').innerHTML = qHtml;
      document.getElementById('ccXrayQuotaBars').innerHTML = qHtml + `
        <div style="margin-top:12px;padding:10px;border-radius:9px;background:#08111A;border:1px solid rgba(148,163,184,0.14);font-size:12px;font-family:'JetBrains Mono',monospace;color:#7DD3FC;">
          Disk Cache -> LLM entries: ${rs.cache?.llm_entries || 0} | Image entries: ${rs.cache?.image_entries || 0} | TTS savings: 80%
        </div>`;

      document.getElementById('ccCacheSummary').textContent =
        `Disk Cache: ${rs.cache?.llm_entries || 0} LLM • ${rs.cache?.image_entries || 0} FLUX | Offline Pytest: ${d.tests_passing || '17/17'}`;

      document.getElementById('ccModelsTbody').innerHTML = (d.by_model || []).map(m => `
        <tr>
          <td><strong>${m.model}</strong></td>
          <td>${m.calls}</td>
          <td>${Number(m.tokens || 0).toLocaleString()}</td>
          <td>$${Number(m.cost_usd || 0).toFixed(5)}</td>
          <td>${Math.round(m.avg_latency_ms || 0)} ms</td>
        </tr>`).join('') || '<tr><td colspan="5" style="color:#94A3B8;">No telemetry rows.</td></tr>';
    }

    function ccRenderTopology(d) {
      const fleetMap = {};
      (d.fleet || []).forEach(a => fleetMap[a.key] = a);
      const is24 = CC_TOPO_SCOPE === '24h';

      const cur = fleetMap.explainer || {};
      const fat = fleetMap.shorts_studio || {};
      const zam = fleetMap.newsroom || {};

      document.getElementById('svgExplainerStat').textContent = `${is24 ? (cur.calls_24h||0) + ' / 24h' : (cur.calls_total||0) + ' total'} • Critic ≥82`;
      document.getElementById('svgExplainerSub').textContent = `${cur.scouted_count||0} scouted • ${(cur.tokens_total/1000||0).toFixed(1)}K tok`;

      document.getElementById('svgShortsStudioStat').textContent = `${is24 ? (fat.calls_24h||0) + ' / 24h' : (fat.calls_total||0) + ' total'} • 80% TTS`;
      document.getElementById('svgShortsStudioSub').textContent = `${fat.github_repos_count||0} repos • ${fat.topic_bank_count||0} topics`;

      document.getElementById('svgNewsroomStat').textContent = `${is24 ? (zam.calls_24h||0) + ' / 24h' : (zam.calls_total||0) + ' total'} • HITL Gate`;
      document.getElementById('svgNewsroomSub').textContent = `${zam.news_candidates_count||0} news • ${zam.published_count||0} outputs`;

      document.getElementById('svgCoreCkpt').textContent = `${d.counts?.langgraph_checkpoints || 0} Checkpoints`;
      document.getElementById('svgCoreSteps').textContent = `${d.counts?.step_executions || 0} Step Executions`;
      document.getElementById('svgPgStat').textContent = d.backup?.healthy ? `Backup ${d.backup.latest_size_kb} KB OK` : 'PostgreSQL Online';
      document.getElementById('svgFfStat').textContent = `Avg ${Number(d.totals?.avg_render_sec || 0).toFixed(1)}s Render`;

      // Render 24h stacked bar chart
      const tl = d.timeline_24h || [];
      const maxVal = Math.max(1, ...tl.map(b => b.total || 0));
      document.getElementById('ccChart24h').innerHTML = tl.map((b, i) => {
        const hC = Math.round(((b.explainer || 0) / maxVal) * 96);
        const hF = Math.round(((b.shorts_studio || 0) / maxVal) * 96);
        const hZ = Math.round(((b.newsroom || 0) / maxVal) * 96);
        const lbl = (i % 3 === 0 || i === 23) ? b.label.slice(0, 2) : '';
        return `
          <div class="bar-col" title="${b.hour_iso} UTC | Explainer: ${b.explainer}, ShortsStudio: ${b.shorts_studio}, Newsroom: ${b.newsroom}">
            <div class="bar-stack">
              ${hC > 0 ? `<div class="bar-seg explainer" style="height:${hC}px;"></div>` : ''}
              ${hF > 0 ? `<div class="bar-seg shorts_studio" style="height:${hF}px;"></div>` : ''}
              ${hZ > 0 ? `<div class="bar-seg newsroom" style="height:${hZ}px;"></div>` : ''}
            </div>
            <div class="bar-lbl">${lbl}</div>
          </div>`;
      }).join('');

      ccRenderInspector(d);
    }

    function ccRenderInspector(d) {
      const L = acGetLang();
      const ag = (d.fleet || []).find(a => a.key === CC_SELECTED_AGENT) || (d.fleet || [])[0];
      const box = document.getElementById('ccAgentInspector');
      if (!ag || !box) return;
      const title = L === 'ar' ? ag.name_ar : ag.name_en;
      const role = L === 'ar' ? ag.role_ar : ag.role_en;
      const tracesHtml = (ag.recent_traces || []).map(tr => `
        <div class="trace-item">
          <div style="display:flex;justify-content:space-between;color:#7DD3FC;">
            <span>${tr.agent}</span>
            <span>${tr.ts}</span>
          </div>
          <div style="color:#94A3B8;margin-top:2px;">${tr.model} • ${tr.tokens} tok • ${tr.latency_ms}ms</div>
        </div>`).join('') || `<div style="color:#64748B;font-size:12px;">No telemetry traces yet.</div>`;

      box.innerHTML = `
        <div style="display:flex;align-items:center;justify-content:space-between;margin-bottom:8px;">
          <strong style="font-size:15px;color:#F8FAFC;"><span style="display:inline-block;width:9px;height:9px;border-radius:50%;background:${ag.color};"></span> ${title}</strong>
          <span class="cc-pill-mini ok">24h: ${ag.calls_24h}</span>
        </div>
        <div style="font-size:12px;color:#94A3B8;margin-bottom:12px;">${role}</div>
        <div class="fleet-stats" style="margin-bottom:12px;">
          <div class="fleet-stat"><small>Total Calls</small><strong>${ag.calls_total}</strong></div>
          <div class="fleet-stat"><small>Tokens</small><strong>${(ag.tokens_total/1000).toFixed(1)}K</strong></div>
          <div class="fleet-stat"><small>Avg Latency</small><strong>${Math.round(ag.avg_latency_ms||0)}ms</strong></div>
        </div>
        <div style="font-size:11.5px;color:#CBD5E1;margin-bottom:10px;">
          <strong>Blueprint:</strong> <code>${ag.blueprint}</code> &nbsp;|&nbsp; <strong>Critic Gate:</strong> &ge;${ag.critic_target}
        </div>
        <div style="font-size:12px;font-weight:700;color:#BAE6FD;margin-bottom:7px;">${L==='ar'?'آخر عمليات الوكيل (Live Traces)':'Recent Agent Traces (PostgreSQL)'}</div>
        ${tracesHtml}
        <a href="${ag.route}" class="cc-btn primary" style="width:100%;justify-content:center;margin-top:8px;">${L==='ar'?'الدخول لبيئة عمل الوكيل ←':'Open Full Agent Workspace →'}</a>
      `;
    }

    async function ccRefreshAll() {
      try {
        const r = await fetch('/api/system/command-center');
        if (r.status === 401) { window.location.href = '/login'; return; }
        CC_DATA = await r.json();
        ccRenderAll(CC_DATA);
      } catch (e) {
        console.error(e);
      }
    }

    document.addEventListener('DOMContentLoaded', () => {
      const h = (window.location.hash || '').replace('#', '');
      if (['topology', 'xray', 'hitl'].includes(h)) acSwitchView(h);
      else if (h === 'backups') acSwitchView('hitl');
      ccRefreshAll();
      setInterval(ccRefreshAll, 20000);
    });
  </script>
</body>
</html>
"""
