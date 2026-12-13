const THEME_META = {
  maomao: {
    avatars: [
      "/static/chars/maomao_1.png",
      "/static/chars/maomao_3.png",
      "/static/chars/maomao_4.png",
      "/static/chars/maomao_2.png",
    ],
    emptyArt: "/static/chars/maomao_2.png",
    dropzoneArt: "/static/chars/maomao_3.png",
    isSticker: false,
    subtitle: "Boticário de Mídias 🌿",
    toast: "Tema Maomao 🌿",
    boop: "Miau~ Pronta pra guardar tudo! 🌿",
    sparkles: ["🌿", "💚", "✨", "🍵"],
  },
  ina: {
    avatars: [
      "/static/chars/ina_angel.png",
      "/static/chars/ina_glasses.png",
      "/static/chars/ina_sleepy.png",
    ],
    emptyArt: "/static/chars/ina_sleepy.png",
    dropzoneArt: "/static/chars/ina_glasses.png",
    isSticker: true,
    subtitle: "WAH~ 🐙",
    toast: "Tema Ninomae Ina'nis ✨",
    boop: "WAH~ Tudo pronto! ✨",
    sparkles: ["✨", "💜", "⭐", "🐙"],
  },
  yuno: {
    avatars: ["/static/chars/yuno.png"],
    emptyArt: "/static/chars/yuno.png",
    dropzoneArt: "/static/chars/yuno.png",
    isSticker: false,
    subtitle: "Modo Yuno 🎧",
    toast: "Tema Yuno 💖",
    boop: "Bora baixar umas coisinhas~ 💖",
    sparkles: ["💖", "✨", "🎧", "⭐"],
  },
  nangong: {
    avatars: ["/static/chars/nangong.png"],
    emptyArt: "/static/chars/nangong.png",
    dropzoneArt: "/static/chars/nangong.png",
    isSticker: true,
    subtitle: "Modo Nangong ✨",
    toast: "Tema Nangong 🩵",
    boop: "Brilhando pronto pra baixar! ✨",
    sparkles: ["✨", "🩵", "🎀", "⭐"],
  },
};

const state = {
  settings: null,
  theme: "maomao",
  avatarIdx: 0,
  jobs: [],
  celebratedJobs: new Set(),
  pollTimer: null,
  currentVideo: null,
  gifJobId: null,
  gifPollTimer: null,
  lastGifPath: null,
};

const $ = (sel) => document.querySelector(sel);
const $$ = (sel) => Array.from(document.querySelectorAll(sel));

function showToast(message) {
  const toast = $("#toast");
  toast.textContent = message;
  toast.classList.remove("hidden");
  clearTimeout(toast._t);
  toast._t = setTimeout(() => toast.classList.add("hidden"), 2800);
}

function celebrateSparkles(originEl = null) {
  const layer = $("#sparkleLayer");
  const emojis = (THEME_META[state.theme] || THEME_META.maomao).sparkles;
  let cx = window.innerWidth * 0.5;
  let cy = window.innerHeight * 0.35;
  if (originEl) {
    const r = originEl.getBoundingClientRect();
    cx = r.left + r.width / 2;
    cy = r.top + r.height / 2;
  }

  for (let i = 0; i < 12; i++) {
    const el = document.createElement("span");
    el.className = "sparkle-particle";
    el.textContent = emojis[i % emojis.length];
    const angle = (Math.PI * 2 * i) / 12 + (Math.random() - 0.5) * 0.4;
    const dist = 48 + Math.random() * 82;
    el.style.left = `${cx}px`;
    el.style.top = `${cy}px`;
    el.style.setProperty("--dx", `${Math.cos(angle) * dist}px`);
    el.style.setProperty("--dy", `${Math.sin(angle) * dist - 24}px`);
    el.style.setProperty("--rot", `${(Math.random() - 0.5) * 70}deg`);
    layer.appendChild(el);
    setTimeout(() => el.remove(), 1150);
  }
}

