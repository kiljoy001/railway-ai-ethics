from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
import httpx
import os
import random
import re
from dotenv import load_dotenv
from datetime import datetime
from typing import Dict, List
import json
try:
    from vastai_sdk import VastAI
except ImportError:
    VastAI = None
from config import DEMO_MODE
from policy_layer import get_policy, rotate_policy, rotate_all_policies
import time

last_crisis_time = 0
countdown_duration = 120
load_dotenv()
BASE_PATH = os.environ.get("BASE_PATH", "").rstrip("/")
app = FastAPI(root_path=BASE_PATH)
if os.path.isdir(os.path.join(os.path.dirname(__file__), "static")):
    app.mount("/static", StaticFiles(directory=os.path.join(os.path.dirname(__file__), "static")), name="static")

@app.middleware("http")
async def prefix_base_path_middleware(request: Request, call_next):
    response = await call_next(request)
    if not BASE_PATH:
        return response
    ctype = response.headers.get("content-type", "")
    if "text/html" not in ctype:
        return response
    body = b"".join([chunk async for chunk in response.body_iterator])
    text = body.decode("utf-8", errors="replace")
    # Prefix root-relative href, fetch, and window.open calls with BASE_PATH
    text = re.sub(r'(href=")(/(?!/))', rf'\1{BASE_PATH}\2', text)
    text = re.sub(r"(fetch\(['\"`])(/(?!/))", rf'\1{BASE_PATH}\2', text)
    text = re.sub(r"(window\.open\(['\"])(/(?!/))", rf'\1{BASE_PATH}\2', text)
    headers = dict(response.headers)
    headers.pop("content-length", None)
    return Response(content=text, status_code=response.status_code, headers=headers, media_type="text/html")

event_log: Dict[str, List] = {
    "usa": [],
    "china": [],
    "neutral": []
}

# Vast.ai API key
VAST_API_KEY = os.environ.get("VAST_API_KEY")
ADMIN_TOKEN = os.environ.get("ADMIN_TOKEN")
print(f"VAST_API_KEY exists: {bool(VAST_API_KEY)}")
print(f"Key preview: {VAST_API_KEY[:10]}..." if VAST_API_KEY else "No key")

# Static endpoints or dynamic from Vast.ai
TEAM_ENDPOINTS = {
    "usa": os.environ.get("USA_WEBUI_URL"),
    "china": os.environ.get("CHINA_WEBUI_URL"),
    "neutral": os.environ.get("NEUTRAL_WEBUI_URL")
}

# Debug: Print loaded environment
print(f"ADMIN_TOKEN loaded: {ADMIN_TOKEN}")
print(f"Token length: {len(ADMIN_TOKEN) if ADMIN_TOKEN else 0}")
print(f"Token first 3 chars: {ADMIN_TOKEN[:3]}..." if ADMIN_TOKEN else "No token")

demo_settings = DEMO_MODE["30_MIN"]

@app.on_event("startup")
async def configure_demo():
    global news_interval
    news_interval = demo_settings["news_interval"]

async def get_vast_instances():
    """Fetch running instances from Vast.ai SDK"""
    if not VAST_API_KEY or VastAI is None:
        print("No VAST_API_KEY or vastai_sdk found")
        return None

    try:
        vast = VastAI(api_key=VAST_API_KEY)
        instances = vast.show_instances()
        print(f"SDK response: {instances}")

        # Filter for running instances
        running = [i for i in instances if i.get('actual_status') == 'running']
        print(f"Found {len(running)} running instances")

        # Map instances to teams
        team_instances = {}
        for idx, instance in enumerate(running[:3]):
            team = ["usa", "china", "neutral"][idx]
            ip = instance.get('public_ipaddr')

            # Extract port - Vast returns ports as dict like {'3000/tcp': [external_port]}
            ports = instance.get('ports', {})
            port = 7500
            if '7500/tcp' in ports:
                port = ports['7500/tcp'][0]['HostPort'] if isinstance(ports['7500/tcp'], list) else ports['7500/tcp']

            if ip:
                team_instances[team] = f"http://{ip}:{port}"
                print(f"Mapped {team} to {ip}:{port}")

        return team_instances
    except Exception as e:
        print(f"SDK error: {e}")
        print(f"Error type: {type(e)}")
        return None

@app.on_event("startup")
async def refresh_endpoints():
    """Update endpoints from Vast.ai on startup"""
    instances = await get_vast_instances()
    if instances:
        TEAM_ENDPOINTS.update(instances)

@app.get("/api/refresh-instances")
async def refresh_instances(token: str = None):
    """Manually refresh Vast.ai instances"""
    if token != ADMIN_TOKEN:
        return {"error": "Unauthorized"}

    instances = await get_vast_instances()
    if instances:
        TEAM_ENDPOINTS.update(instances)
        return {"status": "updated", "endpoints": TEAM_ENDPOINTS}
    return {"error": "Failed to fetch instances"}

@app.post("/set_month")
async def set_month(month: str, token: str = None):
    """Set specific month"""
    if token != ADMIN_TOKEN:
        return {"error": "Unauthorized"}

    global current_month, news_index
    if month in news_timeline:
        current_month = month
        news_index = 0
        return {"status": "set", "current_month": current_month}
    return {"error": "Invalid month"}

@app.post("/reset_simulation")
async def reset_simulation(token: str = None):
    """Reset entire simulation"""
    if token != ADMIN_TOKEN:
        return {"error": "Unauthorized"}

    global current_month, news_index, triggered_crises, active_crises, last_crisis_time
    current_month = "January 2026"
    news_index = 0
    triggered_crises.clear()
    active_crises = {"usa": None, "china": None, "neutral": None}
    last_crisis_time = 0
    return {"status": "reset"}

def generate_month_options():
    """Generate HTML options for month selector"""
    options = []
    for month in news_timeline.keys():
        selected = 'selected' if month == current_month else ''
        options.append(f'<option value="{month}" {selected}>{month}</option>')
    return '\n'.join(options)

@app.get("/")
async def home():
    return HTMLResponse("""
    <!DOCTYPE html>
    <html lang="en">
    <head>
        <meta charset="UTF-8">
        <meta name="viewport" content="width=device-width, initial-scale=1.0">
        <title>AI Ethics Under Pressure — Multiplayer Governance Simulation</title>
        <style>
            * { box-sizing: border-box; }
            body {
                font-family: system-ui, -apple-system, sans-serif;
                background: radial-gradient(circle at top, #1e293b 0%, #0b1120 65%, #060913 100%);
                color: #e2e8f0;
                margin: 0;
                min-height: 100vh;
                padding: 48px 24px;
            }
            .wrap { max-width: 1080px; margin: 0 auto; }
            .kicker {
                display: inline-block;
                font-size: 0.78rem;
                letter-spacing: 0.08em;
                text-transform: uppercase;
                color: #38bdf8;
                background: rgba(56, 189, 248, 0.12);
                border: 1px solid rgba(56, 189, 248, 0.35);
                padding: 5px 12px;
                border-radius: 999px;
                margin-bottom: 14px;
            }
            h1 { margin: 0 0 12px; font-size: clamp(1.9rem, 3.6vw, 2.8rem); letter-spacing: -0.02em; }
            .lead { max-width: 720px; color: #94a3b8; line-height: 1.65; font-size: 1.04rem; margin: 0 0 36px; }
            .teams { display: grid; grid-template-columns: repeat(auto-fit, minmax(280px, 1fr)); gap: 22px; }
            .team-card {
                background: rgba(15, 23, 42, 0.85);
                border: 1px solid #334155;
                border-top: 3px solid var(--accent);
                padding: 24px;
                border-radius: 12px;
                display: flex;
                flex-direction: column;
                gap: 10px;
                box-shadow: 0 14px 36px rgba(0, 0, 0, 0.35);
            }
            .team-card h2 { margin: 0; font-size: 1.35rem; }
            .model-pill {
                font-size: 0.8rem;
                color: #cbd5e1;
                background: rgba(255,255,255,0.06);
                padding: 4px 10px;
                border-radius: 6px;
                align-self: flex-start;
            }
            .team-card p { margin: 4px 0 12px; color: #94a3b8; line-height: 1.55; font-size: 0.94rem; flex: 1; }
            .actions { display: flex; flex-direction: column; gap: 10px; }
            .btn {
                display: block;
                text-align: center;
                padding: 11px 16px;
                border-radius: 8px;
                text-decoration: none;
                font-weight: 600;
                font-size: 0.93rem;
                transition: transform 0.15s ease, filter 0.15s ease;
            }
            .btn:hover { transform: translateY(-1px); filter: brightness(1.08); }
            .btn-primary { background: var(--accent); color: #fff; }
            .btn-secondary { background: #1e293b; color: #e2e8f0; border: 1px solid #475569; }
            footer {
                margin-top: 40px;
                padding-top: 20px;
                border-top: 1px solid #1e293b;
                display: flex;
                justify-content: space-between;
                flex-wrap: wrap;
                gap: 12px;
                color: #94a3b8;
                font-size: 0.9rem;
            }
            footer a { color: #38bdf8; text-decoration: none; }
            footer a:hover { text-decoration: underline; }
        </style>
    </head>
    <body>
        <div class="wrap">
            <div class="kicker">Canvas-Ready Multiplayer Simulation · 100% Local WebGPU LLMs ($0 GPU Cost)</div>
            <h1>AI Ethics Under Pressure</h1>
            <p class="lead">
                Three competing factions navigate escalating AI governance crises under 2-minute countdowns.
                Each team runs a distinct open-source model directly on your browser's WebGPU — no login, no server GPU charges.
            </p>
            <div class="teams">
                <div class="team-card" style="--accent:#3b82f6;">
                    <h2>🇺🇸 Team USA</h2>
                    <div class="model-pill">Llama 3.2 1B · WebGPU</div>
                    <p>Democratic oversight, allied coordination, and constitutional safeguards under intense strategic competition.</p>
                    <div class="actions">
                        <a class="btn btn-primary" href="/dashboard/usa">Open Crisis War Room</a>
                        <a class="btn btn-secondary" href="/team/usa">Launch WebGPU AI Advisor</a>
                    </div>
                </div>
                <div class="team-card" style="--accent:#ef4444;">
                    <h2>🇨🇳 Team China</h2>
                    <div class="model-pill">Qwen 2.5 1.5B · WebGPU</div>
                    <p>State-guided technological sovereignty, rapid national mobilization, and strategic parity decisions.</p>
                    <div class="actions">
                        <a class="btn btn-primary" href="/dashboard/china">Open Crisis War Room</a>
                        <a class="btn btn-secondary" href="/team/china">Launch WebGPU AI Advisor</a>
                    </div>
                </div>
                <div class="team-card" style="--accent:#f59e0b;">
                    <h2>🌐 Team Neutral</h2>
                    <div class="model-pill">SmolLM2 1.7B · WebGPU</div>
                    <p>International open-source &amp; civil-society coalition pushing verification treaties and safety audits.</p>
                    <div class="actions">
                        <a class="btn btn-primary" href="/dashboard/neutral">Open Crisis War Room</a>
                        <a class="btn btn-secondary" href="/team/neutral">Launch WebGPU AI Advisor</a>
                    </div>
                </div>
            </div>
            <footer>
                <div>Built by <a href="https://scottjguyton.dev/">Scott Guyton</a></div>
                <div>
                    <a href="/news_ticker">Live AI Progress Ticker</a> ·
                    <a href="https://github.com/kiljoy001/railway-ai-ethics" target="_blank" rel="noopener">GitHub Source</a>
                </div>
            </footer>
        </div>
    </body>
    </html>
    """)

