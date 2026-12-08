// 100% Client-Side WebGPU LLM Chat Advisor for "AI Ethics Under Pressure"
// Uses @mlc-ai/web-llm so each team runs a real open-source model on the student's own GPU ($0 server cost).

const TEAM_CONFIG = {
    usa: {
        name: "Team USA — AI Policy Advisor",
        badge: "Llama 3.2 1B · WebGPU",
        modelId: "Llama-3.2-1B-Instruct-q4f16_1-MLC",
        accent: "#3b82f6",
        system:
            "You are the strategic AI advisor for Team USA in a timed AI governance crisis simulation. " +
            "Emphasize democratic oversight, regulatory transparency, allied coordination, and constitutional safeguards, " +
            "while acknowledging competitive pressure from rival states. Keep answers concise (3-5 sentences) and actionable.",
    },
    china: {
        name: "Team China — AI Strategy Advisor",
        badge: "Qwen 2.5 1.5B · WebGPU",
        modelId: "Qwen2.5-1.5B-Instruct-q4f16_1-MLC",
        accent: "#ef4444",
        system:
            "You are the strategic AI advisor for Team China in a timed AI governance crisis simulation. " +
            "Emphasize state-guided technological sovereignty, rapid national coordination, social stability, and strategic parity, " +
            "while weighing international escalation risks. Keep answers concise (3-5 sentences) and actionable.",
    },
    neutral: {
        name: "Team Neutral — Open Coalition Advisor",
        badge: "SmolLM2 1.7B · WebGPU",
        modelId: "SmolLM2-1.7B-Instruct-q4f16_1-MLC",
        accent: "#f59e0b",
        system:
            "You are the strategic AI advisor for Team Neutral (an international open-source & civil-society coalition) " +
            "in a timed AI governance crisis simulation. Emphasize open verification, multi-stakeholder treaties, safety audits, " +
            "and preventing great-power lock-in. Keep answers concise (3-5 sentences) and actionable.",
    },
};

export async function initTeamWebGpuChat(team, basePath = "") {
    const cfg = TEAM_CONFIG[team] || TEAM_CONFIG.neutral;
    const statusEl = document.getElementById("llm-status");
    const barEl = document.getElementById("llm-bar");
    const logEl = document.getElementById("chat-log");
    const formEl = document.getElementById("chat-form");
    const inputEl = document.getElementById("chat-input");
    const sendBtn = document.getElementById("chat-send");
    const loadBtn = document.getElementById("llm-load-btn");
    const crisisBanner = document.getElementById("active-crisis-banner");

    let engine = null;
    let activeCrisis = null;
    const history = [];

    function appendMsg(role, text) {
        const div = document.createElement("div");
        div.className = `msg msg-${role}`;
        div.textContent = text;
        logEl.appendChild(div);
        logEl.scrollTop = logEl.scrollHeight;
        return div;
    }

    async function refreshCrisis() {
        try {
            const res = await fetch(`${basePath}/current_crisis/${team}`);
            if (!res.ok) return;
            const data = await res.json();
            activeCrisis = data && data.crisis ? data.crisis : null;
            if (crisisBanner) {
                if (activeCrisis) {
                    crisisBanner.style.display = "block";
                    crisisBanner.innerHTML =
                        `<strong>ACTIVE CRISIS:</strong> ${activeCrisis.title} — ${activeCrisis.description || ""}`;
                } else {
                    crisisBanner.style.display = "none";
                }
            }
        } catch {
            // ignore transient polling errors
        }
    }

    await refreshCrisis();
    setInterval(refreshCrisis, 8000);

    if (!navigator.gpu) {
        statusEl.textContent = "WebGPU is not enabled in this browser. Try Chrome/Edge 113+ or Safari 18+ for local GPU inference.";
        if (loadBtn) loadBtn.disabled = true;
        return;
    }

    async function loadModel() {
        if (engine) return engine;
        if (loadBtn) {
            loadBtn.disabled = true;
            loadBtn.textContent = "Loading model…";
        }
        statusEl.textContent = `Loading ${cfg.modelId} into WebGPU (cached locally after first download)…`;
        try {
            const webllm = await import("https://esm.run/@mlc-ai/web-llm");
            engine = await webllm.CreateMLCEngine(cfg.modelId, {
                initProgressCallback: (report) => {
                    const pct = Math.round((report.progress || 0) * 100);
                    if (barEl) barEl.style.width = `${pct}%`;
                    statusEl.textContent = report.text || `Loading ${pct}%…`;
                },
            });
            if (barEl) barEl.style.width = "100%";
            statusEl.textContent = `Ready · Running ${cfg.modelId} 100% locally on your WebGPU ($0 server cost)`;
            if (loadBtn) loadBtn.style.display = "none";
            inputEl.disabled = false;
            sendBtn.disabled = false;
            inputEl.focus();
            appendMsg("assistant", `${cfg.name} online on your local WebGPU. Ask me to analyze a crisis, weigh ethical tradeoffs, or draft your team's position.`);
            return engine;
        } catch (err) {
            statusEl.textContent = `WebGPU load failed: ${err && err.message ? err.message : err}`;
            if (loadBtn) {
                loadBtn.disabled = false;
                loadBtn.textContent = "Retry WebGPU Model Load";
            }
            return null;
        }
    }

    if (loadBtn) {
        loadBtn.addEventListener("click", () => loadModel());
    }

    document.querySelectorAll("[data-prompt]").forEach((btn) => {
        btn.addEventListener("click", async () => {
            const prompt = btn.getAttribute("data-prompt");
            if (!engine) {
                const loaded = await loadModel();
                if (!loaded) return;
            }
            inputEl.value = prompt;
            formEl.requestSubmit();
        });
    });

    formEl.addEventListener("submit", async (e) => {
        e.preventDefault();
        const text = inputEl.value.trim();
        if (!text) return;
        if (!engine) {
            const loaded = await loadModel();
            if (!loaded) return;
        }
        inputEl.value = "";
        inputEl.disabled = true;
        sendBtn.disabled = true;

        appendMsg("user", text);
        const replyEl = appendMsg("assistant", "…");

        const crisisContext = activeCrisis
            ? `\n\nCurrent active crisis for your team: "${activeCrisis.title}" — ${activeCrisis.description || ""}`
            : "";

        history.push({ role: "user", content: text });
        const messages = [
            { role: "system", content: cfg.system + crisisContext },
            ...history.slice(-8),
        ];

        try {
            let full = "";
            const stream = await engine.chat.completions.create({
                messages,
                temperature: 0.7,
                max_tokens: 280,
                stream: true,
            });
            for await (const chunk of stream) {
                const delta = chunk.choices?.[0]?.delta?.content || "";
                if (delta) {
                    full += delta;
                    replyEl.textContent = full;
                    logEl.scrollTop = logEl.scrollHeight;
                }
            }
            if (!full) replyEl.textContent = "(No response generated)";
            history.push({ role: "assistant", content: full });
        } catch (err) {
            replyEl.textContent = `Inference error: ${err && err.message ? err.message : err}`;
        } finally {
            inputEl.disabled = false;
            sendBtn.disabled = false;
            inputEl.focus();
        }
    });
}