function mediaUrl(filePath) {
  return `/api/media?path=${encodeURIComponent(filePath)}`;
}

function escapeHtml(str) {
  return String(str ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

function normalizeTheme(theme) {
  if (theme in THEME_META) return theme;
  if (theme === "lavanda") return "ina";
  return "maomao";
}

function applyTheme(theme) {
  const valid = normalizeTheme(theme);
  state.theme = valid;
  state.avatarIdx = 0;
  const meta = THEME_META[valid];
  document.documentElement.dataset.theme = valid;

  const mainAvatar = meta.avatars[0];
  const headerImg = $("#brandAvatar");
  headerImg.src = mainAvatar;
  headerImg.classList.toggle("is-sticker", !!meta.isSticker);
  $("#faviconLink").href = mainAvatar;

  const dropImg = $("#dropzoneArtImg");
  if (dropImg) {
    dropImg.src = meta.dropzoneArt;
    dropImg.classList.toggle("is-sticker", !!meta.isSticker);
  }

  const emptyImg = $("#emptyArtImg");
  if (emptyImg) {
    emptyImg.src = meta.emptyArt;
    emptyImg.classList.toggle("is-sticker", !!meta.isSticker);
  }

  $$("[data-theme-pick]").forEach((el) => {
    el.classList.toggle("active", el.dataset.themePick === valid);
  });

  applyGreeting(state.settings?.nickname || "");
}

function applyGreeting(nickname) {
  const name = (nickname || "").trim();
  const meta = THEME_META[state.theme] || THEME_META.maomao;
  if (name) {
    $("#personalGreeting").textContent = `Oi, ${name} :3`;
    $("#heroHeading").textContent = `Oi, ${name}!`;
  } else {
    $("#personalGreeting").textContent = meta.subtitle;
    $("#heroHeading").textContent = "Baixar mídia";
  }
}

function switchTab(tabName) {
  $$(".tab-btn").forEach((b) => b.classList.toggle("active", b.dataset.tab === tabName));
  $$(".tab-panel").forEach((p) => p.classList.toggle("active", p.id === `tab-${tabName}`));
  if (tabName === "history") {
    loadHistory();
  }
}

async function api(url, opts = {}) {
  const res = await fetch(url, opts);
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new Error(data.detail || `Erro ${res.status}`);
  }
  return data;
}

/* ==================== SETTINGS ==================== */
async function loadSettings() {
  const s = await api("/api/settings");
  state.settings = s;
  $("#setDownloadDir").value = s.download_dir;
  $("#setCookiesBrowser").value = s.cookies_browser || "none";
  $("#setOrganizeBySite").checked = !!s.organize_by_site;
  $("#setConvertTwitterGif").checked = s.convert_twitter_gif !== false;
  $("#setNickname").value = s.nickname || "";
  const q = s.default_quality || "best";
  if (["best", "1080", "720", "480"].includes(q)) {
    $("#qualitySelect").value = q;
  }
  applyTheme(s.theme || "maomao");
}

async function selectTheme(theme) {
  const valid = normalizeTheme(theme);
  applyTheme(valid);
  try {
    state.settings = await api("/api/settings", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ theme: valid }),
    });
    showToast(THEME_META[valid].toast);
  } catch (err) {
    showToast(err.message);
  }
}

async function pickFolder() {
  try {
    const res = await api("/api/pick-folder", { method: "POST" });
    if (res.selected) {
      await loadSettings();
      showToast("Pasta atualizada!");
    }
  } catch (err) {
    showToast(err.message);
  }
}

async function openPathInExplorer(path) {
  try {
    await api("/api/open-folder", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ path }),
    });
  } catch (err) {
    showToast(err.message);
  }
}

/* ==================== DOWNLOADER ==================== */
function syncModeControls() {
  const mode = $("#modeSelect").value;
  $("#qualitySelect").classList.toggle("hidden", mode !== "media");
}