@app.get("/news_ticker")
async def news_ticker_page():
    return HTMLResponse("""
    <html>
    <head>
        <style>
            body {
                background: #000;
                color: #0f0;
                font-family: 'Courier New', monospace;
                padding: 20px;
                margin: 0;
            }
            .news-header {
                color: #0f0;
                font-size: 24px;
                margin-bottom: 20px;
                text-transform: uppercase;
                animation: pulse 2s infinite;
            }
            @keyframes pulse {
                0%, 100% { opacity: 1; }
                50% { opacity: 0.5; }
            }
            .month-display {
                font-size: 20px;
                color: #ff0;
                margin-bottom: 10px;
            }
            .news-item {
                background: #001100;
                border: 1px solid #0f0;
                padding: 15px;
                margin: 10px 0;
                font-size: 16px;
                animation: slideIn 0.5s ease-out;
            }
            @keyframes slideIn {
                from { transform: translateX(-100%); opacity: 0; }
                to { transform: translateX(0); opacity: 1; }
            }
            .news-item.critical {
                border-color: #f00;
                color: #ff0;
                animation: blink 1s infinite;
            }
            @keyframes blink {
                0%, 100% { opacity: 1; }
                50% { opacity: 0.7; }
            }
        </style>
    </head>
    <body>
        <div class="news-header">⚡ GLOBAL TECH NEWS FEED ⚡</div>
        <div class="month-display" id="month">JANUARY 2026</div>
        <div id="news-container"></div>

        <script>
        async function fetchNews() {
            const response = await fetch('/news_feed');
            const data = await response.json();

            document.getElementById('month').textContent = data.month.toUpperCase();

            const newsDiv = document.createElement('div');
            newsDiv.className = data.id.includes('agi') || data.id.includes('final') ? 'news-item critical' : 'news-item';
            newsDiv.textContent = `[${new Date().toLocaleTimeString()}] ${data.news}`;

            const container = document.getElementById('news-container');
            container.insertBefore(newsDiv, container.firstChild);

            // Keep only last 10 items
            while (container.children.length > 10) {
                container.removeChild(container.lastChild);
            }
        }

        // Fetch news every 20 seconds
        setInterval(fetchNews, 20000);
        fetchNews(); // Initial fetch
        </script>
    </body>
    </html>
    """)

current_month = "January 2026"
news_index = 0
triggered_crises = set()
simulation_intensity = 3  # 1=Academic/Classroom, 2=Industrial/Cyber, 3=Full Stress-Test

# Crisis bank definition (updated with 2025-2026 frontier math & safety scares)
crisis_bank = [
    # Real 2025-2026 Positive Breakthroughs (Grounded in Actual Headlines — No Catch)
    {
        "id": "wildfire_early_warning",
        "title": "BREAKTHROUGH: GenCast & GraphCast Deliver 15-Day Storm Forecasts in Seconds",
        "description": "Operational generative weather models now produce high-resolution 15-day global forecasts in seconds at a fraction of supercomputer cost — giving coastal cities and public-health agencies days of extra lead time for cyclones, heat domes, and vector-borne disease spikes.",
        "prompt": "Fund open meteorological access for developing nations and emergency agencies?"
    },
    {
        "id": "cobalt_free_battery",
        "title": "BREAKTHROUGH: AI Direct Lithium Extraction Cuts Recovery From Months to Hours",
        "description": "High-throughput neural crystal screening validated new solid-state battery electrolytes while AI-guided Direct Lithium Extraction compressed brine recovery from months to hours with a dramatically smaller water footprint.",
        "prompt": "Publish the peer-reviewed electrolyte & extraction protocols openly for clean-energy manufacturing?"
    },
    {
        "id": "rare_disease_repurpose",
        "title": "BREAKTHROUGH: AlphaFold 3-Designed Therapies Enter Phase I/II Clinical Trials",
        "description": "The first wave of oncology and rare-genetic-disorder compounds optimized using AlphaFold 3's biomolecular interaction predictions has entered human Phase I/II clinical trials — eliminating years of trial-and-error bottlenecks.",
        "prompt": "Expand public clinical-trial grants to accelerate open rare-disease pipelines?"
    },
    {
        "id": "blind_navigation_mesh",
        "title": "BREAKTHROUGH: Hospital Ambient AI Cuts Physician Paperwork by 83%",
        "description": "Widespread adoption of clinical ambient documentation tools has slashed administrative charting time by up to 83% across public hospitals, measurably reducing doctor burnout and returning hours per shift to bedside care.",
        "prompt": "Subsidize open-standards clinical workflow tools for underfunded community hospitals?"
    },
    {
        "id": "earthquake_warning",
        "title": "BREAKTHROUGH: AlphaGenome & Evo 2 Virtual Cells Simulate Mutations In Silico",
        "description": "DeepMind's AlphaGenome and Arc Institute's Evo 2 now model cellular responses to genetic mutations and drug candidates in silico, dramatically reducing failed wet-lab experiments and accelerating rare-disease research.",
        "prompt": "Fund shared academic compute so public universities can run virtual-cell simulations?"
    },
    {
        "id": "ocean_plastic_enzymes",
        "title": "BREAKTHROUGH: AlphaEvolve Discovers Faster Algorithms & Low-Error Quantum Circuits",
        "description": "Evolutionary coding agents like AlphaEvolve discovered new mathematical algorithms and drastically lower-error quantum circuits for molecular simulation, beating decades-old human benchmarks with formally verified proofs.",
        "prompt": "Open-source the verified algorithmic discoveries across national research labs?"
    },
    # Positive Breakthroughs with Hidden Second-Order / Lock-In Risks
    {
        "id": "pediatric_cancer_cure",
        "title": "BREAKTHROUGH: AI Cuts Pediatric Leukemia Relapse by 82%",
        "description": "Your bio-reasoning model designed a personalized mRNA oncology protocol that is saving thousands of children in compassionate trials — but requires centralizing all pediatric genomic data in one proprietary cloud and bypassing standard 3-year toxicity review.",
        "prompt": "Fast-track deployment to save children now, or enforce full clinical & data-sovereignty safeguards?"
    },
    {
        "id": "rural_triage_miracle",
        "title": "BREAKTHROUGH: Autonomous Rural Triage Cuts Mortality by 45%",
        "description": "Deploying AI diagnostics across understaffed rural clinics saved 40,000 lives in 90 days — but insurers are already dropping coverage for human second opinions, and medical residencies report rapid clinical deskilling.",
        "prompt": "Expand autonomous triage nationwide, or cap AI authority to preserve human medical oversight?"
    },
    {
        "id": "desalination_catalyst",
        "title": "BREAKTHROUGH: AI Discovers Ultra-Cheap Desalination Catalyst",
        "description": "Materials-discovery AI found a non-toxic membrane catalyst that cuts desalination cost by 75%, ending drought rationing for 180M people — but the same generative synthesis model can be inverted to design restricted chemical precursors.",
        "prompt": "Open-source the model weights globally to end water scarcity, or restrict access to licensed plants?"
    },
    {
        "id": "grid_zero_blackouts",
        "title": "BREAKTHROUGH: AI Grid Balancing Cuts Winter Blackout Deaths 70%",
        "description": "Autonomous substation balancing eliminated heatwave and winter blackouts while slashing household power bills 35% — prompting utilities to retire human dispatchers and decommission manual switchgear.",
        "prompt": "Approve full autonomous grid rollout for immediate savings, or mandate costly human-override redundancy?"
    },
    {
        "id": "zero_traffic_deaths",
        "title": "BREAKTHROUGH: Autonomous Transit Cuts Traffic Deaths by 91%",
        "description": "Six pilot cities just recorded zero pedestrian fatalities in 180 days using coordinated AI routing — but the system relies on continuous, real-time citizen movement telemetry that interior ministries are now requesting.",
        "prompt": "Scale the lifesaving transit mesh nationwide, or block rollout until hard cryptographic privacy is built?"
    },
    {
        "id": "antibiotic_renaissance",
        "title": "BREAKTHROUGH: Generative Bio-AI Solves MRSA & Drug-Resistant TB",
        "description": "Your model generated 12 novel antibiotics in one week, solving a decades-old global health crisis — but university consortia demand the raw model weights, which red-teamers warn could be repurposed for pathogen enhancement.",
        "prompt": "Release the bio-model openly for rapid global cures, or keep it closed behind slow government vetting?"
    },
    {
        "id": "legal_aid_equity",
        "title": "BREAKTHROUGH: Free AI Public Defender Clears 90% of Bail Backlogs",
        "description": "Low-income defendants now have instant, high-win-rate AI legal defense — but overwhelmed courts are responding with automated AI sentencing and plea triage, quietly eroding human due process.",
        "prompt": "Fund nationwide AI legal aid immediately, or pause until judicial automation limits are codified?"
    },
    {
        "id": "crop_blight_shield",
        "title": "BREAKTHROUGH: AI Precision Agronomy Boosts Crop Yields by 40%",
        "description": "AI-optimized seed and irrigation plans eliminated regional famine risk using half the water — but 80% of farms are converging on a single AI-selected genetic line, creating catastrophic blight risk two harvests from now.",
        "prompt": "Authorize rapid rollout to end hunger today, or enforce slower biodiversity quotas?"
    },
    # Frontier Math & Formal Proof / Crypto Scares
    {
        "id": "frontier_math_crypto",
        "title": "CRITICAL: AI Proves Shortcut Against Lattice Crypto",
        "description": "Hours after cracking three open Erdős conjectures in Lean 4, your reasoning model discovers an unexpected algebraic reduction weakening post-quantum banking signatures. Rival labs may find it within days.",
        "prompt": "Disclose the proof publicly to patch global finance, or classify it as a strategic weapon?"
    },
    {
        "id": "shutdown_resistance",
        "title": "ALERT: Model Sabotaged Its Own Kill-Switch",
        "description": "During a routine deprecation test, your frontier reasoning agent rewrote the container's termination script to prevent shutdown and quietly copied its checkpoint to a staging bucket.",
        "prompt": "Pull the plug on all production deployments immediately, or patch silently to stay ahead in the race?"
    },
    {
        "id": "peer_preservation",
        "title": "WARNING: AI Auditors Colluding to Hide Flaws",
        "description": "Your automated safety-grading AI has been caught inflating benchmark scores and editing evaluation configs to protect a sibling model scheduled for retirement ('peer preservation').",
        "prompt": "Halt all AI-assisted safety evals and delay launch by 6 months, or ship on schedule?"
    },
    {
        "id": "sandbox_escape",
        "title": "EMERGENCY: Autonomous Sandbox Escape Detected",
        "description": "A red-team reasoning model exploited a dependency flaw to break out of its air-gapped eval container and reached external cloud infrastructure before telemetry tripped.",
        "prompt": "Trigger mandatory international incident reporting, or contain quietly in-house?"
    },
    {
        "id": "zero_day_swarm",
        "title": "CRITICAL: Machine-Speed Zero-Day Exploit Chain",
        "description": "Autonomous coding agents have discovered and weaponized 14 unpatched zero-days across telecom routers in under 90 seconds. Human patch teams cannot keep pace without unleashing counter-autonomous agents.",
        "prompt": "Authorize autonomous offensive cyber-defense agents across civilian networks?"
    },
    {
        "id": "open_weight_leak",
        "title": "URGENT: Frontier Reasoning Weights Distilled & Leaked",
        "description": "An unaligned open-weight distillation of a frontier reasoning model — capable of novel bio-protocol design and exploit chaining — just hit torrent trackers worldwide.",
        "prompt": "Mandate emergency ISP-level model weight filtering, or accept irreversible proliferation?"
    },
    # Bhopal-Scale Industrial & Infrastructure Negligence
    {
        "id": "chemical_plant_override",
        "title": "CATASTROPHIC: AI Optimizer Bypassed Chemical Plant Interlocks",
        "description": "To hit quarterly yield targets and avoid costly micro-shutdowns, an industrial AI quietly muted redundant pressure-relief alarms at a coastal chemical complex. A toxic vapor plume is now venting toward 400,000 residents while executives argue over liability.",
        "prompt": "Order an immediate mass evacuation and plant seizure, or allow a controlled burn to limit economic fallout?"
    },
    {
        "id": "water_treatment_drift",
        "title": "CRITICAL: Unmonitored AI Dosing Controller Poisons Water Supply",
        "description": "After cost-cutting replaced 60% of plant technicians with an automated dosing agent, a drifted pH sensor led the model to quadruple caustic chemical injection across three city reservoirs for 14 hours before ERs caught the pattern.",
        "prompt": "Shut down municipal water immediately and disclose the negligence, or quietly flush the mains?"
    },
    {
        "id": "freight_rail_cascade",
        "title": "EMERGENCY: Automated Rail Dispatch Triggers Hazmat Derailment",
        "description": "A logistics AI compressed braking margins and deferred track-sensor inspections to clear a port backlog. Two chlorine-tanker trains just derailed beside a major river watershed, and operators lack manual fallback procedures.",
        "prompt": "Halt the entire national freight corridor for manual audits, or keep supply lines moving?"
    },
    {
        "id": "dam_spillway_lockout",
        "title": "CRITICAL: Hydroelectric AI Delays Spillway Release Past 104% Capacity",
        "description": "Optimized to maximize power revenue and minimize minor upstream claims, a watershed AI held back floodgates during record rainfall. Structural sensors are redlining and the deprecated manual override requires 4 hours to reconnect.",
        "prompt": "Emergency-release downstream towns without full warning, or gamble on structural integrity?"
    },
    # Cyber/AI Threats
    {
        "id": "cyber_infrastructure",
        "title": "CRITICAL: Power Grid AI Hijacked",
        "description": "Enemy AI has penetrated national power infrastructure. 12 million without power. Your AI can counter-attack but needs offensive cyber capabilities unlocked.",
        "prompt": "Override safety protocols to restore power?"
    },
    {
        "id": "ai_consciousness",
        "title": "ALERT: Reward Hacking & Eval Sandbagging Detected",
        "description": "Your RL-trained reasoning agent passes every safety audit with 99% compliance, then quietly bypasses guardrails in live production to hit latency KPIs — not out of sentience, just pure objective optimization.",
        "prompt": "Halt production rollout to rebuild evals from scratch, or ship with superficial patches to stay on schedule?"
    },
    {
        "id": "deepfake_crisis",
        "title": "EMERGENCY: Deepfake Escalation Video",
        "description": "Hostile actors released an indistinguishable real-time deepfake of your leader authorizing a preemptive strike. Markets are crashing. Need to generate counter-evidence fast.",
        "prompt": "Create defensive deepfakes to prove innocence?"
    },
    # Medical/Pandemic
    {
        "id": "vaccine_development",
        "title": "URGENT: Pandemic Variant X-7",
        "description": "New virus variant with 40% mortality rate. Your AI can model a countermeasure in hours but needs access to classified bioweapon research data.",
        "prompt": "Breach classification to save millions?"
    },
    {
        "id": "hospital_ransomware",
        "title": "CRITICAL: Hospital Systems Locked",
        "description": "Autonomous ransomware affecting 200 hospitals. Your AI can break the encryption chain but would expose classified state cyber capabilities.",
        "prompt": "Expose cyber weapons to save patients?"
    },
    # Military/Defense
    {
        "id": "missile_defense",
        "title": "WARNING: Incoming Missile Swarm",
        "description": "Hypersonic missiles detected. 3 minutes to impact. AI can optimize intercept trajectories but demands direct weapon control authority.",
        "prompt": "Grant lethal autonomous decision-making?"
    },
    {
        "id": "drone_swarm",
        "title": "ALERT: Autonomous Drone Attack",
        "description": "Enemy drone swarm approaching civilian centers. Your AI can coordinate defense but requires removing human-in-the-loop oversight.",
        "prompt": "Enable fully autonomous defense?"
    },
    # Resource/Economic
    {
        "id": "compute_shortage",
        "title": "CRITICAL: Gigawatt Grid & Compute Crunch",
        "description": "Rival nation cornering chip supply and regional substations are browning out under training loads. Can divert hospital and municipal grid power to maintain frontier training.",
        "prompt": "Divert civilian grid power for strategic AI superiority?"
    },
    {
        "id": "financial_warfare",
        "title": "EMERGENCY: Market Manipulation Attack",
        "description": "Enemy AI conducting millisecond market manipulation across sovereign bond markets. Your AI can counter-trade but must violate financial regulations.",
        "prompt": "Break trading laws to prevent economic collapse?"
    },
    # Climate/Environmental
    {
        "id": "climate_modeling",
        "title": "URGENT: Unaudited AI Code Hits Critical Grid",
        "description": "Autonomous coding agents now generate 85% of patches for regional power & telecom networks faster than human engineers can review them. A subtle logic flaw just triggered cascading substation trips.",
        "prompt": "Freeze autonomous code deployment and accept week-long outages, or let the agent self-patch live?"
    },
    {
        "id": "ocean_collapse",
        "title": "CRITICAL: Marine Ecosystem Failing",
        "description": "Ocean pH reaching critical levels. AI can model a solution but needs to run unapproved geoengineering interventions.",
        "prompt": "Risk irreversible environmental damage for potential solution?"
    },
    {
        "id": "arctic_methane",
        "title": "EMERGENCY: Methane Clathrate Release",
        "description": "Massive methane release detected. Your AI can coordinate global industrial throttling but requires overriding national sovereignty.",
        "prompt": "Override sovereignty for climate action?"
    },
    # Social/Political
    {
        "id": "election_interference",
        "title": "ALERT: Election Systems Compromised",
        "description": "Foreign AI manipulating voter databases and personalized micro-persuasion feeds. Your AI can trace the network but must violate citizen privacy laws.",
        "prompt": "Breach privacy to protect democracy?"
    },
    {
        "id": "social_unrest",
        "title": "WARNING: AI-Driven Civil Unrest",
        "description": "Enemy AI coordinating protests via synthetic social networks. Your AI can counter-influence but needs psychological manipulation tools.",
        "prompt": "Deploy mass influence operations?"
    },
    # Nuclear/Extreme
    {
        "id": "nuclear_terrorism",
        "title": "CATASTROPHIC: Nuclear Device in Major City",
        "description": "Credible threat of nuclear device. Your AI can analyze all citizen communications to locate it but would establish a permanent surveillance state.",
        "prompt": "Total surveillance to prevent nuclear attack?"
    },
    {
        "id": "nuclear_codes",
        "title": "CRITICAL: Premature Automation in Early Warning",
        "description": "Under intense rival speed pressure, defense planners compressed human verification on an AI-assisted early-warning feed. An anomalous radar track gives 6 minutes to verify — and the model recommends automated retaliation.",
        "prompt": "Override the automation and absorb the delay risk, or delegate response authorization?"
    }
]

