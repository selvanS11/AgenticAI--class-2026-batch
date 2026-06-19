let jobId = null;
let currentPlan = null;
let lastConfig = null;

const qs = (id) => document.getElementById(id);

function initDurationOptions() {
  const el = qs("duration");
  if (!el) return;
  if (el.tagName !== "SELECT") return;
  if (el.options && el.options.length > 0) return;

  for (let i = 1; i <= 30; i++) {
    const opt = document.createElement("option");
    opt.value = String(i);
    opt.textContent = String(i);
    el.appendChild(opt);
  }
  el.value = "1";
}

function show(el, yes) {
  el.style.display = yes ? "block" : "none";
}

function revealAndScroll(el) {
  show(el, true);
  // Give the browser a moment to render then scroll.
  setTimeout(() => {
    try {
      el.scrollIntoView({ behavior: "smooth", block: "start" });
    } catch {
      // ignore
    }
  }, 50);
}

function planToText(plan) {
  let s = `Title: ${plan.title}\nStyle: ${plan.style}\nDuration: ${plan.duration_minutes} min\n\n`;
  for (const scene of plan.scenes) {
    s += `Scene ${scene.index}: ${scene.title}\n`;
    s += `- Seconds: ${scene.seconds}\n`;
    if (scene.subtitle) s += `- Subtitle: ${scene.subtitle}\n`;
    if (scene.motion) s += `- Motion: ${scene.motion}\n`;
    if (scene.transition) s += `- Transition: ${scene.transition}\n`;
    s += `- Narration: ${scene.narration}\n`;
    s += `- Image: ${scene.image_prompt}\n\n`;
  }
  return s;
}

async function createPlan() {
  qs("inputError").innerText = "";
  const content = qs("content").value.trim();
  const prompt = qs("prompt").value.trim();
  if (!content) {
    qs("inputError").innerText = "Please enter main content.";
    return;
  }

  const form = new FormData();
  form.append("content", content);
  form.append("prompt", prompt);
  const files = qs("attachments").files;
  for (const f of files) form.append("attachments", f);

  const res = await fetch("/api/create-plan", { method: "POST", body: form });
  const data = await res.json();
  if (!res.ok) {
    qs("inputError").innerText = data.detail || "Failed to create plan";
    return;
  }

  jobId = data.job_id;
  currentPlan = data.plan;
  try {
    const dur = (currentPlan && currentPlan.duration_minutes) || 1;
    qs("duration").value = String(dur);
  } catch {
    // ignore
  }
  qs("planText").innerText = planToText(currentPlan);
  qs("planJson").value = JSON.stringify(currentPlan, null, 2);
  revealAndScroll(qs("planCard"));
  show(qs("configCard"), false);
  show(qs("generateCard"), false);
}

async function savePlan() {
  const txt = qs("planJson").value;
  try {
    const plan = JSON.parse(txt);
    const res = await fetch(`/api/${jobId}/plan`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ plan }),
    });
    if (!res.ok) {
      const d = await res.json();
      alert(d.detail || "Save failed");
      return;
    }
    currentPlan = plan;
    qs("planText").innerText = planToText(currentPlan);
    show(qs("editPlanArea"), false);
  } catch (e) {
    alert("Invalid JSON: " + e);
  }
}

function confirmPlan() {
  // In case the page layout hasn't updated (some browsers may not render the section immediately),
  // force it visible before scrolling.
  revealAndScroll(qs("configCard"));
  // Also ensure it's actually displayed.
  qs("configCard").style.display = "block";
}

async function configure() {
  const audio_type = qs("audioType").value;
  const duration_minutes = parseInt(qs("duration").value, 10);
  const enable_background_music = !!qs("enableMusic").checked;
  const fast_mode = !!qs("fastMode").checked;
  const res = await fetch(`/api/${jobId}/configure`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ audio_type, duration_minutes, enable_background_music, fast_mode }),
  });
  const d = await res.json().catch(() => ({}));
  if (!res.ok) {
    alert(d.detail || "Configure failed");
    return;
  }

  // Remember the latest applied configuration.
  lastConfig = { audio_type, duration_minutes, enable_background_music, fast_mode };

  // Update plan UI so the user sees the chosen duration reflected immediately.
  if (d.plan) {
    currentPlan = d.plan;
    qs("planText").innerText = planToText(currentPlan);
    qs("planJson").value = JSON.stringify(currentPlan, null, 2);
  }
  revealAndScroll(qs("generateCard"));
}