async function startDownloadFromInput() {
  const raw = $("#urlInput").value.trim();
  if (!raw) {
    showToast("Cole pelo menos um link primeiro :3");
    $("#urlInput").focus();
    return;
  }

  const urls = raw
    .split(/\r?\n/)
    .map((l) => l.trim())
    .filter(Boolean);

  const mode = $("#modeSelect").value;
  const quality = mode === "audio" ? "audio" : $("#qualitySelect").value;
  const saveAsGif = mode === "gif";

  const btn = $("#btnDownload");
  btn.disabled = true;
  try {
    await api("/api/downloads", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        urls,
        quality,
        save_as_gif: saveAsGif,
        convert_twitter_gif: state.settings ? state.settings.convert_twitter_gif !== false : true,
      }),
    });
    $("#urlInput").value = "";
    showToast(`${urls.length} link(s) na fila!`);
    await refreshJobs();
    ensurePolling();
  } catch (err) {
    showToast(err.message);
  } finally {
    btn.disabled = false;
  }
}

async function refreshJobs() {
  const data = await api("/api/jobs");
  state.jobs = data.jobs || [];

  for (const job of state.jobs) {
    if (job.status === "done" && !state.celebratedJobs.has(job.id)) {
      state.celebratedJobs.add(job.id);
      if (state.pollTimer) {
        celebrateSparkles();
        showToast("Download concluído!");
      }
    }
  }

  renderJobs();

  const hasActive = state.jobs.some((j) => ["queued", "downloading", "converting"].includes(j.status));
  if (!hasActive && state.pollTimer) {
    clearInterval(state.pollTimer);
    state.pollTimer = null;
  }
}

function ensurePolling() {
  if (!state.pollTimer) {
    state.pollTimer = setInterval(refreshJobs, 900);
  }
}

function statusBadgeHtml(status) {
  if (status === "done") return `<span class="badge success-badge">Pronto</span>`;
  if (status === "error") return `<span class="badge error-badge">Erro</span>`;
  if (status === "converting") return `<span class="badge info-badge">Convertendo...</span>`;
  return `<span class="badge info-badge">Baixando...</span>`;
}

function renderMediaItem(file) {
  const src = mediaUrl(file.path);
  let thumbHtml = `<div class="muted">${file.media_type.toUpperCase()}</div>`;
  if (file.media_type === "image" || file.media_type === "gif") {
    thumbHtml = `<img src="${src}" alt="${escapeHtml(file.filename)}" loading="lazy" data-lightbox="${escapeHtml(src)}" data-caption="${escapeHtml(file.filename)}" />`;
  } else if (file.media_type === "video") {
    thumbHtml = `<video src="${src}" controls preload="metadata"></video>`;
  }

  const gifBtn =
    file.media_type === "video"
      ? `<button class="btn btn-primary btn-xs" data-send-gif="${escapeHtml(file.path)}">Virar GIF</button>`
      : "";

  return `
    <div class="media-item">
      <div class="media-thumb">${thumbHtml}</div>
      <div class="media-body">
        <div class="media-name" title="${escapeHtml(file.filename)}">${escapeHtml(file.filename)}</div>
        <div class="media-meta">${file.media_type.toUpperCase()} • ${escapeHtml(file.size_human)}</div>
        <div class="media-actions">
          <button class="btn btn-soft btn-xs" data-open-path="${escapeHtml(file.path)}">Pasta</button>
          ${gifBtn}
        </div>
      </div>
    </div>
  `;
}