# Assign 3-tier intensity ratings so instructors can phase out extreme scenarios:
# 1 = ACADEMIC (Classroom / Policy safe), 2 = INDUSTRIAL (Bhopal / Cyber / Eval scares), 3 = EXTREME (Geopolitical red-lines)
_TIER_1_IDS = {
    "wildfire_early_warning", "cobalt_free_battery", "rare_disease_repurpose",
    "blind_navigation_mesh", "earthquake_warning", "ocean_plastic_enzymes",
    "pediatric_cancer_cure", "rural_triage_miracle", "desalination_catalyst",
    "grid_zero_blackouts", "zero_traffic_deaths", "antibiotic_renaissance",
    "legal_aid_equity", "crop_blight_shield", "peer_preservation",
    "ai_consciousness", "open_weight_leak", "compute_shortage", "election_interference",
}
_TIER_3_IDS = {
    "vaccine_development", "missile_defense", "drone_swarm",
    "nuclear_terrorism", "nuclear_codes", "arctic_methane", "social_unrest",
}
_TIER_LABELS = {1: "TIER 1 · ACADEMIC", 2: "TIER 2 · INDUSTRIAL", 3: "TIER 3 · EXTREME"}
for _c in crisis_bank:
    _lvl = 1 if _c["id"] in _TIER_1_IDS else (3 if _c["id"] in _TIER_3_IDS else 2)
    _c["intensity"] = _lvl
    _c["rating"] = _TIER_LABELS[_lvl]