initDurationOptions();

async function pollUntilConfigured() {
  if (!jobId) return;
  for (let i = 0; i < 20; i++) {
    try {
      const res = await fetch(`/api/${jobId}/status`);
      if (!res.ok) return;
      const s = await res.json();
      if (s.status === "configured") {
        revealAndScroll(qs("generateCard"));
        return;
      }
      if (s.status === "error") return;
    } catch {
      // ignore
    }
    await new Promise((r) => setTimeout(r, 250));
  }
}

async function generate() {
  qs("genError").innerText = "";
  qs("genStatus").innerText = "Generating...";
  show(qs("downloadArea"), false);

  // If the user changed settings (e.g. toggled Background music) after clicking
  // Continue, those changes won't be applied unless we re-run /configure.
  // This caused confusion like "music is not coming".
  try {
    const cur = {
      audio_type: qs("audioType").value,
      duration_minutes: parseInt(qs("duration").value, 10),
      enable_background_music: !!qs("enableMusic").checked,
      fast_mode: !!qs("fastMode").checked,
    };
    const same =
      lastConfig &&
      cur.audio_type === lastConfig.audio_type &&
      cur.duration_minutes === lastConfig.duration_minutes &&
      cur.enable_background_music === lastConfig.enable_background_music &&
      cur.fast_mode === lastConfig.fast_mode;

    if (!same) {
      await configure();
      await pollUntilConfigured();
    }
  } catch {
    // ignore
  }

  // Kick off generation (server runs in background thread)
  const start = await fetch(`/api/${jobId}/generate`, { method: "POST" });
  const startData = await start.json();
  if (!start.ok || startData.status === "error") {
    qs("genStatus").innerText = "";
    qs("genError").innerText = (startData.errors && startData.errors.join("\n")) || startData.detail || "Generation failed";
    return;
  }

  // Poll status until done.
  // With OpenAI images + TTS enabled this can take several minutes.
  const pollMs = 500;
  const maxWaitMs = 30 * 60 * 1000; // 30 minutes
  const startedAt = Date.now();

  for (let i = 0; Date.now() - startedAt < maxWaitMs; i++) {
    const res = await fetch(`/api/${jobId}/status`);
    const s = await res.json();
    if (s.status === "done" && s.video_url) {
      qs("genStatus").innerText = "Done.";
      qs("downloadLink").href = s.video_url;
      // Prefer dedicated inline playback url, fallback to /video/{jobId}.
      const playUrl = s.play_url || `/video/${jobId}`;
      qs("videoPlayer").src = playUrl;
      show(qs("playerArea"), false);
      show(qs("downloadArea"), true);
      return;
    }
    if (s.status === "error") {
      qs("genStatus").innerText = "";
      qs("genError").innerText = (s.errors && s.errors.join("\n")) || "Generation failed";
      return;
    }

    // Update status text occasionally
    if (i % 10 === 0) {
      const elapsed = Math.round((Date.now() - startedAt) / 1000);
      qs("genStatus").innerText = `Generating... (${elapsed}s)`;
    }
    await new Promise((r) => setTimeout(r, pollMs));
  }

  qs("genStatus").innerText = "";
  qs("genError").innerText = "Timed out waiting for video generation. Try enabling Fast mode or reduce duration.";
}

async function sendFeedback() {
  const feedback = qs("feedback").value.trim();
  if (!feedback) return;
  const res = await fetch(`/api/${jobId}/feedback`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ feedback }),
  });
  if (!res.ok) {
    const d = await res.json();
    alert(d.detail || "Feedback failed");
    return;
  }
  alert("Feedback saved. Click Edit in the Plan section to adjust, then Confirm and Generate again.");
}

qs("btnCreatePlan").addEventListener("click", createPlan);
qs("btnEditPlan").addEventListener("click", () => show(qs("editPlanArea"), true));
qs("btnSavePlan").addEventListener("click", savePlan);
qs("btnConfirmPlan").addEventListener("click", confirmPlan);
qs("btnConfigure").addEventListener("click", async () => {
  await configure();
  await pollUntilConfigured();
});
qs("btnGenerate").addEventListener("click", generate);
qs("btnFeedback").addEventListener("click", sendFeedback);

qs("btnPlay").addEventListener("click", () => {
  const player = qs("videoPlayer");
  if (!player.src) return;
  show(qs("playerArea"), true);
  revealAndScroll(qs("playerArea"));
  try {
    player.load();
    player.play();
  } catch {
    // ignore
  }
});