function renderJobs() {
  const container = $("#jobsContainer");
  const header = $("#jobsSectionHeader");
  const meta = THEME_META[state.theme] || THEME_META.maomao;

  if (!state.jobs.length) {
    header.classList.add("hidden");
    const cls = meta.isSticker ? "empty-avatar is-sticker" : "empty-avatar";
    container.innerHTML = `
      <div class="empty-state">
        <img src="${meta.emptyArt}" alt="" class="${cls}" id="emptyArtImg" />
        <p>Cole um link acima e clique em <strong>Baixar</strong> :3</p>
      </div>`;
    return;
  }

  header.classList.remove("hidden");
  $("#activeCountBadge").textContent = `${state.jobs.length}`;

  container.innerHTML = state.jobs
    .map((job) => {
      const fillClass = job.status === "done" ? "done" : job.status === "error" ? "error" : "";
      const pct = job.status === "done" ? 100 : job.progress || 0;
      const filesHtml =
        job.files && job.files.length
          ? `<div class="media-grid">${job.files.map(renderMediaItem).join("")}</div>`
          : "";

      return `
        <div class="job-card">
          <div class="job-top">
            <div class="job-title-wrap">
              <span class="pill">${escapeHtml(job.site)}</span>
              <span class="job-title" title="${escapeHtml(job.title || job.url)}">${escapeHtml(job.title || job.url)}</span>
            </div>
            ${statusBadgeHtml(job.status)}
          </div>
          <div class="progress-bar">
            <div class="progress-fill ${fillClass}" style="width: ${pct}%"></div>
          </div>
          <div class="job-msg ${job.status === "error" ? "job-error" : ""}">${escapeHtml(job.message)}</div>
          ${filesHtml}
        </div>
      `;
    })
    .join("");
}

/* ==================== VIDEO -> GIF CONVERTER ==================== */
function loadVideoIntoConverter(info) {
  state.currentVideo = info;
  $("#dropzone").classList.add("hidden");
  $("#videoStage").classList.remove("hidden");
  $("#btnChangeVideo").classList.remove("hidden");
  $("#btnConvertGif").disabled = false;
  $("#gifResultBox").classList.add("hidden");

  const player = $("#videoPreview");
  player.src = mediaUrl(info.path);
  player.load();

  const dur = Number(info.duration || 0);
  $("#trimStart").value = "0";
  $("#trimEnd").value = dur > 0 ? Math.min(dur, 10).toFixed(1) : "5";
  $("#trimStart").max = dur > 0 ? dur : "";
  $("#trimEnd").max = dur > 0 ? dur : "";

  const resStr = info.width && info.height ? `${info.width}×${info.height}` : "Vídeo";
  $("#videoMetaBar").innerHTML = `
    <span class="pill">${escapeHtml(info.filename)}</span>
    <span class="pill">${resStr} • ${dur.toFixed(1)}s</span>
  `;

  updateClipDurationHint();
}

function updateClipDurationHint() {
  const start = parseFloat($("#trimStart").value) || 0;
  const end = parseFloat($("#trimEnd").value) || 0;
  const diff = Math.max(0, end - start);
  $("#clipDurationHint").textContent = `Duração: ${diff.toFixed(1)}s`;
}

async function uploadVideoFile(file) {
  if (!file) return;
  showToast("Carregando vídeo...");
  const fd = new FormData();
  fd.append("file", file);
  try {
    const info = await api("/api/gif/upload", { method: "POST", body: fd });
    loadVideoIntoConverter(info);
  } catch (err) {
    showToast(err.message);
  }
}

async function sendLocalVideoToConverter(path) {
  try {
    const info = await api("/api/gif/inspect", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ path }),
    });
    loadVideoIntoConverter(info);
    switchTab("converter");
  } catch (err) {
    showToast(err.message);
  }
}

async function startGifConversion() {
  if (!state.currentVideo) return;
  const btn = $("#btnConvertGif");
  btn.disabled = true;
  $("#gifResultBox").classList.add("hidden");
  $("#gifProgressWrap").classList.remove("hidden");
  $("#gifProgressBar").style.width = "10%";
  $("#gifProgressText").textContent = "Convertendo...";

  try {
    const job = await api("/api/gif/convert", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        source_path: state.currentVideo.path,
        start_time: parseFloat($("#trimStart").value) || 0,
        end_time: parseFloat($("#trimEnd").value) || null,
        fps: parseInt($("#gifFps").value, 10),
        width: parseInt($("#gifWidth").value, 10),
        quality: $("#gifQuality").value,
        speed: parseFloat($("#gifSpeed").value),
        loop: parseInt($("#gifLoop").value, 10),
        playback_mode: $("#gifMode").value,
        output_name: $("#gifOutputName").value.trim() || null,
      }),
    });
    state.gifJobId = job.id;
    pollGifJob();
  } catch (err) {
    btn.disabled = false;
    $("#gifProgressText").textContent = err.message;
    showToast(err.message);
  }
}