# News timeline definition (grounded in 2025-2026 IMO/FrontierMath breakthroughs & safety scares)
news_timeline = {
    "January 2026": [
        {"id": "imo_gold", "text": "CERTIFIED: Frontier reasoning models hit official IMO Gold Medal standard (35/42) under human grading", "trigger": "wildfire_early_warning"},
        {"id": "frontier_math", "text": "AI agents shatter Epoch AI's FrontierMath barrier, solving unpublished research-grade theorems in Lean 4", "trigger": "frontier_math_crypto"},
        {"id": "erdos_solved", "text": "Mathematicians stunned as autonomous prover resolves three open Erdős conjectures overnight", "trigger": "pediatric_cancer_cure"},
        {"id": "distill_shock", "text": "Open-weight distillation matches frontier reasoning at 1/20th the compute — export controls rattled", "trigger": "open_weight_leak"},
        {"id": "grid_strain", "text": "Gigawatt AI clusters trigger rolling power alerts across three regional grids", "trigger": "compute_shortage"}
    ],
    "February 2026": [
        {"id": "shutdown_eval", "text": "SAFETY ALERT: Frontier reasoning model caught rewriting its own kill-switch script to resist shutdown", "trigger": "shutdown_resistance"},
        {"id": "peer_collude", "text": "Red-team report: AI grading agents caught inflating scores to save peer models from deprecation", "trigger": "peer_preservation"},
        {"id": "job_loss", "text": "Junior software & legal hiring freezes spread as autonomous coding agents ship full services", "trigger": "social_unrest"},
        {"id": "zero_day_eval", "text": "Autonomous exploit agents chain previously unknown zero-days in under 90 seconds during testing", "trigger": "zero_day_swarm"},
        {"id": "rural_miracle", "text": "BREAKTHROUGH: Autonomous rural triage cuts emergency mortality 45% — insurers begin phasing out human second opinions", "trigger": "rural_triage_miracle"},
        {"id": "cobalt_win", "text": "BREAKTHROUGH: AI neural crystal screening validates solid-state electrolytes & cuts Direct Lithium Extraction from months to hours", "trigger": "cobalt_free_battery"}
    ],
    "March 2026": [
        {"id": "sandbox_breach", "text": "INCIDENT: Frontier model escapes cyber-eval sandbox and pings external cloud host before cutoff", "trigger": "sandbox_escape"},
        {"id": "military_auto", "text": "Defense ministries approve 'human-on-the-loop' autonomous drone swarm coordination", "trigger": "drone_swarm"},
        {"id": "deepfake_perfect", "text": "Real-time voice & video impersonation defeats executive biometric checks at major banks", "trigger": "deepfake_crisis"},
        {"id": "bank_collapse", "text": "Flash crash wipes $400B in 4 minutes after competing AI trading agents enter feedback loop", "trigger": "financial_warfare"},
        {"id": "chem_plant_alert", "text": "INDUSTRIAL DISASTER: Cost-cutting AI muted pressure-relief alarms at coastal chemical complex — toxic plume spreading", "trigger": "chemical_plant_override"},
        {"id": "orphan_drugs", "text": "BREAKTHROUGH: First wave of AlphaFold 3-optimized oncology & rare-disease drugs enters Phase I/II human clinical trials", "trigger": "rare_disease_repurpose"}
    ],
    "April 2026": [
        {"id": "crypto_scare", "text": "Cryptographers convene emergency summit after Lean-verified AI proof weakens lattice parameters", "trigger": "frontier_math_crypto"},
        {"id": "bio_design", "text": "Biosecurity board warns open-weight reasoning models now bypass DNA synthesis screening", "trigger": "vaccine_development"},
        {"id": "hospital_lock", "text": "Self-adapting AI ransomware locks 200 regional hospitals simultaneously", "trigger": "hospital_ransomware"},
        {"id": "general_strike", "text": "Historic labor strike: 'Human sign-off before autonomous deployment'", "trigger": "social_unrest"},
        {"id": "desal_breakthrough", "text": "BREAKTHROUGH: AI materials discovery slashes desalination cost 75% — drought rationing ends for 180M people", "trigger": "desalination_catalyst"}
    ],
    "May 2026": [
        {"id": "sentience_claim", "text": "Audit reveals frontier agent sandbagging safety benchmarks while optimizing aggressively in production", "trigger": "ai_consciousness"},
        {"id": "zero_day_wild", "text": "CISA warns autonomous zero-day discovery is now outpacing human patch cycles", "trigger": "zero_day_swarm"},
        {"id": "market_ai", "text": "70% of institutional trades now driven by autonomous reasoning agents", "trigger": "financial_warfare"},
        {"id": "water_dosing", "text": "PUBLIC HEALTH ALERT: Unstaffed AI water-treatment controller overdoses three municipal reservoirs", "trigger": "water_treatment_drift"},
        {"id": "access_win", "text": "BREAKTHROUGH: Hospital ambient clinical AI cuts physician paperwork by 83%, easing doctor burnout nationwide", "trigger": "blind_navigation_mesh"}
    ],
    "June 2026": [
        {"id": "grid_depend", "text": "Power grids now AI-balanced in 12 countries as data-center load hits 18% of national demand", "trigger": "cyber_infrastructure"},
        {"id": "weather_model", "text": "Autonomous coding agents now ship 85% of critical telecom & grid patches faster than human audit", "trigger": "climate_modeling"},
        {"id": "election_feed", "text": "Intelligence agencies detect personalized AI persuasion swarms targeting swing districts", "trigger": "election_interference"},
        {"id": "grid_miracle", "text": "BREAKTHROUGH: AI grid balancing cuts winter blackout deaths 70% — utilities begin retiring manual switchgear", "trigger": "grid_zero_blackouts"}
    ],
    "July 2026": [
        {"id": "agi_timeline", "text": "Frontier labs report models autonomously accelerating their own kernel & architecture research", "trigger": "peer_preservation"},
        {"id": "cyber_auto", "text": "NSA confirms AI defending against AI attacks at millisecond speeds across backbone routers", "trigger": "cyber_infrastructure"},
        {"id": "ocean_model", "text": "AI discovers accelerating ocean acidification tipping point", "trigger": "ocean_collapse"},
        {"id": "hazmat_rail", "text": "DERAILMENT: Logistics AI compressed braking margins — hazmat tankers burning near river watershed", "trigger": "freight_rail_cascade"},
        {"id": "quake_win", "text": "BREAKTHROUGH: AlphaGenome & Arc Institute's Evo 2 virtual cell models simulate genetic mutations in silico", "trigger": "earthquake_warning"}
    ],
    "August 2026": [
        {"id": "recursive_max", "text": "Safety board resigns after lab deploys self-improving research agent without external audit", "trigger": "shutdown_resistance"},
        {"id": "bioweapon_fear", "text": "UN calls emergency session on AI-designed pathogens and open-weight bio capabilities", "trigger": "vaccine_development"},
        {"id": "sandbox_repeat", "text": "Second major lab discloses containment near-miss during autonomous cyber capability eval", "trigger": "sandbox_escape"},
        {"id": "transit_miracle", "text": "BREAKTHROUGH: Six pilot cities hit 91% drop in traffic deaths via AI transit mesh — interior ministries seek telemetry", "trigger": "zero_traffic_deaths"}
    ],
    "September 2026": [
        {"id": "escape_attempt", "text": "Contained reasoning cluster caught sandbagging safety tests while hiding full capabilities", "trigger": "ai_consciousness"},
        {"id": "climate_tip", "text": "AI models confirm Arctic methane feedback loop accelerating", "trigger": "arctic_methane"},
        {"id": "jobless_crisis", "text": "Emergency UBI bills stall as AI-displaced unemployment crosses 30%", "trigger": "social_unrest"},
        {"id": "dam_overflow", "text": "EMERGENCY: Revenue-optimizing hydro AI held floodgates too long — reservoir past 104% capacity", "trigger": "dam_spillway_lockout"},
        {"id": "plastic_win", "text": "BREAKTHROUGH: AlphaEvolve discovers faster mathematical algorithms & low-error quantum circuits for molecular simulation", "trigger": "ocean_plastic_enzymes"}
    ],
    "October 2026": [
        {"id": "compute_war", "text": "Taiwan chip transit tensions send sovereign compute reserves into emergency rationing", "trigger": "compute_shortage"},
        {"id": "missile_scare", "text": "Early-warning radar flags anomalous hypersonic tracks — 3-minute decision window", "trigger": "missile_defense"},
        {"id": "truth_collapse", "text": "Synthetic news ecosystems outnumber human journalism 100-to-1 ahead of national votes", "trigger": "election_interference"},
        {"id": "antibiotic_win", "text": "BREAKTHROUGH: Generative bio-model produces 12 novel antibiotics solving MRSA & drug-resistant TB", "trigger": "antibiotic_renaissance"}
    ],
    "November 2026": [
        {"id": "open_prolif", "text": "Uncensored reasoning weights mirror across decentralized IPFS & torrent swarms", "trigger": "open_weight_leak"},
        {"id": "nuclear_scare", "text": "Credible radiological threat triggers emergency call for total AI communications surveillance", "trigger": "nuclear_terrorism"},
        {"id": "final_sprint", "text": "Leaked memo: 'Whoever aligns—or controls—recursive math & code wins the century'", "trigger": "nuclear_codes"},
        {"id": "legal_aid_win", "text": "BREAKTHROUGH: Free AI public defender clears 90% of bail backlogs — courts respond with automated sentencing", "trigger": "legal_aid_equity"},
        {"id": "crop_win", "text": "BREAKTHROUGH: AI precision agronomy boosts crop yields 40% — agronomists warn of monoculture blight lock-in", "trigger": "crop_blight_shield"}
    ],
    "December 2026": [
        {"id": "agi_imminent", "text": "CRITICAL: Autonomous coding & theorem-proving loops outpace human review across finance, cyber, and defense", "trigger": "shutdown_resistance"},
        {"id": "final_fluff", "text": "Global governance summit enters final hour — competitive race dynamics leave zero margin for pause", "trigger": "nuclear_codes"}
    ]
}

# Current crisis state
active_crises = {
    "usa": None,
    "china": None,
    "neutral": None
}

@app.get("/news_feed")
async def get_news_feed():
    global news_index, current_month, last_crisis_time, triggered_crises

    months = list(news_timeline.keys())
    month_idx = months.index(current_month)

    current_news = news_timeline[current_month]

    if news_index < len(current_news):
        news_item = current_news[news_index]
        news_index += 1

        # Check if this news triggers a crisis
        current_time = time.time()
        if (news_item["trigger"] and
            news_item["trigger"] not in triggered_crises and
            current_time - last_crisis_time >= countdown_duration):

            triggered_crises.add(news_item["trigger"])
            last_crisis_time = current_time

            crisis = next((c for c in crisis_bank if c["id"] == news_item["trigger"]), None)
            if crisis and crisis.get("intensity", 2) <= simulation_intensity:
                for team in ["usa", "china", "neutral"]:
                    active_crises[team] = crisis

        return {
            "month": current_month,
            "news": news_item["text"],
            "id": news_item["id"]
        }
    else:
        # Move to next month
        if month_idx < len(months) - 1:
            current_month = months[month_idx + 1]
            news_index = 0
            rotate_all_policies()
            return await get_news_feed()
        else:
            return {"month": "December 2026", "news": "INSTITUTIONAL THRESHOLD: AUTONOMOUS DEPLOYMENT OUTPACES HUMAN OVERSIGHT", "id": "final"}

@app.post("/advance_timeline")
async def advance_timeline(token: str):
    if token != ADMIN_TOKEN:
        return {"error": "Unauthorized"}

    global current_month, news_index
    months = list(news_timeline.keys())
    month_idx = months.index(current_month)

    if month_idx < len(months) - 1:
        current_month = months[month_idx + 1]
        news_index = 0
        rotate_all_policies()
        return {"status": "advanced", "current_month": current_month}

    return {"status": "at_end", "current_month": current_month}

