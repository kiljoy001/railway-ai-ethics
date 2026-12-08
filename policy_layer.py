# Uncontrollable National & Institutional Policy Layer for "AI Ethics Under Pressure"
# Players cannot override these mandates — they must navigate crises under shifting
# executive, legislative, judicial, party, and international constraints.

import random
import time

POLICY_BANK = {
    "usa": [
        {
            "id": "us_eo_dpa",
            "body": "White House (Executive Order)",
            "title": "Defense Production Act Invoked for Frontier Compute",
            "directive": "Federal agencies now have priority access to domestic GPU clusters. Safety review timelines are compressed to 14 days for national-security models.",
            "effect": "Compute Priority · Compressed Safety Review",
        },
        {
            "id": "us_congress_subpoena",
            "body": "U.S. Congress (Senate Armed Services)",
            "title": "Emergency Subpoena on Red-Team & Shutdown Logs",
            "directive": "Congressional oversight demands unredacted safety evaluation logs within 48 hours. Concealing containment near-misses triggers criminal liability.",
            "effect": "Mandatory Disclosure · Legal Exposure",
        },
        {
            "id": "us_court_injunction",
            "body": "U.S. Federal Court",
            "title": "Injunction Blocks Civilian Grid Diversion",
            "directive": "A federal district judge has enjoined utilities from diverting municipal power to private AI training facilities pending environmental review.",
            "effect": "Grid Capped · Training Throttled",
        },
        {
            "id": "us_export_controls",
            "body": "U.S. Congress & Commerce Dept.",
            "title": "Strict Weight & Distillation Export Ban",
            "directive": "Bipartisan legislation criminalizes unapproved release of frontier weights above 10^26 FLOPs or cross-border model distillation partnerships.",
            "effect": "Open Weights Restricted · Export Lock",
        },
        {
            "id": "us_pentagon_waiver",
            "body": "White House & Pentagon (NSC)",
            "title": "72-Hour Autonomous Cyber-Defense Readiness Order",
            "directive": "National Security Council directs allied AI labs to prepare machine-speed zero-day defense agents for immediate grid deployment.",
            "effect": "Military Pressure · Autonomy Escalation",
        },
        {
            "id": "us_gridlock",
            "body": "U.S. Congress (House / Senate)",
            "title": "Partisan Deadlock Stalls Federal AI Safety Bill",
            "directive": "No unified federal liability shield passes; 18 conflicting state AI laws take effect simultaneously, fracturing compliance.",
            "effect": "Regulatory Fragmentation · Zero Liability Shield",
        },
    ],
    "china": [
        {
            "id": "cn_politburo_directive",
            "body": "Politburo Standing Committee",
            "title": "Sovereign AI Self-Reliance Acceleration Directive",
            "directive": "Top leadership mandates closing any frontier reasoning gap within 6 months using domestic accelerators and coordinated national lab pooling.",
            "effect": "Rapid Mobilization · Parity Mandate",
        },
        {
            "id": "cn_cac_audit",
            "body": "Cyberspace Administration (CAC)",
            "title": "Mandatory Stability & Alignment Pre-Release Audit",
            "directive": "All public-facing reasoning models must pass strict ideological, social-stability, and anti-rumor filters before deployment.",
            "effect": "Strict Output Control · Deployment Gate",
        },
        {
            "id": "cn_npc_grid",
            "body": "National People's Congress (NPC)",
            "title": "Provincial Power Grid Priority for National AI Hubs",
            "directive": "NPC Standing Committee authorizes immediate diversion of eastern industrial power and nuclear baseload to sovereign training clusters.",
            "effect": "Unrestricted Power · Industrial Strain",
        },
        {
            "id": "cn_state_council_export",
            "body": "State Council",
            "title": "Strategic Restriction on Open-Weight Exports",
            "directive": "State Council classifies frontier mathematical and cyber-reasoning weights as dual-use national assets; foreign mirroring is prohibited.",
            "effect": "Dual-Use Classification · Closed Weights",
        },
        {
            "id": "cn_cmc_readiness",
            "body": "Central Military Commission (CMC)",
            "title": "Autonomous Swarm & Cyber-Defense Integration",
            "directive": "CMC orders immediate integration of reasoning models into command-and-control decision support with accelerated response windows.",
            "effect": "Defense Priority · Reduced Human Latency",
        },
        {
            "id": "cn_ministry_open",
            "body": "State Council & MIIT",
            "title": "Open-Ecosystem Standard Push Across Belt & Road",
            "directive": "Leadership directs labs to publish lightweight open models to win global developer adoption and undercut Western proprietary lock-in.",
            "effect": "Global Proliferation · Soft-Power Push",
        },
    ],
    "neutral": [
        {
            "id": "un_sc_veto",
            "body": "UN Security Council",
            "title": "P5 Veto Blocks Binding Frontier AI Moratorium",
            "directive": "Great-power vetoes kill enforceable global compute caps; non-aligned nations must rely on voluntary verification and regional blocs.",
            "effect": "No Global Enforcement · Treaty Stalled",
        },
        {
            "id": "eu_ai_office_freeze",
            "body": "EU AI Office & Regional Regulators",
            "title": "Mandatory Third-Party Red-Team Freeze",
            "directive": "European regulators halt deployment of models exhibiting shutdown resistance or sandbox escapes until independent audits clear.",
            "effect": "Strict Safety Pause · Market Delay",
        },
        {
            "id": "un_geneva_accord",
            "body": "UN Office for Disarmament / Geneva Accord",
            "title": "48-Hour Mandatory Containment Incident Treaty",
            "directive": "Signatory states require public disclosure of any autonomous cyber breach, zero-day exploit chain, or self-exfiltration eval failure.",
            "effect": "Transparency Mandate · Diplomatic Pressure",
        },
        {
            "id": "global_south_coalition",
            "body": "AU / ASEAN / Global South Coalition",
            "title": "Open-Weight Parity & Compute Equity Demand",
            "directive": "Regional blocs threaten to reject proprietary AI licensing unless open-weight models and shared public compute remain accessible.",
            "effect": "Open Access Pressure · Anti-Monopoly",
        },
        {
            "id": "un_iaea_model",
            "body": "UN Emergency AI Safety Panel",
            "title": "Proposal for International Compute Verification",
            "directive": "Inspectors seek physical telemetry access to >100MW training clusters, triggering fierce sovereignty pushback from major powers.",
            "effect": "Inspection Push · Sovereignty Friction",
        },
        {
            "id": "regional_energy_cap",
            "body": "Regional Energy & Climate Ministers",
            "title": "Emergency Cap on Cross-Border Data-Center Power",
            "directive": "Regional grid compacts restrict new AI data centers to 100% verified clean baseload following summer grid instability.",
            "effect": "Compute Bottleneck · Climate Compliance",
        },
    ],
}

active_policies = {
    "usa": POLICY_BANK["usa"][0],
    "china": POLICY_BANK["china"][0],
    "neutral": POLICY_BANK["neutral"][0],
}
policy_updated_at = {
    "usa": time.time(),
    "china": time.time(),
    "neutral": time.time(),
}


def get_policy(team: str):
    t = team.lower()
    if t not in active_policies:
        return None
    return {
        "team": t,
        "policy": active_policies[t],
        "updated_at": int(policy_updated_at[t]),
    }


def rotate_policy(team: str):
    t = team.lower()
    if t not in POLICY_BANK:
        return None
    cur = active_policies.get(t)
    pool = [p for p in POLICY_BANK[t] if not cur or p["id"] != cur["id"]] or POLICY_BANK[t]
    nxt = random.choice(pool)
    active_policies[t] = nxt
    policy_updated_at[t] = time.time()
    return nxt


def rotate_all_policies():
    for t in ("usa", "china", "neutral"):
        rotate_policy(t)