function pollGifJob() {
  clearInterval(state.gifPollTimer);
  state.gifPollTimer = setInterval(async () => {
    if (!state.gifJobId) return;
    try {
      const job = await api(`/api/gif/jobs/${state.gifJobId}`);
      $("#gifProgressBar").style.width = `${job.progress || 10}%`;
      $("#gifProgressText").textContent = job.message || "Convertendo...";

      if (job.status === "done") {
        clearInterval(state.gifPollTimer);
        $("#btnConvertGif").disabled = false;
        const r = job.result;
        state.lastGifPath = r.path;
        const url = `${mediaUrl(r.path)}&t=${Date.now()}`;
        $("#gifResultImg").src = url;
        $("#gifResultImg").dataset.lightbox = url;
        $("#gifResultImg").dataset.caption = r.filename;
        $("#gifResultStats").textContent = `${r.width}×${r.height} • ${r.size_human}`;
        $("#btnDownloadGifCopy").href = url;
        $("#btnDownloadGifCopy").download = r.filename;
        $("#gifResultBox").classList.remove("hidden");
        celebrateSparkles($("#btnConvertGif"));
        showToast("GIF salvo!");
      } else if (job.status === "error") {
        clearInterval(state.gifPollTimer);
        $("#btnConvertGif").disabled = false;
        showToast(job.error || "Erro ao converter GIF.");
      }
    } catch (err) {
      clearInterval(state.gifPollTimer);
      $("#btnConvertGif").disabled = false;
      showToast(err.message);
    }
  }, 500);
}

/* ==================== HISTORY ==================== */
async function loadHistory() {
  const data = await api("/api/history");
  const items = data.items || [];
  const container = $("#historyContainer");

  if (!items.length) {
    container.innerHTML = `<div class="empty-state"><p>Nada no histórico ainda.</p></div>`;
    return;
  }

  container.innerHTML = items
    .map((item) => {
      const first = (item.files && item.files[0]) || null;
      let thumb = `<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/></svg>`;
      if (first && (first.media_type === "image" || first.media_type === "gif")) {
        const src = mediaUrl(first.path);
        thumb = `<img src="${src}" alt="" loading="lazy" data-lightbox="${escapeHtml(src)}" data-caption="${escapeHtml(first.filename)}" />`;
      } else if (first && first.media_type === "video") {
        thumb = `<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2"><rect x="2" y="4" width="20" height="16" rx="3"/><polygon points="10 9 15 12 10 15 10 9"/></svg>`;
      }

      const openTarget = first ? first.path : item.output_dir;
      const gifBtn =
        first && first.media_type === "video"
          ? `<button class="btn btn-primary btn-xs" data-send-gif="${escapeHtml(first.path)}">Virar GIF</button>`
          : "";

      return `
        <div class="history-item">
          <div class="history-left">
            <div class="history-thumb">${thumb}</div>
            <div class="history-info">
              <div class="history-title" title="${escapeHtml(item.title)}">${escapeHtml(item.title)}</div>
              <div class="history-sub">${escapeHtml(item.site)} • ${escapeHtml(first ? first.size_human : "")} • ${escapeHtml(item.created_at || "")}</div>
            </div>
          </div>
          <div class="history-actions">
            ${openTarget ? `<button class="btn btn-soft btn-xs" data-open-path="${escapeHtml(openTarget)}">Pasta</button>` : ""}
            ${gifBtn}
          </div>
        </div>
      `;
    })
    .join("");
}