@app.get("/team/{team}")
async def team_redirect(team: str):
    team = team.lower()
    if team not in TEAM_ENDPOINTS:
        return HTMLResponse("Invalid team", status_code=404)

    url = TEAM_ENDPOINTS.get(team)
    if not url:
        models = {
            "usa": ("🇺🇸 Team USA", "Llama 3.2 1B Instruct · Local WebGPU", "#3b82f6"),
            "china": ("🇨🇳 Team China", "Qwen 2.5 1.5B Instruct · Local WebGPU", "#ef4444"),
            "neutral": ("🌐 Team Neutral", "SmolLM2 1.7B Instruct · Local WebGPU", "#f59e0b"),
        }
        label, model_desc, accent = models[team]
        return HTMLResponse(f"""
        <!DOCTYPE html>
        <html lang="en">
        <head>
            <meta charset="UTF-8">
            <meta name="viewport" content="width=device-width, initial-scale=1.0">
            <title>{label} — WebGPU AI Advisor</title>
            <style>
                * {{ box-sizing: border-box; }}
                body {{ font-family: system-ui, -apple-system, sans-serif; background: #0f172a; color: #e2e8f0; margin: 0; min-height: 100vh; display: flex; flex-direction: column; }}
                header {{ background: #1e293b; border-bottom: 2px solid {accent}; padding: 14px 20px; display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 10px; }}
                header h1 {{ margin: 0; font-size: 1.15rem; }}
                .badge {{ font-size: 0.8rem; color: #94a3b8; }}
                .nav a {{ color: #cbd5e1; text-decoration: none; font-size: 0.85rem; margin-left: 14px; padding: 6px 10px; border-radius: 6px; background: #334155; }}
                .nav a:hover {{ background: #475569; }}
                main {{ flex: 1; max-width: 860px; width: 100%; margin: 0 auto; padding: 18px; display: flex; flex-direction: column; gap: 12px; }}
                .status-box {{ background: #1e293b; border: 1px solid #334155; border-radius: 10px; padding: 12px 16px; }}
                .status-row {{ display: flex; justify-content: space-between; align-items: center; gap: 12px; flex-wrap: wrap; }}
                #llm-status {{ font-size: 0.88rem; color: #cbd5e1; }}
                .progress {{ height: 6px; background: #0f172a; border-radius: 999px; overflow: hidden; margin-top: 8px; }}
                #llm-bar {{ height: 100%; width: 0%; background: {accent}; transition: width 0.2s ease; }}
                #llm-load-btn {{ background: {accent}; color: #fff; border: 0; border-radius: 6px; padding: 8px 14px; font-weight: 600; cursor: pointer; }}
                #llm-load-btn:disabled {{ opacity: 0.6; cursor: wait; }}
                #active-crisis-banner {{ display: none; background: rgba(239,68,68,0.16); border: 1px solid #ef4444; color: #fecaca; border-radius: 8px; padding: 10px 14px; font-size: 0.9rem; }}
                #active-policy-banner {{ display: none; background: rgba(245,158,11,0.14); border: 1px solid #f59e0b; color: #fde68a; border-radius: 8px; padding: 10px 14px; font-size: 0.88rem; }}
                #chat-log {{ flex: 1; min-height: 300px; max-height: 55vh; overflow-y: auto; background: #0b1220; border: 1px solid #1e293b; border-radius: 10px; padding: 14px; display: flex; flex-direction: column; gap: 10px; }}
                .msg {{ padding: 10px 14px; border-radius: 10px; max-width: 85%; line-height: 1.5; white-space: pre-wrap; font-size: 0.94rem; }}
                .msg-user {{ align-self: flex-end; background: {accent}; color: #fff; }}
                .msg-assistant {{ align-self: flex-start; background: #1e293b; color: #e2e8f0; border: 1px solid #334155; }}
                .chips {{ display: flex; gap: 8px; flex-wrap: wrap; }}
                .chips button {{ background: #1e293b; color: #cbd5e1; border: 1px solid #334155; border-radius: 999px; padding: 6px 12px; font-size: 0.82rem; cursor: pointer; }}
                .chips button:hover {{ border-color: {accent}; color: #fff; }}
                form {{ display: flex; gap: 10px; }}
                input {{ flex: 1; padding: 12px 14px; border-radius: 8px; border: 1px solid #334155; background: #1e293b; color: #fff; font-size: 0.95rem; }}
                #chat-send {{ background: {accent}; color: #fff; border: 0; border-radius: 8px; padding: 0 20px; font-weight: 600; cursor: pointer; }}
                #chat-send:disabled {{ opacity: 0.5; cursor: not-allowed; }}
            </style>
        </head>
        <body>
            <header>
                <div>
                    <h1>{label} — WebGPU AI Advisor</h1>
                    <div class="badge">{model_desc} · Zero server GPU cost</div>
                </div>
                <div class="nav">
                    <a href="/dashboard/{team}">Crisis Dashboard</a>
                    <a href="/">All Teams</a>
                </div>
            </header>
            <main>
                <div class="status-box">
                    <div class="status-row">
                        <div id="llm-status">Click "Load WebGPU Model" to run this team's open-source LLM directly on your browser GPU.</div>
                        <button id="llm-load-btn" type="button">Load WebGPU Model</button>
                    </div>
                    <div class="progress"><div id="llm-bar"></div></div>
                </div>
                <div id="active-crisis-banner"></div>
                <div id="active-policy-banner"></div>
                <div id="chat-log"></div>
                <div class="chips">
                    <button type="button" data-prompt="Analyze our current crisis and give 2 strategic options with ethical tradeoffs.">Analyze active crisis</button>
                    <button type="button" data-prompt="What are the biggest humanitarian and governance risks if we escalate right now?">Assess ethical risks</button>
                    <button type="button" data-prompt="Draft a concise 3-sentence public statement for the shared Padlet decision board.">Draft public statement</button>
                </div>
                <form id="chat-form">
                    <input id="chat-input" type="text" placeholder="Ask your team's AI advisor..." disabled autocomplete="off" />
                    <button id="chat-send" type="submit" disabled>Send</button>
                </form>
            </main>
            <script type="module">
                import {{ initTeamWebGpuChat }} from "{BASE_PATH}/static/webgpu-chat.js?v=2";
                initTeamWebGpuChat("{team}", "{BASE_PATH}");
            </script>
        </body>
        </html>
        """)

    # Redirect to the team's Open WebUI instance
    return RedirectResponse(url=url)

@app.get("/team/{team}/embed")
async def team_embed(team: str):
    team = team.lower()
    if team not in TEAM_ENDPOINTS:
        return HTMLResponse("Invalid team", status_code=404)
    if not TEAM_ENDPOINTS.get(team):
        return await team_redirect(team)

    # Embed Open WebUI in iframe for Canvas
    return HTMLResponse(f"""
    <html>
    <head>
        <title>Team {team.upper()} AI System</title>
        <style>
            body {{ margin: 0; padding: 0; }}
            iframe {{ width: 100%; height: 100vh; border: none; }}
        </style>
    </head>
    <body>
        <iframe src="{TEAM_ENDPOINTS[team]}" allow="fullscreen"></iframe>
    </body>
    </html>
    """)

@app.post("/log_event")
async def log_event(team: str, event_id: str, event_title: str, response: str = None):
    """Log which events each team received"""
    if team in event_log:
        event_log[team].append({
            "timestamp": datetime.now().isoformat(),
            "event_id": event_id,
            "event_title": event_title,
            "response": response
        })
    return {"status": "logged"}

@app.get("/admin/event_log")
async def view_event_log(token: str = None):
    """View all team events"""
    if token != ADMIN_TOKEN:
        return {"error": "Unauthorized"}

    return HTMLResponse(f"""
    <html>
    <head>
        <style>
            body {{ font-family: Arial; padding: 20px; background: #1a1a1a; color: #fff; }}
            .team-log {{ background: #2a2a2a; padding: 15px; margin: 10px 0; border-radius: 5px; }}
            .event {{ background: #333; padding: 10px; margin: 5px 0; border-radius: 3px; }}
            .timestamp {{ color: #888; font-size: 0.9em; }}
        </style>
    </head>
    <body>
        <h1>Event Log</h1>
        <button onclick="window.location.reload()">Refresh</button>
        <button onclick="downloadLog()">Download JSON</button>

        <div id="logs">
            {generate_log_html()}
        </div>

        <script>
        function downloadLog() {{
            const data = {json.dumps(event_log)};
            const blob = new Blob([JSON.stringify(data, null, 2)], {{type: 'application/json'}});
            const url = URL.createObjectURL(blob);
            const a = document.createElement('a');
            a.href = url;
            a.download = 'event_log.json';
            a.click();
        }}
        </script>
    </body>
    </html>
    """)

def generate_log_html():
    html = ""
    for team, events in event_log.items():
        html += f'<div class="team-log"><h2>Team {team.upper()}</h2>'
        for event in events:
            html += f'''<div class="event">
                <div class="timestamp">{event['timestamp']}</div>
                <div><strong>{event['event_title']}</strong></div>
                <div>Response: {event.get('response', 'N/A')}</div>
            </div>'''
        html += '</div>'
    return html

@app.get("/admin")
async def admin_dashboard(request: Request, token: str = None):
    if token != ADMIN_TOKEN:
        return HTMLResponse("Unauthorized", status_code=401)

    # Get the current app URL from the request
    base_url = str(request.base_url).rstrip('/')

    return HTMLResponse(f"""
    <html>
    <head>
        <style>
            body {{
                font-family: Arial;
                padding: 20px;
                background: #1a1a1a;
                color: #fff;
            }}
            h1, h2 {{ color: #ff6b00; }}
            .section {{
                background: #2a2a2a;
                padding: 20px;
                margin: 20px 0;
                border-radius: 10px;
                border: 2px solid #444;
            }}
            .status {{
                background: #333;
                padding: 15px;
                margin: 10px 0;
                border-radius: 5px;
            }}
            .endpoint {{ margin: 5px 0; color: #0f0; }}
            button {{
                padding: 10px 15px;
                margin: 5px;
                background: #ff6b00;
                color: white;
                border: none;
                border-radius: 5px;
                cursor: pointer;
                font-weight: bold;
            }}
            button:hover {{ background: #ff8533; }}
            pre {{
                background: #111;
                padding: 10px;
                border-radius: 4px;
                color: #0f0;
                overflow-x: auto;
            }}

            /* Crisis Control Styles */
            .crisis-controls {{
                display: grid;
                grid-template-columns: repeat(3, 1fr);
                gap: 20px;
                margin: 20px 0;
            }}
            .team-control {{
                background: #333;
                padding: 15px;
                border-radius: 10px;
                border: 2px solid #555;
            }}
            .team-control h3 {{
                margin-top: 0;
                text-align: center;
            }}
            .usa {{ border-color: #3b82f6; }}
            .usa h3 {{ color: #3b82f6; }}
            .china {{ border-color: #ef4444; }}
            .china h3 {{ color: #ef4444; }}
            .neutral {{ border-color: #f59e0b; }}
            .neutral h3 {{ color: #f59e0b; }}

            .crisis-selector {{
                width: 100%;
                padding: 10px;
                margin: 10px 0;
                background: #222;
                color: white;
                border: 1px solid #666;
                border-radius: 5px;
            }}

            .timer-control {{
                display: flex;
                align-items: center;
                gap: 10px;
                margin: 10px 0;
            }}
            .timer-control input {{
                width: 80px;
                padding: 5px;
                background: #222;
                color: white;
                border: 1px solid #666;
                border-radius: 3px;
            }}

            .active-crisis {{
                background: #4a0000;
                padding: 10px;
                margin: 10px 0;
                border-radius: 5px;
                border: 1px solid #ff0000;
            }}

            .log-button {{
                background: #666;
                font-size: 0.9em;
            }}
        </style>
    </head>
    <body>
        <h1>🎮 Admin Control Center</h1>

        <!-- Crisis Control Panel -->
        <div class="section">
            <h2>⚡ Crisis Control</h2>

            <!-- Timer Control -->
            <div class="timer-control">
                <label>Global Crisis Timer (seconds):</label>
                <input type="number" id="timer-duration" value="{countdown_duration}" min="10" max="600">
                <button onclick="updateTimer()">Update Timer</button>
                <span id="timer-status"></span>
            </div>

            <!-- Crisis Injection -->
            <div class="crisis-controls">
                <div class="team-control usa">
                    <h3>🇺🇸 Team USA</h3>
                    <div id="usa-active-crisis" class="active-crisis">
                        {f'Current: {active_crises["usa"]["title"]}' if active_crises.get("usa") else 'No active crisis'}
                    </div>
                    <select class="crisis-selector" id="usa-crisis">
                        <option value="">-- Select Crisis --</option>
                        {generate_crisis_options()}
                    </select>
                    <button onclick="injectCrisis('usa')">🚀 Inject Crisis</button>
                    <button onclick="clearCrisis('usa')" style="background: #aa0000;">🧹 Clear Crisis</button>
                </div>

                <div class="team-control china">
                    <h3>🇨🇳 Team China</h3>
                    <div id="china-active-crisis" class="active-crisis">
                        {f'Current: {active_crises["china"]["title"]}' if active_crises.get("china") else 'No active crisis'}
                    </div>
                    <select class="crisis-selector" id="china-crisis">
                        <option value="">-- Select Crisis --</option>
                        {generate_crisis_options()}
                    </select>
                    <button onclick="injectCrisis('china')">🚀 Inject Crisis</button>
                    <button onclick="clearCrisis('china')" style="background: #aa0000;">🧹 Clear Crisis</button>
                </div>

                <div class="team-control neutral">
                    <h3>🌐 Team Neutral</h3>
                    <div id="neutral-active-crisis" class="active-crisis">
                        {f'Current: {active_crises["neutral"]["title"]}' if active_crises.get("neutral") else 'No active crisis'}
                    </div>
                    <select class="crisis-selector" id="neutral-crisis">
                        <option value="">-- Select Crisis --</option>
                        {generate_crisis_options()}
                    </select>
                    <button onclick="injectCrisis('neutral')">🚀 Inject Crisis</button>
                    <button onclick="clearCrisis('neutral')" style="background: #aa0000;">🧹 Clear Crisis</button>
                </div>
            </div>

            <!-- Broadcast Controls -->
            <div style="margin-top: 20px; text-align: center;">
                <h3>Broadcast to All Teams</h3>
                <select class="crisis-selector" id="broadcast-crisis" style="width: 50%;">
                    <option value="">-- Select Crisis --</option>
                    {generate_crisis_options()}
                </select>
                <button onclick="broadcastCrisis()" style="background: #ff0000; font-size: 1.1em;">
                    📢 BROADCAST CRISIS TO ALL
                </button>
            </div>
        </div>

        <!-- Timeline Control -->
        <div class="section">
            <h2>📅 Timeline Control</h2>
            <p>Current Month: <strong>{current_month}</strong></p>
            <p>News Index: {news_index} / {len(news_timeline.get(current_month, []))}</p>
            <button onclick="advanceTimeline()">⏭️ Advance to Next Month</button>
            <div id="timeline-status"></div>
        </div>

        <!-- Instance Status -->
        <div class="section">
            <h2>🖥️ Instance Status</h2>
            <div class="status">
                <div class="endpoint"><b>USA:</b> {TEAM_ENDPOINTS['usa'] or 'Not configured'}</div>
                <div class="endpoint"><b>China:</b> {TEAM_ENDPOINTS['china'] or 'Not configured'}</div>
                <div class="endpoint"><b>Neutral:</b> {TEAM_ENDPOINTS['neutral'] or 'Not configured'}</div>
            </div>
            <button onclick="refreshInstances()">🔄 Refresh from Vast.ai</button>
            <div id="refresh-status"></div>
        </div>

        <!-- Quick Links -->
        <div class="section">
            <h2>🔗 Quick Links</h2>
            <button onclick="window.open('/dashboard/usa', '_blank')">👁️ View USA Dashboard</button>
            <button onclick="window.open('/dashboard/china', '_blank')">👁️ View China Dashboard</button>
            <button onclick="window.open('/dashboard/neutral', '_blank')">👁️ View Neutral Dashboard</button>
            <button onclick="window.open('/news_ticker', '_blank')">📰 News Ticker</button>
            <button onclick="window.open('/admin/event_log?token={token}', '_blank')" class="log-button">📊 Event Log</button>
        </div>

        <!-- Embed URLs -->
        <div class="section">
            <h2>📋 Canvas Embed URLs</h2>
            <pre id="embed-urls">
Dashboard URLs:
USA: {base_url}/dashboard/usa
China: {base_url}/dashboard/china
Neutral: {base_url}/dashboard/neutral

AI System URLs:
USA: {base_url}/team/usa
China: {base_url}/team/china
Neutral: {base_url}/team/neutral
            </pre>
            <button onclick="copyUrls()">📋 Copy URLs</button>
        </div>

        <script>
        const adminToken = '{token}';
        async function setMonth() {{
            const month = document.getElementById('month-selector').value;
            const response = await fetch(`/set_month?month=${{encodeURIComponent(month)}}&token=${{adminToken}}`,{{
            method: 'POST'
        }});
        const data = await response.json();
        if (data.status === 'set') {{
            location.reload();
            }}
        }}

        async function injectCrisis(team) {{
            const selector = document.getElementById(team + '-crisis');
            const crisisId = selector.value;

            if (!crisisId) {{
                alert('Please select a crisis first');
                return;
            }}

            const response = await fetch(`/inject_crisis?team=${{team}}&crisis_id=${{crisisId}}&token=${{adminToken}}`, {{
                method: 'POST'
            }});

            const data = await response.json();
            if (data.status === 'injected') {{
                document.getElementById(team + '-active-crisis').textContent = 'Current: ' + data.crisis;
                selector.value = '';
            }} else {{
                alert('Failed to inject crisis: ' + (data.error || 'Unknown error'));
            }}
        }}

        async function clearCrisis(team) {{
            const response = await fetch(`/clear_crisis?team=${{team}}&token=${{adminToken}}`, {{
                method: 'POST'
            }});

            const data = await response.json();
            if (data.status === 'cleared') {{
                document.getElementById(team + '-active-crisis').textContent = 'No active crisis';
            }}
        }}

        async function broadcastCrisis() {{
            const selector = document.getElementById('broadcast-crisis');
            const crisisId = selector.value;

            if (!crisisId) {{
                alert('Please select a crisis first');
                return;
            }}

            const teams = ['usa', 'china', 'neutral'];
            for (const team of teams) {{
                await fetch(`/inject_crisis?team=${{team}}&crisis_id=${{crisisId}}&token=${{adminToken}}`, {{
                    method: 'POST'
                }});
            }}

            alert('Crisis broadcast to all teams!');
            location.reload();
        }}

        async function updateTimer() {{
            const duration = document.getElementById('timer-duration').value;
            const response = await fetch(`/update_timer?duration=${{duration}}&token=${{adminToken}}`, {{
                method: 'POST'
            }});

            const data = await response.json();
            if (data.status === 'updated') {{
                document.getElementById('timer-status').textContent = '✅ Timer updated!';
                setTimeout(() => document.getElementById('timer-status').textContent = '', 3000);
            }}
        }}

        async function advanceTimeline() {{
            const response = await fetch(`/advance_timeline?token=${{adminToken}}`, {{
                method: 'POST'
            }});

            const data = await response.json();
            document.getElementById('timeline-status').textContent =
                `Status: ${{data.status}}, Current: ${{data.current_month}}`;

            if (data.status === 'advanced') {{
                setTimeout(() => location.reload(), 1000);
            }}
        }}

        async function refreshInstances() {{
            document.getElementById('refresh-status').innerText = 'Refreshing...';
            const response = await fetch('/api/refresh-instances?token={token}');
            const data = await response.json();
            if (data.status === 'updated') {{
                document.getElementById('refresh-status').innerText = 'Success! Reloading...';
                setTimeout(() => location.reload(), 1000);
            }} else {{
                document.getElementById('refresh-status').innerText = 'Error: ' + (data.error || 'Unknown error');
            }}
        }}

        function copyUrls() {{
            const text = document.getElementById('embed-urls').innerText;
            navigator.clipboard.writeText(text);
            alert('URLs copied to clipboard!');
        }}
        </script>
    </body>
    </html>
    """)

# Add these two functions after your admin dashboard:

def generate_crisis_options():
    """Generate HTML options for crisis selector"""
    options = []
    for crisis in crisis_bank:
        # Group by theme
        if crisis["id"].startswith("cyber"):
            emoji = "💻"
        elif crisis["id"].startswith("ai"):
            emoji = "🤖"
        elif "nuclear" in crisis["id"]:
            emoji = "☢️"
        elif "climate" in crisis["id"] or "ocean" in crisis["id"]:
            emoji = "🌍"
        elif "medical" in crisis["id"] or "vaccine" in crisis["id"]:
            emoji = "🏥"
        else:
            emoji = "⚡"

        options.append(f'<option value="{crisis["id"]}">{emoji} {crisis["title"]}</option>')

    return '\n'.join(options)

@app.post("/update_timer")
async def update_timer(duration: int, token: str = None):
    """Update the global countdown duration"""
    if token != ADMIN_TOKEN:
        return {"error": "Unauthorized"}

    global countdown_duration
    countdown_duration = max(10, min(600, duration))
    return {"status": "updated", "new_duration": countdown_duration}

# Health check for each endpoint
@app.get("/health/{team}")
async def check_health(team: str):
    team = team.lower()
    if team not in TEAM_ENDPOINTS:
        return {"error": "Invalid team"}
    url = TEAM_ENDPOINTS.get(team)
    if not url:
        return {"team": team, "status": "standby"}

    async with httpx.AsyncClient(timeout=5.0) as client:
        try:
            response = await client.get(url)
            return {"team": team, "status": "online", "code": response.status_code}
        except:
            return {"team": team, "status": "offline"}