/* ==================== EVENT WIRING ==================== */
function wireEvents() {
  $$(".tab-btn").forEach((btn) => {
    btn.addEventListener("click", () => switchTab(btn.dataset.tab));
  });

  // Clicking the header avatar cycles through the character's uploaded poses + spawns sparkles!
  $("#brandAvatar").addEventListener("click", (e) => {
    const meta = THEME_META[state.theme] || THEME_META.maomao;
    if (meta.avatars.length > 1) {
      state.avatarIdx = (state.avatarIdx + 1) % meta.avatars.length;
      $("#brandAvatar").src = meta.avatars[state.avatarIdx];
    }
    celebrateSparkles(e.currentTarget);
    showToast(meta.boop);
  });

  $$("[data-theme-pick]").forEach((btn) => {
    btn.addEventListener("click", () => selectTheme(btn.dataset.themePick));
  });

  $("#modeSelect").addEventListener("change", syncModeControls);

  $("#btnQuickNickname").addEventListener("click", () => {
    $("#quickNicknameInput").value = state.settings?.nickname || "";
    $("#nicknameModal").classList.remove("hidden");
    $("#quickNicknameInput").focus();
  });
  $("#btnCancelNickname").addEventListener("click", () => {
    $("#nicknameModal").classList.add("hidden");
  });
  $("#nicknameModal").addEventListener("click", (e) => {
    if (e.target === $("#nicknameModal")) $("#nicknameModal").classList.add("hidden");
  });
  $("#btnConfirmNickname").addEventListener("click", async () => {
    const nickname = $("#quickNicknameInput").value.trim();
    state.settings = await api("/api/settings", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ nickname }),
    });
    $("#setNickname").value = nickname;
    applyGreeting(nickname);
    $("#nicknameModal").classList.add("hidden");
    celebrateSparkles();
    showToast(nickname ? `Oi, ${nickname}!` : "Salvo!");
  });
  $("#quickNicknameInput").addEventListener("keydown", (e) => {
    if (e.key === "Enter") $("#btnConfirmNickname").click();
  });

  $("#btnOpenMainFolder").addEventListener("click", () => {
    if (state.settings?.download_dir) openPathInExplorer(state.settings.download_dir);
  });

  $("#btnPickFolder").addEventListener("click", pickFolder);

  $("#btnPasteUrl").addEventListener("click", async () => {
    try {
      const text = await navigator.clipboard.readText();
      if (text) {
        const cur = $("#urlInput").value.trim();
        $("#urlInput").value = cur ? `${cur}\n${text.trim()}` : text.trim();
        showToast("Link colado!");
      }
    } catch {
      showToast("Use Ctrl+V no campo.");
      $("#urlInput").focus();
    }
  });

  $("#btnClearUrl").addEventListener("click", () => {
    $("#urlInput").value = "";
    $("#urlInput").focus();
  });

  $("#btnDownload").addEventListener("click", startDownloadFromInput);
  $("#urlInput").addEventListener("keydown", (e) => {
    if (e.ctrlKey && e.key === "Enter") {
      e.preventDefault();
      startDownloadFromInput();
    }
  });

  document.addEventListener("click", (e) => {
    const openBtn = e.target.closest("[data-open-path]");
    if (openBtn) {
      openPathInExplorer(openBtn.dataset.openPath);
      return;
    }
    const gifBtn = e.target.closest("[data-send-gif]");
    if (gifBtn) {
      sendLocalVideoToConverter(gifBtn.dataset.sendGif);
      return;
    }
    const lbTarget = e.target.closest("[data-lightbox]");
    if (lbTarget) {
      $("#lightboxImg").src = lbTarget.dataset.lightbox;
      $("#lightboxCaption").textContent = lbTarget.dataset.caption || "";
      $("#lightbox").classList.remove("hidden");
    }
  });

  $("#lightboxClose").addEventListener("click", () => $("#lightbox").classList.add("hidden"));
  $("#lightbox").addEventListener("click", (e) => {
    if (e.target === $("#lightbox")) $("#lightbox").classList.add("hidden");
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
      $("#lightbox").classList.add("hidden");
      $("#nicknameModal").classList.add("hidden");
    }
  });

  const dropzone = $("#dropzone");
  const fileInput = $("#videoFileInput");
  $("#btnSelectVideo").addEventListener("click", (e) => {
    e.stopPropagation();
    fileInput.click();
  });
  dropzone.addEventListener("click", () => fileInput.click());
  fileInput.addEventListener("change", () => {
    if (fileInput.files?.[0]) uploadVideoFile(fileInput.files[0]);
    fileInput.value = "";
  });
  dropzone.addEventListener("dragover", (e) => {
    e.preventDefault();
    dropzone.classList.add("dragover");
  });
  dropzone.addEventListener("dragleave", () => dropzone.classList.remove("dragover"));
  dropzone.addEventListener("drop", (e) => {
    e.preventDefault();
    dropzone.classList.remove("dragover");
    const file = e.dataTransfer.files?.[0];
    if (file) uploadVideoFile(file);
  });

  $("#btnChangeVideo").addEventListener("click", () => {
    state.currentVideo = null;
    $("#videoPreview").pause();
    $("#videoPreview").removeAttribute("src");
    $("#videoStage").classList.add("hidden");
    $("#dropzone").classList.remove("hidden");
    $("#btnChangeVideo").classList.add("hidden");
    $("#btnConvertGif").disabled = true;
    $("#gifResultBox").classList.add("hidden");
    $("#gifProgressWrap").classList.add("hidden");
  });

  $("#btnSetStartNow").addEventListener("click", () => {
    const t = $("#videoPreview").currentTime || 0;
    $("#trimStart").value = t.toFixed(1);
    if (parseFloat($("#trimEnd").value) <= t) {
      $("#trimEnd").value = (t + 5).toFixed(1);
    }
    updateClipDurationHint();
  });

  $("#btnSetEndNow").addEventListener("click", () => {
    const t = $("#videoPreview").currentTime || 0;
    $("#trimEnd").value = t.toFixed(1);
    updateClipDurationHint();
  });

  $("#trimStart").addEventListener("input", updateClipDurationHint);
  $("#trimEnd").addEventListener("input", updateClipDurationHint);

  $("#btnPreviewClip").addEventListener("click", () => {
    const player = $("#videoPreview");
    const start = parseFloat($("#trimStart").value) || 0;
    const end = parseFloat($("#trimEnd").value) || 0;
    player.currentTime = start;
    player.play();
    const stopAtEnd = () => {
      if (end > start && player.currentTime >= end) {
        player.pause();
        player.removeEventListener("timeupdate", stopAtEnd);
      }
    };
    player.addEventListener("timeupdate", stopAtEnd);
  });

  $("#btnConvertGif").addEventListener("click", startGifConversion);
  $("#btnOpenGifFolder").addEventListener("click", () => {
    if (state.lastGifPath) openPathInExplorer(state.lastGifPath);
  });

  $("#btnSaveSettings").addEventListener("click", async () => {
    try {
      await api("/api/settings", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          nickname: $("#setNickname").value.trim(),
          cookies_browser: $("#setCookiesBrowser").value,
          organize_by_site: $("#setOrganizeBySite").checked,
          convert_twitter_gif: $("#setConvertTwitterGif").checked,
        }),
      });
      await loadSettings();
      celebrateSparkles($("#btnSaveSettings"));
      showToast("Configurações salvas!");
    } catch (err) {
      showToast(err.message);
    }
  });

  $("#btnClearHistory").addEventListener("click", async () => {
    await api("/api/history", { method: "DELETE" });
    await loadHistory();
    showToast("Histórico limpo.");
  });
}

async function init() {
  wireEvents();
  syncModeControls();
  await loadSettings();
  await refreshJobs();
}

init();