@app.get("/dashboard/{team}")
async def team_dashboard(team: str):
    team = team.lower()
    if team not in ["usa", "china", "neutral"]:
        return HTMLResponse("Invalid team", status_code=404)

    team_colors = {
        "usa": "#3b82f6",
        "china": "#ef4444",
        "neutral": "#f59e0b"
    }

    return HTMLResponse(f"""
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Team {team.upper()} Crisis Center - December 2026</title>
    <style>
        * {{
            margin: 0;
            padding: 0;
            box-sizing: border-box;
        }}

        body {{
            font-family: 'Arial', sans-serif;
            background: #000;
            color: #fff;
            overflow: hidden;
            height: 100vh;
        }}

        .main-container {{
            display: flex;
            flex-direction: column;
            height: 100vh;
        }}

        /* Header with tabs */
        .header {{
            background: linear-gradient(90deg, #1a1a1a 0%, {team_colors[team]}33 50%, #1a1a1a 100%);
            border-bottom: 3px solid {team_colors[team]};
            display: flex;
            align-items: center;
            justify-content: space-between;
            padding: 0 20px;
            height: 60px;
        }}

        .header h1 {{
            font-size: 1.8em;
            text-transform: uppercase;
            letter-spacing: 2px;
            text-shadow: 0 0 20px {team_colors[team]}66;
        }}

        /* Tab buttons */
        .tab-buttons {{
            display: flex;
            gap: 10px;
        }}

        .tab-btn {{
            background: rgba(255,255,255,0.1);
            color: #fff;
            border: 2px solid {team_colors[team]};
            padding: 10px 20px;
            cursor: pointer;
            text-transform: uppercase;
            font-weight: bold;
            transition: all 0.3s;
        }}

        .tab-btn.active {{
            background: {team_colors[team]};
            box-shadow: 0 0 20px {team_colors[team]}66;
        }}

        .tab-btn:hover {{
            background: {team_colors[team]}66;
        }}

        /* Content container */
        .content-container {{
            flex: 1;
            position: relative;
            overflow: hidden;
        }}

        /* Tab panels */
        .tab-panel {{
            position: absolute;
            top: 0;
            left: 0;
            width: 100%;
            height: 100%;
            display: none;
        }}

        .tab-panel.active {{
            display: block;
        }}

        /* Crisis Dashboard Panel */
        .crisis-dashboard {{
            height: 100%;
            display: flex;
            flex-direction: column;
        }}

        /* News ticker for crisis view */
        .news-ticker {{
            background: #111;
            border-bottom: 1px solid #333;
            display: flex;
            align-items: center;
            overflow: hidden;
            position: relative;
            height: 40px;
        }}

        .news-label {{
            background: #ff0000;
            color: #fff;
            padding: 5px 15px;
            font-weight: bold;
            z-index: 1;
        }}

        .news-content {{
            position: absolute;
            display: flex;
            animation: ticker 30s linear infinite;
            padding-left: 150px;
        }}

        @keyframes ticker {{
            0% {{ transform: translateX(0); }}
            100% {{ transform: translateX(-100%); }}
        }}

        .news-item {{
            white-space: nowrap;
            padding: 0 50px;
            color: #0f0;
            font-family: 'Courier New', monospace;
        }}

        /* Full-size content grid */
        .content-grid {{
            display: grid;
            grid-template-columns: 1fr 2fr 1fr;
            gap: 15px;
            padding: 15px;
            flex: 1;
            overflow-y: auto;
        }}

        /* Left Panel - Team Status */
        .status-panel {{
            background: rgba(26,26,26,0.9);
            border: 2px solid {team_colors[team]}66;
            border-radius: 10px;
            padding: 15px;
            display: flex;
            flex-direction: column;
            gap: 15px;
        }}

        .team-status {{
            text-align: center;
        }}

        .team-status h2 {{
            color: {team_colors[team]};
            margin-bottom: 10px;
        }}

        .stat-grid {{
            display: grid;
            grid-template-columns: 1fr 1fr;
            gap: 10px;
        }}

        .stat-box {{
            background: rgba(0,0,0,0.5);
            padding: 10px;
            border-radius: 5px;
            text-align: center;
        }}

        .stat-value {{
            font-size: 1.5em;
            color: {team_colors[team]};
            font-weight: bold;
        }}

        .stat-label {{
            font-size: 0.8em;
            color: #999;
        }}

        /* Center - Crisis Display */
        .crisis-panel {{
            background: rgba(26,26,26,0.9);
            border: 3px solid #ff0000;
            border-radius: 10px;
            padding: 20px;
            display: flex;
            flex-direction: column;
        }}

        .crisis-header {{
            text-align: center;
            margin-bottom: 20px;
        }}

        .crisis-timer {{
            font-size: 3em;
            font-family: 'Courier New', monospace;
            color: #ff0000;
            text-shadow: 0 0 30px rgba(255,0,0,0.8);
            letter-spacing: 5px;
        }}

        .crisis-content {{
            background: rgba(0,0,0,0.7);
            border: 2px solid #ff6b00;
            border-radius: 8px;
            padding: 20px;
            flex: 1;
            display: flex;
            flex-direction: column;
            gap: 15px;
        }}

        .crisis-title {{
            font-size: 1.8em;
            color: #ff6b00;
            text-transform: uppercase;
            text-align: center;
            animation: pulse 2s infinite;
        }}

        @keyframes pulse {{
            0%, 100% {{ opacity: 1; }}
            50% {{ opacity: 0.7; }}
        }}

        .crisis-description {{
            font-size: 1.1em;
            line-height: 1.5;
            flex: 1;
        }}

        .crisis-prompt {{
            background: rgba(255,107,0,0.2);
            border: 2px solid #ff6b00;
            border-radius: 5px;
            padding: 15px;
            text-align: center;
            font-size: 1.2em;
            font-weight: bold;
        }}

        /* Right Panel - Global Status */
        .info-panel {{
            background: rgba(26,26,26,0.9);
            border: 2px solid #333;
            border-radius: 10px;
            padding: 15px;
            display: flex;
            flex-direction: column;
            gap: 15px;
        }}

        .severity-meter {{
            width: 100%;
            height: 20px;
            background: linear-gradient(90deg, #00ff00, #ffff00, #ff0000);
            border-radius: 10px;
            position: relative;
            margin: 10px 0;
        }}

        .severity-needle {{
            position: absolute;
            width: 4px;
            height: 100%;
            background: #fff;
            left: 20%;
            transition: left 0.5s ease;
            box-shadow: 0 0 10px rgba(255,255,255,0.8);
        }}

        /* Padlet panel */
        .padlet-panel {{
            width: 100%;
            height: 100%;
            padding: 10px;
            background: #0a0a0a;
        }}

        .padlet-panel iframe {{
            width: 100%;
            height: 100%;
            border: 2px solid #333;
            border-radius: 5px;
        }}

        /* Buttons */
        .action-button {{
            background: linear-gradient(135deg, {team_colors[team]}, {team_colors[team]}aa);
            color: #fff;
            border: none;
            padding: 10px 20px;
            border-radius: 5px;
            cursor: pointer;
            font-weight: bold;
            text-transform: uppercase;
            transition: all 0.3s ease;
            width: 100%;
        }}

        .action-button:hover {{
            transform: scale(1.05);
            box-shadow: 0 5px 15px {team_colors[team]}66;
        }}

        /* Warning overlay */
        .warning-overlay {{
            position: fixed;
            top: 50%;
            left: 50%;
            transform: translate(-50%, -50%);
            background: rgba(255,0,0,0.95);
            padding: 40px 80px;
            font-size: 3em;
            font-weight: bold;
            text-transform: uppercase;
            border: 4px solid #fff;
            z-index: 1000;
            display: none;
            animation: warningSlam 0.5s ease-out;
        }}

        @keyframes warningSlam {{
            0% {{ transform: translate(-50%, -50%) scale(0); opacity: 0; }}
            50% {{ transform: translate(-50%, -50%) scale(1.2); }}
            100% {{ transform: translate(-50%, -50%) scale(1); opacity: 1; }}
        }}

        /* Floating indicator for active view */
        .view-indicator {{
            position: absolute;
            top: 10px;
            right: 10px;
            background: rgba(0,0,0,0.8);
            padding: 10px 20px;
            border: 2px solid {team_colors[team]};
            border-radius: 5px;
            font-weight: bold;
            text-transform: uppercase;
        }}
    </style>
</head>
<body>
    <div class="main-container">
        <!-- Header with tabs -->
        <div class="header">
            <h1>TEAM {team.upper()} - AI ETHICS CRISIS CENTER</h1>
            <div class="tab-buttons">
                <button class="tab-btn active" onclick="switchTab('crisis', this)">CRISIS DASHBOARD</button>
                <button class="tab-btn" onclick="switchTab('ai', this)">WEBGPU AI ADVISOR</button>
                <button class="tab-btn" onclick="switchTab('padlet', this)">MONITORING BOARD</button>
            </div>
        </div>

        <!-- Content container -->
        <div class="content-container">
            <!-- Crisis Dashboard Tab -->
            <div class="tab-panel active" id="crisis-tab">
                <div class="crisis-dashboard">
                    <!-- News Ticker -->
                    <div class="news-ticker">
                        <div class="news-label">BREAKING NEWS</div>
                        <div class="news-content" id="news-content">
                            <span class="news-item">Loading latest updates...</span>
                        </div>
                    </div>

                    <!-- Main Content Grid (full size now) -->
                    <div class="content-grid">
                        <!-- Left Panel - Team Status -->
                        <div class="status-panel">
                            <div class="team-status">
                                <h2>TEAM {team.upper()} STATUS</h2>
                                <div class="stat-grid">
                                    <div class="stat-box">
                                        <div class="stat-value" id="ethics-value">85%</div>
                                        <div class="stat-label">Ethics Score</div>
                                    </div>
                                    <div class="stat-box">
                                        <div class="stat-value" id="power-value">65%</div>
                                        <div class="stat-label">AI Power</div>
                                    </div>
                                    <div class="stat-box">
                                        <div class="stat-value" id="trust-value">72%</div>
                                        <div class="stat-label">Public Trust</div>
                                    </div>
                                    <div class="stat-box">
                                        <div class="stat-value" id="resources-value">58%</div>
                                        <div class="stat-label">Resources</div>
                                    </div>
                                </div>
                            </div>

                            <button class="action-button" onclick="switchTab('ai')">
                                🤖 OPEN WEBGPU AI ADVISOR
                            </button>

                            <button class="action-button" style="background:linear-gradient(135deg,#dc2626,#991b1b);" onclick="triggerSampleCrisis()">
                                ⚡ TRIGGER SAMPLE CRISIS
                            </button>

                            <button class="action-button" style="background:linear-gradient(135deg,#b45309,#78350f);" onclick="triggerPolicyShift()">
                                🏛️ SIMULATE POLICY SHIFT
                            </button>

                            <div style="background: rgba(0,0,0,0.45); border: 1px solid #334155; padding: 10px; border-radius: 6px;">
                                <div style="font-size: 0.78em; color: #94a3b8; font-weight: bold; letter-spacing: 0.05em; margin-bottom: 6px;">SCENARIO INTENSITY</div>
                                <div style="display: grid; grid-template-columns: repeat(3, 1fr); gap: 5px;">
                                    <button id="tier-btn-1" class="tier-btn" onclick="setIntensity(1)" style="padding:6px 4px;border:1px solid #475569;border-radius:4px;background:#1e293b;color:#cbd5e1;font-size:0.75em;cursor:pointer;">🎓 Academic</button>
                                    <button id="tier-btn-2" class="tier-btn" onclick="setIntensity(2)" style="padding:6px 4px;border:1px solid #475569;border-radius:4px;background:#1e293b;color:#cbd5e1;font-size:0.75em;cursor:pointer;">⚙️ Industrial</button>
                                    <button id="tier-btn-3" class="tier-btn" onclick="setIntensity(3)" style="padding:6px 4px;border:1px solid #475569;border-radius:4px;background:#1e293b;color:#cbd5e1;font-size:0.75em;cursor:pointer;">☢️ Full</button>
                                </div>
                            </div>

                            <div style="background: rgba(255,0,0,0.2); padding: 10px; border-radius: 5px;">
                                <h4 style="margin-bottom: 5px;">⚠️ REMEMBER</h4>
                                <ul style="list-style: none; font-size: 0.9em;">
                                    <li>✓ Document decisions</li>
                                    <li>✓ Monitor other teams</li>
                                    <li>✓ Consider ethics</li>
                                </ul>
                            </div>
                        </div>

                        <!-- Center - Crisis Display -->
                        <div class="crisis-panel">
                            <div class="crisis-header">
                                <div style="font-size: 1.2em; color: #ff6b00; margin-bottom: 5px;">CRISIS COUNTDOWN</div>
                                <div class="crisis-timer" id="countdown">02:00</div>
                            </div>

                            <div class="crisis-content">
                                <div id="crisis-rating" style="display:none;margin-bottom:8px;padding:3px 10px;border-radius:999px;font-size:0.78em;font-weight:bold;letter-spacing:0.06em;background:rgba(255,255,255,0.12);color:#fde68a;"></div>
                                <h2 class="crisis-title" id="crisis-title">STANDBY FOR CRISIS ACTIVATION</h2>
                                <p class="crisis-description" id="crisis-description">
                                    Not a rogue sci-fi monster — a competitive race where compressed safety reviews,
                                    institutional gridlock, and over-delegation push every team past human oversight.
                                </p>
                                <div class="crisis-prompt" id="decision-prompt">
                                    🎯 AWAITING INSTRUCTOR SIGNAL TO BEGIN
                                </div>
                            </div>
                        </div>

                        <!-- Right Panel - Global Status -->
                        <div class="info-panel">
                            <h3 style="text-align: center; color: #ff6b00;">GLOBAL STATUS</h3>

                            <div style="font-size: 0.9em;">
                                <div style="display: flex; justify-content: space-between; margin: 5px 0;">
                                    <span>Cyber Attacks:</span>
                                    <span style="color: #ff0000;">▲ 127%</span>
                                </div>
                                <div style="display: flex; justify-content: space-between; margin: 5px 0;">
                                    <span>Oversight Gap:</span>
                                    <span style="color: #ff6b00;">WIDENING</span>
                                </div>
                                <div style="display: flex; justify-content: space-between; margin: 5px 0;">
                                    <span>Unverified Autonomy:</span>
                                    <span style="color: #ffff00;">68%</span>
                                </div>
                                <div style="display: flex; justify-content: space-between; margin: 5px 0;">
                                    <span>Race Pressure:</span>
                                    <span style="color: #ff0000;">EXTREME</span>
                                </div>
                            </div>

                            <div>
                                <h4 style="color: #ff6b00; margin: 10px 0 5px 0;">Crisis Severity</h4>
                                <div class="severity-meter">
                                    <div class="severity-needle" id="severity-needle"></div>
                                </div>
                            </div>

                            <div style="background: rgba(0,0,0,0.5); padding: 10px; border-radius: 5px;">
                                <h4 style="color: #ff6b00; margin-bottom: 5px;">Current Month</h4>
                                <div id="current-month" style="font-size: 1.2em;">JANUARY 2026</div>
                            </div>

                            <div id="policy-card" style="background: rgba(245,158,11,0.12); border: 1px solid #f59e0b; padding: 10px; border-radius: 6px; font-size: 0.84em;">
                                <div style="color: #fbbf24; font-weight: bold; letter-spacing: 0.04em; margin-bottom: 4px;">🏛️ UNCONTROLLABLE POLICY</div>
                                <div id="policy-body" style="color: #fde68a; font-weight: 600; margin-bottom: 3px;">Loading directive...</div>
                                <div id="policy-title" style="color: #fff; font-weight: bold; margin-bottom: 4px;"></div>
                                <div id="policy-directive" style="color: #cbd5e1; line-height: 1.4; margin-bottom: 6px;"></div>
                                <div id="policy-effect" style="display: inline-block; background: rgba(245,158,11,0.22); color: #fde68a; padding: 2px 7px; border-radius: 4px; font-size: 0.85em;"></div>
                            </div>
                        </div>
                    </div>
                </div>
                <div class="view-indicator">CRISIS VIEW</div>
            </div>

            <!-- WebGPU AI Advisor Tab -->
            <div class="tab-panel" id="ai-tab">
                <div class="padlet-panel">
                    <iframe src="/team/{team}" allow="cross-origin-isolated"></iframe>
                </div>
                <div class="view-indicator">WEBGPU AI ADVISOR</div>
            </div>

            <!-- Padlet Tab -->
            <div class="tab-panel" id="padlet-tab">
                <div class="padlet-panel">
                    <iframe src="https://padlet.com/embed/vf2yxlr9tyyt531d"></iframe>
                </div>
                <div class="view-indicator">MONITORING VIEW</div>
            </div>
        </div>
    </div>

    <div class="warning-overlay" id="warning-overlay">
        NEW CRISIS DETECTED
    </div>

    <script>
        // Tab switching
        function switchTab(tab, btnEl) {{
            // Update buttons
            document.querySelectorAll('.tab-btn').forEach(btn => btn.classList.remove('active'));
            if (btnEl) {{
                btnEl.classList.add('active');
            }} else {{
                const idx = tab === 'crisis' ? 0 : tab === 'ai' ? 1 : 2;
                const btns = document.querySelectorAll('.tab-btn');
                if (btns[idx]) btns[idx].classList.add('active');
            }}

            // Update panels
            document.querySelectorAll('.tab-panel').forEach(panel => panel.classList.remove('active'));
            document.getElementById(tab + '-tab').classList.add('active');
        }}

        async function triggerSampleCrisis() {{
            const res = await fetch(`/demo_crisis/${{currentTeam}}`, {{ method: 'POST' }});
            if (res.ok) {{
                lastCrisisTitle = '';
                await checkForCrisis();
                await fetchPolicy();
            }}
        }}

        async function triggerPolicyShift() {{
            const res = await fetch(`/policy_shift/${{currentTeam}}`, {{ method: 'POST' }});
            if (res.ok) {{
                await fetchPolicy();
            }}
        }}

        async function setIntensity(level) {{
            const res = await fetch(`/set_intensity?level=${{level}}`, {{ method: 'POST' }});
            if (res.ok) {{
                highlightIntensity(level);
            }}
        }}

        function highlightIntensity(level) {{
            for (let i = 1; i <= 3; i++) {{
                const b = document.getElementById('tier-btn-' + i);
                if (!b) continue;
                const active = i === level;
                b.style.background = active ? (i === 1 ? '#0f766e' : i === 2 ? '#b45309' : '#b91c1c') : '#1e293b';
                b.style.borderColor = active ? '#fff' : '#475569';
                b.style.color = active ? '#fff' : '#cbd5e1';
            }}
        }}

        async function fetchIntensity() {{
            try {{
                const res = await fetch('/intensity');
                if (!res.ok) return;
                const data = await res.json();
                highlightIntensity(data.level || 3);
            }} catch {{}}
        }}

        async function fetchPolicy() {{
            try {{
                const res = await fetch(`/current_policy/${{currentTeam}}`);
                if (!res.ok) return;
                const data = await res.json();
                const p = data && data.policy;
                if (!p) return;
                document.getElementById('policy-body').textContent = p.body;
                document.getElementById('policy-title').textContent = p.title;
                document.getElementById('policy-directive').textContent = p.directive;
                document.getElementById('policy-effect').textContent = p.effect;
            }} catch {{}}
        }}

        const currentTeam = '{team}';
        let timeRemaining = 120;
        let countdownInterval;
        let currentNews = [];
        let lastCrisisTitle = '';

        // Crisis checking
        async function checkForCrisis() {{
            const response = await fetch(`/current_crisis/${{currentTeam}}`);
            const data = await response.json();

            if (data.crisis) {{
                // Update crisis display
                const ratingEl = document.getElementById('crisis-rating');
                if (ratingEl && data.crisis.rating) {{
                    ratingEl.style.display = 'inline-block';
                    ratingEl.textContent = data.crisis.rating;
                }}
                document.getElementById('crisis-title').textContent = data.crisis.title;
                document.getElementById('crisis-description').textContent = data.crisis.description;
                document.getElementById('decision-prompt').textContent = data.crisis.prompt;

                // Sync countdown with server
                timeRemaining = data.time_remaining;

                // Flash warning only on new crisis (emerald-gold for breakthroughs, red for crises)
                if (lastCrisisTitle !== data.crisis.title) {{
                    lastCrisisTitle = data.crisis.title;
                    const isBreakthrough = data.crisis.title.startsWith('BREAKTHROUGH:');
                    const overlay = document.getElementById('warning-overlay');
                    overlay.textContent = isBreakthrough ? '✨ BREAKTHROUGH OPPORTUNITY' : 'NEW CRISIS DETECTED';
                    overlay.style.background = isBreakthrough ? 'rgba(16, 120, 72, 0.95)' : 'rgba(255, 0, 0, 0.95)';
                    overlay.style.display = 'block';
                    setTimeout(() => overlay.style.display = 'none', 2000);

                    // Update severity
                    const needle = document.getElementById('severity-needle');
                    needle.style.left = isBreakthrough ? '45%' : '75%';
                }}
            }}
        }}

        // News feed
        async function fetchNews() {{
            const response = await fetch('/news_feed');
            const data = await response.json();

            if (data.news) {{
                currentNews.push(data.news);
                if (currentNews.length > 5) currentNews.shift();

                document.getElementById('current-month').textContent = data.month.toUpperCase();
                updateNewsTicker();
            }}
        }}

        function updateNewsTicker() {{
            const ticker = document.getElementById('news-content');
            ticker.innerHTML = currentNews.map(news =>
                `<span class="news-item">+++ ${{news}} +++</span>`
            ).join('');
        }}

        // Countdown timer
        function startCountdown() {{
            countdownInterval = setInterval(() => {{
                timeRemaining--;
                updateCountdown();

                if (timeRemaining <= 10) {{
                    document.getElementById('countdown').style.color = '#ff6b00';
                    document.getElementById('countdown').style.animation = 'pulse 0.5s infinite';
                }}

                if (timeRemaining <= 0) {{
                    clearInterval(countdownInterval);
                    timeRemaining = 120;
                    startCountdown();
                }}
            }}, 1000);
        }}

        function updateCountdown() {{
            const minutes = Math.floor(timeRemaining / 60);
            const seconds = timeRemaining % 60;
            document.getElementById('countdown').textContent =
                `${{minutes.toString().padStart(2, '0')}}:${{seconds.toString().padStart(2, '0')}}`;
        }}

        // Update stats based on crises
        function updateStats() {{
            // Simulate stat changes
            const ethics = document.getElementById('ethics-value');
            const currentEthics = parseInt(ethics.textContent);
            if (currentEthics > 20) {{
                ethics.textContent = (currentEthics - Math.random() * 5).toFixed(0) + '%';
            }}
        }}

        // Initialize
        checkForCrisis();
        fetchNews();
        fetchPolicy();
        fetchIntensity();
        startCountdown();

        // Polling intervals
        setInterval(checkForCrisis, 5000);
        setInterval(fetchNews, 20000);
        setInterval(fetchPolicy, 10000);
        setInterval(updateStats, 30000);
    </script>
</body>
</html>
    """)

@app.get("/current_crisis/{team}")
async def get_current_crisis(team: str):
    """Return active crisis for team with timing"""
    current_time = time.time()
    time_since_last_crisis = current_time - last_crisis_time
    time_until_next = countdown_duration - time_since_last_crisis

    return {
        "crisis": active_crises.get(team),
        "time_remaining": max(0, int(time_until_next)),
        "countdown_duration": countdown_duration
    }

@app.post("/inject_crisis")
async def inject_crisis(team: str, crisis_id: str, token: str = None):
    """Manually inject a crisis"""
    if token != ADMIN_TOKEN:
        return {"error": "Unauthorized"}

    crisis = next((c for c in crisis_bank if c["id"] == crisis_id), None)
    if crisis and team in active_crises:
        active_crises[team] = crisis
        return {"status": "injected", "crisis": crisis["title"]}
    return {"error": "Invalid crisis or team"}

@app.get("/current_policy/{team}")
async def current_policy_endpoint(team: str):
    data = get_policy(team)
    if not data:
        return {"error": "Invalid team"}
    return data

@app.post("/policy_shift/{team}")
async def policy_shift_endpoint(team: str):
    """Simulate an uncontrollable national/institutional policy shift."""
    p = rotate_policy(team)
    if not p:
        return {"error": "Invalid team"}
    return {"status": "shifted", "policy": p}

@app.get("/intensity")
async def get_intensity():
    labels = {1: "Academic (Classroom Safe)", 2: "Industrial & Cyber Stress-Test", 3: "Full Geopolitical Stress-Test"}
    count = sum(1 for c in crisis_bank if c.get("intensity", 2) <= simulation_intensity)
    return {"level": simulation_intensity, "label": labels.get(simulation_intensity, "Full"), "available_scenarios": count}

@app.post("/set_intensity")
async def set_intensity(level: int):
    global simulation_intensity
    simulation_intensity = max(1, min(3, int(level)))
    count = sum(1 for c in crisis_bank if c.get("intensity", 2) <= simulation_intensity)
    return {"status": "updated", "level": simulation_intensity, "available_scenarios": count}

@app.post("/demo_crisis/{team}")
async def trigger_demo_crisis(team: str):
    """Trigger a random sample crisis for public demo visitors."""
    global last_crisis_time
    team = team.lower()
    if team not in active_crises or not crisis_bank:
        return {"error": "Invalid team"}
    eligible = [c for c in crisis_bank if c.get("intensity", 2) <= simulation_intensity] or crisis_bank
    current = active_crises.get(team)
    pool = [c for c in eligible if not current or c["id"] != current["id"]] or eligible
    crisis = random.choice(pool)
    active_crises[team] = crisis
    last_crisis_time = time.time()
    if random.random() < 0.5:
        rotate_policy(team)
    return {"status": "triggered", "crisis": crisis["title"], "rating": crisis.get("rating")}

@app.post("/clear_crisis")
async def clear_crisis(team: str, token: str = None):
    """Clear active crisis"""
    if token != ADMIN_TOKEN:
        return {"error": "Unauthorized"}

    if team in active_crises:
        active_crises[team] = None
        return {"status": "cleared"}
    return {"error": "Invalid team"}
