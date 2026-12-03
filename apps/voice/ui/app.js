/* Bigspy AI Voice Studio – UI logic (vanilla JS, talks to Python via window.pywebview.api) */
const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const uid = () => Math.random().toString(36).slice(2, 10);
const debounce = (fn, ms) => { let t; return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); }; };
const fmtTime = (s) => { s = Math.max(0, Math.round(s || 0)); return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`; };
const fmtDur = (s) => (s < 60 ? `${Math.round(s)} giây` : `${Math.floor(s / 60)} phút ${Math.round(s % 60)} giây`);
const store = {
  get(k, d) { try { const v = localStorage.getItem(k); return v ? JSON.parse(v) : d; } catch { return d; } },
  set(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch {} },
};

const CHARS_PER_SEC = 15;   // rough Vietnamese speaking rate
const CPU_RTF = 0.6;        // generation time / audio time on a typical CPU

const SAMPLES_EN = {
  news: { name: "Morning news", text: "Good morning and welcome to today's news.\nThe economy continued to recover in the third quarter, with many positive signs.\nAgricultural exports grew strongly, led by coffee and fresh fruit." },
  story: { name: "Bedtime story", text: "That night, the rain fell softly on the roof of the old house.\nGrandma sat by the fire and slowly told me about the old days [sigh].\nThere was once a little girl who waited by the river every day for her father to come home." },
  ads: { name: "30-second ad", text: "Are you ready for an amazing summer?\nGet up to fifty percent off everything, this weekend only!\nOrder today [chuckle], while stocks last!" },
};
const SAMPLES = {
  news: { name: "Bản tin sáng", text: "Chào mừng quý vị đến với bản tin sáng nay.\nTheo Tổng cục Thống kê, kinh tế quý ba tiếp tục đà phục hồi với nhiều tín hiệu tích cực.\nXuất khẩu nông sản tăng mạnh, trong đó cà phê và trái cây là hai mặt hàng dẫn đầu." },
  story: { name: "Chuyện kể đêm khuya", text: "Đêm ấy, mưa rơi rả rích trên mái hiên ngôi nhà cũ.\nBà ngồi bên bếp lửa, chậm rãi kể cho tôi nghe về những ngày xưa [thở dài].\nỞ nơi ấy, có một cô gái nhỏ ngày ngày ra bến sông đợi người cha trở về." },
  ads: { name: "Quảng cáo 30 giây", text: "Bạn đã sẵn sàng cho một mùa hè bùng nổ chưa?\nSiêu ưu đãi giảm đến năm mươi phần trăm cho toàn bộ sản phẩm, chỉ trong ba ngày cuối tuần này!\nNhanh tay đặt hàng ngay hôm nay [cười], số lượng có hạn!" },
};

const S = {
  settings: {},
  voices: [],
  voiceId: null,
  blocks: [],
  job: null,
  result: null,          // last full render {file, url, srt, duration}
  focus: { id: null, pos: 0 },
  filters: { tab: "all", gender: "", region: "", q: "" },
  samplePath: null,
};

/* ================= bridge ================= */
async function call(name, ...args) {
  const r = await window.pywebview.api[name](...args);
  if (!r || !r.ok) throw new Error((r && r.error) || "Lỗi không xác định");
  return r;
}
function toast(msg, err = false, action = null) {
  const t = document.createElement("div");
  t.className = "toast" + (err ? " err" : "");
  t.innerHTML = icon(err ? "alert" : "check") + `<span>${esc(err ? friendly(msg) : msg)}</span>` +
    (action ? `<button class="link toast-act">${esc(action.label)}</button>` : "");
  if (action) $(".toast-act", t).onclick = () => { action.fn(); t.remove(); };
  $("#toasts").appendChild(t);
  setTimeout(() => t.remove(), err ? 7000 : action ? 6000 : 3500);
}
function confirmBox(title, text, okLabel = "Đồng ý") {
  return new Promise((resolve) => {
    $("#modal-title").textContent = title;
    $("#modal-text").textContent = text;
    $("#modal-ok").textContent = okLabel;
    $("#modal").classList.remove("hidden");
    const done = (v) => { $("#modal").classList.add("hidden"); $("#modal-ok").onclick = $("#modal-cancel").onclick = null; resolve(v); };
    $("#modal-ok").onclick = () => done(true);
    $("#modal-cancel").onclick = () => done(false);
  });
}

function choiceBox(title, text, options) {
  return new Promise((resolve) => {
    const m = $("#modal"), row = $(".row.end", m), saved = row.innerHTML;
    $("#modal-title").textContent = title;
    $("#modal-text").textContent = text;
    row.innerHTML = `<button class="btn ghost" data-v="">Huỷ</button>` +
      options.map((o, i) => `<button class="btn ${i === 0 ? "primary" : "ghost"}" data-v="${esc(o.v)}">${esc(o.label)}</button>`).join("");
    m.classList.remove("hidden");
    $$("button", row).forEach((b) => (b.onclick = () => { m.classList.add("hidden"); row.innerHTML = saved; resolve(b.dataset.v || null); }));
  });
}
/* Friendly Vietnamese messages for common technical errors (details stay in the log). */
function friendly(msg) {
  const m = String(msg || "");
  if (/No space left|ENOSPC|errno 28|disk full/i.test(m)) return "Ổ đĩa đã đầy. Hãy giải phóng dung lượng rồi thử lại.";
  if (/ConnectionError|Max retries|getaddrinfo|10054|10060|timed out|Failed to establish/i.test(m)) return "Không kết nối được mạng. Lần đầu dùng app cần mạng để tải giọng đọc; các lần sau dùng được khi mất mạng.";
  if (/LocalEntryNotFound|offline mode/i.test(m)) return "Chưa tải xong giọng đọc. Hãy kết nối mạng và mở lại app.";
  if (/Invalid data|could not open|Error opening|Format not recognised|soundfile|decode/i.test(m)) return "Không đọc được file âm thanh này. Hãy thử file WAV hoặc MP3 khác.";
  if (/Permission denied|errno 13/i.test(m)) return "Không có quyền ghi vào thư mục này. Hãy chọn thư mục khác.";
  if (/ffmpeg/i.test(m)) return "Lỗi khi xử lý âm thanh. Hãy thử lại; nếu vẫn lỗi, gửi file log trong Cài đặt.";
  return m;
}

/* ================= navigation ================= */
function go(view) {
  $$(".nav").forEach((n) => n.classList.toggle("active", n.dataset.view === view));
  $$(".view").forEach((v) => v.classList.toggle("hidden", v.id !== "view-" + view));
  if (view === "voices") renderVoiceGrid();
  if (view === "history") loadHistory();
  if (view === "settings") loadSettingsPage();
  store.set("view", view);
}
$$(".nav").forEach((n) => n.addEventListener("click", () => go(n.dataset.view)));

/* ================= voices ================= */
function hue(str) { let h = 0; for (const c of str) h = (h * 31 + c.codePointAt(0)) % 360; return h; }
const voiceImages = {};   // cloned voice name -> custom picture url
function avatar(v, cls = "") {
  const img = v.kind === "cloned" && voiceImages[v.id];
  const seed = (S.settings.avatar_seed || {})[v.id] || 0;
  const inner = img ? `<img src="${esc(img)}" alt="">` : portraitSVG(v, seed);
  return `<div class="avatar ${cls}">${inner}</div>`;
}
async function loadVoiceImages() {
  try { const { images } = await call("voice_images"); Object.assign(voiceImages, images); } catch {}
}
function voiceTags(v) {
  const t = [];
  if (v.featured) t.push(`<span class="tag star">${icon("star", "inline")} Nổi bật</span>`);
  if (v.kind === "cloned") t.push(`<span class="tag">Giọng của tôi</span>`);
  if (v.gender) t.push(`<span class="tag">${esc(v.gender)}</span>`);
  if (v.region) t.push(`<span class="tag">Miền ${esc(v.region)}</span>`);
  return t.join("");
}
const currentVoice = () => S.voices.find((v) => v.id === S.voiceId);
function renderCurrentVoice() {
  const v = currentVoice();
  $("#current-voice").innerHTML = v
    ? `<div class="vc-top">${avatar(v, "lg")}<div class="grow"><div class="v-name ellipsis">${esc(v.name)}</div><div class="tags">${voiceTags(v)}</div></div>
       <button class="play-btn" id="cur-preview" title="Nghe thử">${icon("play")}</button></div>
       <p class="v-desc">${esc(voiceDescription(v))}</p>`
    : `<span class="muted">Đang tải giọng đọc…</span>`;
  const b = $("#cur-preview");
  if (b) b.onclick = () => previewVoice(v.id, b);
}
async function loadVoices() {
  const { voices } = await call("list_voices");
  S.voices = voices;
  if (!S.voices.some((v) => v.id === S.voiceId)) S.voiceId = (S.voices.find((v) => v.kind === "preset") || S.voices[0] || {}).id || null;
  renderCurrentVoice();
  if (!$("#view-voices").classList.contains("hidden")) renderVoiceGrid();
}
function selectVoice(id) {
  if (id === S.voiceId) return;
  S.voiceId = id;
  call("save_settings", { voice: id });
  renderCurrentVoice();
  $$(".vcard").forEach((c) => c.classList.toggle("sel", c.dataset.id === id));
  S.result = null;
  refreshBlockStatus();
  toast(`Đã chọn giọng ${currentVoice()?.name || id}`);
}
function renderVoiceGrid() {
  const f = S.filters, favs = S.settings.favorites || [];
  const q = f.q.trim().toLowerCase();
  const list = S.voices.filter((v) =>
    (f.tab !== "fav" || favs.includes(v.id)) &&
    (f.tab !== "mine" || v.kind === "cloned") &&
    (!f.gender || v.gender === f.gender) &&
    (!f.region || v.region === f.region) &&
    (!q || (v.name + " " + v.style + " " + v.label).toLowerCase().includes(q)));
  const grid = $("#voice-grid");
  if (!list.length) {
    grid.innerHTML = `<div class="empty-note">${f.tab === "mine" ? "Bạn chưa có giọng clone nào. Vào mục <b>Clone giọng</b> để tạo." : "Không có giọng nào khớp bộ lọc."}</div>`;
    return;
  }
  grid.innerHTML = list.map((v, i) => `
    <div class="vcard ${v.id === S.voiceId ? "sel" : ""}" data-id="${esc(v.id)}" style="animation-delay:${Math.min(i, 20) * 18}ms" tabindex="0">
      <div class="vcard-top">${avatar(v, "xl")}<div class="grow"><div class="vcard-name ellipsis">${esc(v.name)}</div>
        <div class="vcard-style">${esc(v.style ? "Phong cách " + v.style : v.kind === "cloned" ? "Giọng của tôi" : "")}</div>
        <div class="tags">${voiceTags(v)}</div></div></div>
      <p class="vcard-desc">${esc(voiceDescription(v))}</p>
      ${voicePurposes(v).length ? `<div class="purposes">${voicePurposes(v).map((p) => `<span>${esc(p)}</span>`).join("")}</div>` : ""}
      <div class="vcard-bottom">
        <button class="play-btn" title="Nghe thử">${icon("play")}</button>
        <div class="mini-wave">${Array.from({ length: 22 }, (_, k) => `<span style="height:${20 + ((hue(v.name + k) % 80))}%;animation-delay:${(k % 7) * 90}ms"></span>`).join("")}</div>
        ${v.kind === "cloned" ? `<button class="fav pic-voice" title="Đổi hình đại diện">${icon("image")}</button><button class="fav del-voice" title="Xoá giọng">${icon("trash")}</button>` : ""}
        <button class="fav ${favs.includes(v.id) ? "on" : ""}" data-fav title="Yêu thích">${icon("heart")}</button>
      </div>
    </div>`).join("");
  $$(".vcard", grid).forEach((c) => {
    const id = c.dataset.id;
    c.addEventListener("click", () => selectVoice(id));
    c.addEventListener("keydown", (e) => { if (e.key === "Enter") selectVoice(id); });
    $(".play-btn", c).addEventListener("click", (e) => { e.stopPropagation(); previewVoice(id, e.currentTarget, c); });
    $("[data-fav]", c).addEventListener("click", (e) => { e.stopPropagation(); toggleFav(id, e.currentTarget); });
    const pic = $(".pic-voice", c);
    if (pic) pic.addEventListener("click", (e) => { e.stopPropagation(); changeVoicePicture(id); });
    const del = $(".del-voice", c);
    if (del) del.addEventListener("click", async (e) => {
      e.stopPropagation();
      if (!(await confirmBox("Xoá giọng?", `Giọng "${id}" và file mẫu của nó sẽ bị xoá khỏi máy.`, "Xoá"))) return;
      try { await call("remove_voice", id); await loadVoices(); toast("Đã xoá giọng"); } catch (er) { toast(er.message, true); }
    });
  });
}
async function changeVoicePicture(id) {
  const choice = await choiceBox("Hình đại diện cho giọng", `Chọn hình cho "${id}".`, [
    { v: "next", label: "Đổi kiểu hình vẽ" }, { v: "file", label: "Chọn ảnh từ máy…" }, { v: "reset", label: "Về mặc định" }]);
  try {
    if (choice === "next") {
      const seeds = { ...(S.settings.avatar_seed || {}) };
      seeds[id] = (seeds[id] || 0) + 1;
      S.settings.avatar_seed = seeds;
      delete voiceImages[id];
      await call("save_settings", { avatar_seed: seeds });
    } else if (choice === "file") {
      const { path } = await call("pick_file", "image");
      if (!path) return;
      const { url } = await call("set_voice_image", id, path);
      voiceImages[id] = url;
    } else if (choice === "reset") {
      const seeds = { ...(S.settings.avatar_seed || {}) }; delete seeds[id];
      const imgs = { ...(S.settings.voice_images || {}) }; delete imgs[id];
      S.settings.avatar_seed = seeds; S.settings.voice_images = imgs; delete voiceImages[id];
      await call("save_settings", { avatar_seed: seeds, voice_images: imgs });
    } else return;
    renderVoiceGrid(); renderCurrentVoice();
  } catch (e) { toast(e.message, true); }
}
async function toggleFav(id, btn) {
  const favs = new Set(S.settings.favorites || []);
  favs.has(id) ? favs.delete(id) : favs.add(id);
  S.settings.favorites = [...favs];
  btn.classList.toggle("on", favs.has(id));
  await call("save_settings", { favorites: S.settings.favorites });
  if (S.filters.tab === "fav") renderVoiceGrid();
}
const previewAudio = new Audio();
let previewBtn = null;
function resetPreviewUI() {
  if (previewBtn) { previewBtn.classList.remove("playing", "loading"); previewBtn.innerHTML = icon("play"); previewBtn.closest(".vcard")?.classList.remove("playing"); }
  previewBtn = null;
}
previewAudio.addEventListener("ended", resetPreviewUI);
async function previewVoice(id, btn, card) {
  if (previewBtn === btn && !previewAudio.paused) { previewAudio.pause(); return resetPreviewUI(); }
  previewAudio.pause(); resetPreviewUI();
  previewBtn = btn;
  btn.classList.add("loading");
  try {
    const { url } = await call("preview_voice", id);
    if (previewBtn !== btn) return;
    btn.classList.remove("loading"); btn.classList.add("playing"); btn.innerHTML = icon("pause");
    card?.classList.add("playing");
    audio.pause();
    previewAudio.src = url; await previewAudio.play();
  } catch (e) { resetPreviewUI(); toast(e.message, true); }
}
$$("#f-tab .chip, #f-gender .chip, #f-region .chip").forEach((c) => c.addEventListener("click", () => {
  const group = c.parentElement.id.slice(2);
  $$(".chip", c.parentElement).forEach((x) => x.classList.toggle("active", x === c));
  S.filters[group] = c.dataset.v;
  renderVoiceGrid();
}));
$("#voice-search").addEventListener("input", (e) => { S.filters.q = e.target.value; renderVoiceGrid(); });
$("#btn-change-voice").addEventListener("click", () => go("voices"));

/* ================= blocks editor ================= */
const blocksEl = $("#blocks");
function newBlock(text = "") { return { id: uid(), text, state: "idle", url: null }; }
function draftData() { return { name: $("#project-name").value, blocks: S.blocks.map((b) => ({ id: b.id, text: b.text })) }; }
function saveDraft() { const d = draftData(); call("save_draft", d).catch(() => store.set("draft", d)); }
const saveDraftSoon = debounce(saveDraft, 500);

/* ---- undo for block-level actions (text inside a block uses the browser's own Ctrl+Z) ---- */
const undoStack = [];
function snapshot() {
  undoStack.push(JSON.stringify({ name: $("#project-name").value, blocks: S.blocks.map((b) => ({ id: b.id, text: b.text })) }));
  if (undoStack.length > 20) undoStack.shift();
}
function undo() {
  const s = undoStack.pop();
  if (!s) return toast("Không còn thao tác để hoàn tác");
  const d = JSON.parse(s);
  $("#project-name").value = d.name;
  S.blocks = d.blocks.map((b) => ({ ...newBlock(b.text), id: b.id }));
  S.result = null;
  renderBlocks(); saveDraft(); refreshBlockStatus();
  toast("Đã hoàn tác");
}

function autosize(ta) { ta.style.height = "auto"; ta.style.height = ta.scrollHeight + "px"; }
window.addEventListener("resize", debounce(() => $$(".block textarea").forEach(autosize), 120));
function renderBlocks(focusId, pos) {
  const hasText = S.blocks.some((b) => b.text.trim());
  $("#empty").classList.toggle("hidden", hasText || S.blocks.length > 1 || (S.blocks.length === 1 && document.activeElement?.tagName === "TEXTAREA"));
  blocksEl.classList.toggle("hidden", !$("#empty").classList.contains("hidden"));
  blocksEl.innerHTML = "";
  S.blocks.forEach((b, i) => {
    const el = document.createElement("div");
    el.className = "block";
    el.dataset.id = b.id;
    el.dataset.state = b.state;
    el.innerHTML = `
      <div class="b-idx"><span class="b-num">${i + 1}</span><span class="b-dot" title="${stateLabel(b.state)}"></span></div>
      <textarea rows="1" placeholder="${i === 0 ? "Nhập hoặc dán văn bản tại đây…" : "Đoạn tiếp theo…"}" spellcheck="false"></textarea>
      <div class="b-actions">
        <button class="icon-btn" data-act="play" title="Nghe đoạn này" ${b.url ? "" : "disabled"}>${icon("play")}</button>
        <button class="icon-btn" data-act="take" title="Tạo lại đoạn này (bản khác)" ${b.text.trim() ? "" : "disabled"}>${icon("dice")}</button>
        <button class="icon-btn" data-act="takes" title="Chọn bản đọc ưng nhất" ${b.url ? "" : "disabled"}>${icon("layers")}</button>
        <button class="icon-btn" data-act="del" title="Xoá đoạn">${icon("x")}</button>
      </div>`;
    const ta = $("textarea", el);
    ta.value = b.text;
    ta.addEventListener("input", () => onBlockInput(b, ta, el));
    ta.addEventListener("focus", () => { S.focus.id = b.id; });
    ta.addEventListener("keyup", () => { S.focus.pos = ta.selectionStart; });
    ta.addEventListener("click", () => { S.focus.pos = ta.selectionStart; });
    ta.addEventListener("keydown", (e) => onBlockKey(e, b, ta));
    ta.addEventListener("paste", (e) => onBlockPaste(e, b, ta));
    $("[data-act=play]", el).onclick = () => playBlock(b);
    $("[data-act=take]", el).onclick = () => generate({ only: [b.id], force: b.state === "done" ? [b.id] : [] });
    $("[data-act=del]", el).onclick = () => removeBlock(b.id);
    $("[data-act=takes]", el).onclick = (e) => showTakes(b, e.currentTarget);
    blocksEl.appendChild(el);
    requestAnimationFrame(() => autosize(ta));
  });
  const add = document.createElement("button");
  add.className = "add-block";
  add.innerHTML = icon("plus") + "Thêm đoạn";
  add.onclick = () => { const nb = newBlock(); S.blocks.push(nb); renderBlocks(nb.id, 0); };
  blocksEl.appendChild(add);
  if (focusId) {
    const ta = $(`.block[data-id="${focusId}"] textarea`);
    if (ta) { ta.focus(); ta.setSelectionRange(pos ?? ta.value.length, pos ?? ta.value.length); }
  }
  updateMeta();
}
function stateLabel(s) { return { idle: "Chưa tạo giọng", working: "Đang tạo…", done: "Đã có giọng", error: "Lỗi" }[s] || ""; }
function setBlockState(id, state, url) {
  const b = S.blocks.find((x) => x.id === id);
  if (!b) return;
  b.state = state;
  if (url !== undefined) b.url = url;
  const el = $(`.block[data-id="${id}"]`);
  if (el) {
    el.dataset.state = state;
    $(".b-dot", el).title = stateLabel(state);
    $("[data-act=play]", el).disabled = !b.url;
    $("[data-act=takes]", el).disabled = !b.url;
  }
}
async function showTakes(b, btn) {
  const pop = $("#takes-pop");
  try {
    const blk = { id: b.id, text: b.text, voice: S.voiceId };
    const { items } = await call("takes", blk, genSettings());
    if (items.length < 2) { toast("Đoạn này mới có một bản. Bấm nút xúc xắc để tạo thêm bản khác."); return; }
    pop.innerHTML = `<b>Các bản đọc của đoạn ${S.blocks.indexOf(b) + 1}</b>` + items.map((t, i) => `
      <div class="take ${t.current ? "cur" : ""}">
        <button class="play-btn" data-i="${i}" title="Nghe">${icon("play")}</button>
        <span class="grow">Bản ${i + 1}${t.current ? " · đang dùng" : ""}</span>
        ${t.current ? icon("check") : `<button class="btn ghost sm" data-use="${i}">Dùng bản này</button>`}
      </div>`).join("");
    const r = btn.getBoundingClientRect();
    pop.style.top = Math.min(window.innerHeight - 60 - items.length * 48, r.bottom + 6) + "px";
    pop.style.left = Math.max(12, r.right - 280) + "px";
    pop.classList.remove("hidden");
    $$("[data-i]", pop).forEach((x) => (x.onclick = () => { previewAudio.pause(); audio.pause(); previewAudio.src = items[+x.dataset.i].url; previewAudio.play(); }));
    $$("[data-use]", pop).forEach((x) => (x.onclick = async () => {
      const r2 = await call("use_take", blk, genSettings(), items[+x.dataset.use].file);
      const cur = r2.items.find((t) => t.current);
      setBlockState(b.id, "done", cur?.url || b.url);
      S.result = null; pop.classList.add("hidden");
      toast("Đã đổi sang bản đọc bạn chọn");
      rerenderAll();
    }));
  } catch (e) { toast(e.message, true); }
}
document.addEventListener("mousedown", (e) => { const p = $("#takes-pop"); if (!p.classList.contains("hidden") && !p.contains(e.target) && !e.target.closest("[data-act=takes]")) p.classList.add("hidden"); });
function onBlockInput(b, ta, el) {
  b.text = ta.value;
  autosize(ta);
  if (b.state !== "idle") setBlockState(b.id, "idle", null);
  S.result = null;
  updateMeta();
  saveDraftSoon();
  refreshBlockStatusSoon();
  $("[data-act=take]", el).disabled = !b.text.trim();
}
function onBlockKey(e, b, ta) {
  const i = S.blocks.indexOf(b);
  if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); generate(); return; }
  if (e.key === "Backspace" && ta.selectionStart === 0 && ta.selectionEnd === 0 && i > 0) {
    e.preventDefault();
    snapshot();
    const prev = S.blocks[i - 1];
    const pos = prev.text.length;
    prev.text += (prev.text && b.text ? " " : "") + b.text;
    prev.state = "idle"; prev.url = null;
    S.blocks.splice(i, 1);
    renderBlocks(prev.id, pos); saveDraftSoon(); refreshBlockStatusSoon();
  }
  if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); splitAt(b, ta.selectionStart); }
}
function onBlockPaste(e, b, ta) {
  const text = (e.clipboardData || window.clipboardData).getData("text");
  if (!/\n/.test(text)) return;
  e.preventDefault();
  const before = ta.value.slice(0, ta.selectionStart), after = ta.value.slice(ta.selectionEnd);
  const parts = text.split(/\r?\n/).map((s) => s.trim()).filter(Boolean);
  if (!parts.length) return;
  snapshot();
  const i = S.blocks.indexOf(b);
  b.text = (before + parts[0]).trim(); b.state = "idle"; b.url = null;
  const extra = parts.slice(1).map((t) => newBlock(t));
  if (extra.length) extra[extra.length - 1].text += after; else b.text += after;
  S.blocks.splice(i + 1, 0, ...extra);
  const last = extra[extra.length - 1] || b;
  renderBlocks(last.id); saveDraftSoon(); refreshBlockStatusSoon();
}
function splitAt(b, pos) {
  snapshot();
  const i = S.blocks.indexOf(b);
  const nb = newBlock(b.text.slice(pos).trim());
  b.text = b.text.slice(0, pos).trim();
  b.state = "idle"; b.url = null;
  S.blocks.splice(i + 1, 0, nb);
  renderBlocks(nb.id, 0); saveDraftSoon(); refreshBlockStatusSoon();
}
function removeBlock(id) {
  const had = S.blocks.find((b) => b.id === id);
  if (had && had.text.trim()) { snapshot(); toast("Đã xoá đoạn", false, { label: "Hoàn tác", fn: undo }); }
  S.blocks = S.blocks.filter((b) => b.id !== id);
  if (!S.blocks.length) S.blocks = [newBlock()];
  S.result = null;
  renderBlocks(); saveDraftSoon();
}
function setBlocksFromTexts(texts, name) {
  if (S.blocks.some((b) => b.text.trim())) snapshot();
  S.blocks = (texts.length ? texts : [""]).map((t) => newBlock(t));
  if (name) $("#project-name").value = name;
  S.result = null;
  renderBlocks(); saveDraft(); refreshBlockStatus();
}
const TAG_EN = { "[cười]": "[chuckle]", "[thở dài]": "[sigh]", "[hắng giọng]": "[clear throat]" };
const untitled = () => (I18N.lang === "en" ? "Untitled project" : "Dự án chưa đặt tên");
function focusedBlock() { return S.blocks.find((b) => b.id === S.focus.id) || S.blocks[S.blocks.length - 1]; }
$$(".tool[data-tag]").forEach((t) => t.addEventListener("click", () => {
  const b = focusedBlock(); if (!b) return;
  const ta = $(`.block[data-id="${b.id}"] textarea`);
  const pos = ta && document.activeElement === ta ? ta.selectionStart : (S.focus.id === b.id ? S.focus.pos : b.text.length);
  const tag = I18N.lang === "en" ? (TAG_EN[t.dataset.tag] || t.dataset.tag) : t.dataset.tag;  // engine reads both
  const pre = b.text.slice(0, pos), post = b.text.slice(pos);
  const ins = (pre && !/\s$/.test(pre) ? " " : "") + tag + (post && !/^\s/.test(post) ? " " : "");
  snapshot();
  b.text = pre + ins + post; b.state = "idle"; b.url = null; S.result = null;
  renderBlocks(b.id, pos + ins.length); saveDraftSoon(); refreshBlockStatusSoon();
}));
$("#btn-split").addEventListener("click", () => { const b = focusedBlock(); if (b) splitAt(b, S.focus.id === b.id ? S.focus.pos : b.text.length); });
$("#btn-clear").addEventListener("click", async () => {
  if (!(await confirmBox("Xoá toàn bộ văn bản?", "Các đoạn văn bản trong dự án này sẽ bị xoá (có thể hoàn tác bằng Ctrl+Z). File đã tạo vẫn còn trong Lịch sử.", "Xoá hết"))) return;
  setBlocksFromTexts([], untitled());
  toast("Đã xoá hết", false, { label: "Hoàn tác", fn: undo });
});
$("#btn-import").addEventListener("click", async () => {
  try {
    const r = await call("import_text");
    if (!r.blocks) return;
    if (!r.blocks.length) return toast("File không có nội dung chữ", true);
    setBlocksFromTexts(r.blocks, r.name.replace(/\.[^.]+$/, ""));
    toast(`Đã nhập ${r.blocks.length} đoạn từ ${r.name}`);
  } catch (e) { toast(e.message, true); }
});
$$(".sample").forEach((s) => s.addEventListener("click", () => {
  const smp = (I18N.lang === "en" ? SAMPLES_EN : SAMPLES)[s.dataset.sample];
  setBlocksFromTexts(smp.text.split("\n"), smp.name);
}));
$("#btn-start-blank").addEventListener("click", () => {
  S.blocks = [newBlock()];
  $("#empty").classList.add("hidden"); blocksEl.classList.remove("hidden");
  renderBlocks(S.blocks[0].id, 0);
});
$("#project-name").addEventListener("input", saveDraftSoon);

const allDone = () => S.blocks.some((b) => b.text.trim()) && S.blocks.every((b) => !b.text.trim() || b.state === "done");
function syncExportButtons() { $("#pl-download").disabled = $("#pl-srt").disabled = !(S.result || allDone()); }
function updateMeta() {
  syncExportButtons();
  const chars = S.blocks.reduce((n, b) => n + b.text.trim().length, 0);
  const pending = S.blocks.filter((b) => b.state !== "done").reduce((n, b) => n + b.text.trim().length, 0);
  const speed = +S.settings.speed || 1;
  $("#meta-chars").textContent = `${chars.toLocaleString(I18N.locale)} ký tự`;
  $("#meta-dur").textContent = `≈ ${fmtDur(chars / CHARS_PER_SEC / speed)}`;
  const rtf = +S.settings.rtf || CPU_RTF;  // measured on this computer after the first generations
  $("#meta-wait").textContent = pending ? `chờ tạo ≈ ${fmtDur(Math.max(3, (pending / CHARS_PER_SEC) * rtf))}` : chars ? "đã sẵn sàng" : "—";
}

/* ---- which blocks already have audio (cache) ---- */
function payloadBlocks() { return S.blocks.filter((b) => b.text.trim()).map((b) => ({ id: b.id, text: b.text, voice: S.voiceId })); }
function genSettings() { const s = S.settings; return { temperature: s.temperature, silence: s.silence, speed: s.speed, pitch: s.pitch, volume: s.volume, format: s.format, normalize: s.normalize }; }
async function refreshBlockStatus() {
  if (!S.voiceId || S.job) return;
  try {
    const { items } = await call("block_status", payloadBlocks(), genSettings());
    items.forEach((it) => { const b = S.blocks.find((x) => x.id === it.id); if (b && b.state !== "working") setBlockState(it.id, it.ready ? "done" : "idle", it.url); });
    updateMeta();
  } catch {}
}
const refreshBlockStatusSoon = debounce(refreshBlockStatus, 600);

/* ================= generation ================= */
async function generate(opts = {}) {
  if (S.job) return;
  const blocks = payloadBlocks();
  if (!blocks.length) return toast("Hãy nhập văn bản trước", true);
  if (!S.voiceId) return toast("Giọng đọc chưa sẵn sàng", true);
  try {
    const { job } = await call("generate", blocks, genSettings(), opts.only || null, opts.force || null);
    S.job = { id: job, autoplayed: false, single: !!opts.only, total: blocks.length };
    S.chain = null;  // blocks to play back-to-back while the rest is still being generated
    $("#btn-generate").classList.add("hidden");
    $("#btn-stop").classList.remove("hidden");
    $("#job-bar").classList.remove("hidden");
    $("#job-bar i").style.width = "2%";
    (opts.only || blocks.map((b) => b.id)).forEach((id) => { const b = S.blocks.find((x) => x.id === id); if (b && b.state !== "done") setBlockState(id, "idle"); });
  } catch (e) { toast(e.message, true); }
}
function endJob() {
  S.job = null;
  $("#btn-generate").classList.remove("hidden");
  $("#btn-stop").classList.add("hidden");
  setTimeout(() => $("#job-bar").classList.add("hidden"), 600);
  updateMeta();
}
$("#btn-generate").addEventListener("click", () => generate());
$("#btn-stop").addEventListener("click", () => { if (S.job) call("cancel", S.job.id); $("#btn-stop").disabled = true; setTimeout(() => ($("#btn-stop").disabled = false), 800); });

window.onEngineEvent = ({ event, data }) => {
  if (event === "model") {
    if (data.note === "download") $("#welcome-text").textContent = "Đang tải giọng đọc lần đầu (khoảng 600 MB). Việc này chỉ diễn ra một lần…";
    return onModel(data.status, data.error);
  }
  if (event === "update") return ($("#upd-progress i").style.width = Math.round(data.progress * 100) + "%");
  if (!S.job || data.job !== S.job.id) return;
  if (event === "block") {
    setBlockState(data.id, data.state, data.url);
    if (data.state === "done") {
      if (!data.cached && data.seconds && data.dur) {  // learn this computer's speed
        const r = data.seconds / data.dur;
        S.settings.rtf = S.settings.rtf ? S.settings.rtf * 0.7 + r * 0.3 : r;
        call("save_settings", { rtf: +S.settings.rtf.toFixed(3) });
      }
      updateMeta();
      const b = S.blocks.find((x) => x.id === data.id);
      if (b && S.chain && S.chain.active) {  // listening already: queue it to play next, seamlessly
        S.chain.queue.push(b.id);
        if (audio.ended) audio.dispatchEvent(new Event("ended"));
      } else if (!S.job.autoplayed && b && !data.cached) {  // first audio as soon as possible
        S.job.autoplayed = true;
        if (audio.paused) { S.chain = { active: true, queue: [] }; playBlock(b, true); }
      }
    }
  } else if (event === "job") {
    if (data.total) $("#job-bar i").style.width = Math.max(2, (data.done / data.total) * 100) + "%";
    if (data.state === "done") {
      const autoplayed = S.job.autoplayed;
      endJob();
      if (data.result) {
        S.result = data.result;
        const full = { url: data.result.url, title: $("#project-name").value, sub: `${currentVoice()?.name || ""} · ${fmtTime(data.result.duration)}` };
        // Still listening paragraph by paragraph: don't cut in; load the full piece when they finish.
        if (S.chain && S.chain.active && (!audio.paused || S.chain.queue.length)) S.chain.then = full;
        else { S.chain = null; loadPlayer({ ...full, autoplay: audio.paused && !autoplayed }); }
        toast("Đã tạo xong giọng nói");
        refreshStats();
      }
    } else if (data.state === "cancelled") { endJob(); S.blocks.forEach((b) => b.state === "working" && setBlockState(b.id, "idle")); toast("Đã dừng"); }
    else if (data.state === "error") { endJob(); S.blocks.forEach((b) => b.state === "working" && setBlockState(b.id, "error")); toast("Lỗi khi tạo giọng: " + data.error, true); }
  }
};

/* ================= settings panel ================= */
const DEFAULTS = { speed: 1, pitch: 0, volume: 1, temperature: 0.8, silence: 0.15, format: "mp3", normalize: true };
function fmtVal(kind, v) {
  v = +v;
  return { x: `${v.toFixed(2).replace(/\.?0+$/, "")}×`, st: `${v > 0 ? "+" : ""}${v}`, pct: `${Math.round(((v - 0.4) / 0.7) * 100)}%`, s: `${v.toFixed(2)} giây`, vol: `${Math.round(v * 100)}%` }[kind];
}
function paintSlider(el) {
  const inp = $("input", el), min = +el.dataset.min, max = +el.dataset.max;
  inp.style.setProperty("--p", `${((inp.value - min) / (max - min)) * 100}%`);
  $("output", el).textContent = fmtVal(el.dataset.fmt, inp.value);
}
function applySettingsToUI() {
  $$(".slider").forEach((el) => {
    const inp = $("input", el);
    inp.min = el.dataset.min; inp.max = el.dataset.max; inp.step = el.dataset.step;
    inp.value = S.settings[el.dataset.key];
    paintSlider(el);
  });
  $$("#fmt-seg button").forEach((b) => b.classList.toggle("on", b.dataset.fmt === S.settings.format));
  $("#normalize").checked = !!S.settings.normalize;
}
const persistSettings = debounce(() => call("save_settings", genSettings()), 300);
const rerender = debounce(async () => {
  if (S.job || !allDone()) return;
  if (!S.result && audio.paused) return;  // nothing loaded in the player yet: export will apply settings anyway
  try {
    const keep = audio.duration ? audio.currentTime / audio.duration : 0, wasPlaying = !audio.paused;
    const { result } = await call("render", payloadBlocks(), genSettings(), false);
    S.result = result;
    await loadPlayer({ url: result.url, title: $("#project-name").value, sub: `${currentVoice()?.name || ""} · ${fmtTime(result.duration)}`, autoplay: wasPlaying, seek: keep });
  } catch (e) { toast(e.message, true); }
}, 350);
/* Re-join the whole piece from cached blocks (e.g. after picking another take). No model call. */
async function rerenderAll() {
  if (S.job || !S.blocks.some((b) => b.text.trim()) || S.blocks.some((b) => b.text.trim() && b.state !== "done")) return;
  try {
    const { result } = await call("render", payloadBlocks(), genSettings(), false);
    S.result = result;
    await loadPlayer({ url: result.url, title: $("#project-name").value, sub: `${currentVoice()?.name || ""} · ${fmtTime(result.duration)}` });
  } catch (e) { toast(e.message, true); }
}
$$(".slider").forEach((el) => {
  $("input", el).addEventListener("input", (e) => {
    S.settings[el.dataset.key] = +e.target.value;
    paintSlider(el);
    persistSettings();
    updateMeta();
    if (el.dataset.regen) { S.result = null; $("#regen-hint").classList.add("warn-on"); refreshBlockStatusSoon(); }
    else rerender();
  });
});
$$("#fmt-seg button").forEach((b) => b.addEventListener("click", () => {
  S.settings.format = b.dataset.fmt; applySettingsToUI(); persistSettings();
}));
$("#normalize").addEventListener("change", (e) => { S.settings.normalize = e.target.checked; persistSettings(); rerender(); });
$("#btn-reset").addEventListener("click", () => {
  Object.assign(S.settings, DEFAULTS); applySettingsToUI(); persistSettings(); updateMeta(); refreshBlockStatusSoon(); rerender();
});

/* ================= player ================= */
const audio = $("#audio");
const canvas = $("#pl-canvas");
let peaks = [], playingBlockId = null;
const RATES = [1, 1.25, 1.5, 0.75];
async function loadPlayer({ url, title, sub, autoplay = false, seek = 0, blockId = null, chained = false }) {
  previewAudio.pause(); resetPreviewUI();
  if (!chained && S.chain) S.chain.active = false;  // the user picked something else: stop the auto sequence
  playingBlockId = blockId;
  $$(".block").forEach((el) => el.classList.toggle("playing", el.dataset.id === blockId));
  $("#pl-title").textContent = title || "Âm thanh";
  $("#pl-sub").textContent = sub || "";
  $("#pl-play").disabled = false;
  syncExportButtons();
  audio.src = url;
  // Changing src resets playbackRate to 1 in Chromium: re-apply the listening speed chosen by the user.
  const rate = +($("#pl-rate").dataset.rate || 1);
  audio.defaultPlaybackRate = rate;
  audio.playbackRate = rate;
  peaks = [];
  drawWave();
  computePeaks(url);
  await new Promise((r) => { audio.onloadedmetadata = r; setTimeout(r, 1500); });
  if (seek && audio.duration) audio.currentTime = seek * audio.duration;
  audio.playbackRate = rate;
  if (autoplay) audio.play().catch(() => {});
}
async function computePeaks(url) {
  try {
    const buf = await (await fetch(url)).arrayBuffer();
    const ctx = new (window.OfflineAudioContext || window.webkitOfflineAudioContext)(1, 2, 48000);
    const ab = await ctx.decodeAudioData(buf);
    const data = ab.getChannelData(0), n = 160, step = Math.floor(data.length / n) || 1;
    const p = [];
    for (let i = 0; i < n; i++) { let m = 0; for (let j = i * step; j < (i + 1) * step && j < data.length; j += 8) m = Math.max(m, Math.abs(data[j])); p.push(m); }
    const max = Math.max(...p, 0.01);
    if (audio.src === url) { peaks = p.map((v) => v / max); drawWave(); }
  } catch {}
}
function drawWave() {
  const dpr = window.devicePixelRatio || 1, w = canvas.clientWidth, h = canvas.clientHeight;
  if (!w) return;
  canvas.width = w * dpr; canvas.height = h * dpr;
  const g = canvas.getContext("2d");
  g.scale(dpr, dpr);
  const n = peaks.length || 80, bw = w / n, prog = audio.duration ? audio.currentTime / audio.duration : 0;
  const waveRest = getComputedStyle(document.documentElement).getPropertyValue("--line2").trim() || "#323a52";
  const grad = g.createLinearGradient(0, 0, w, 0);
  grad.addColorStop(0, "#7c5cff"); grad.addColorStop(1, "#22d3ee");
  for (let i = 0; i < n; i++) {
    const v = peaks.length ? Math.max(0.06, peaks[i]) : 0.08;
    const bh = v * (h - 6);
    g.fillStyle = i / n < prog ? grad : waveRest;
    const x = i * bw + bw * 0.2;
    g.beginPath();
    g.roundRect ? g.roundRect(x, (h - bh) / 2, Math.max(1.5, bw * 0.6), bh, 2) : g.rect(x, (h - bh) / 2, Math.max(1.5, bw * 0.6), bh);
    g.fill();
  }
}
function tick() {
  $("#pl-time").textContent = `${fmtTime(audio.currentTime)} / ${fmtTime(audio.duration)}`;
  drawWave();
  if (!audio.paused) requestAnimationFrame(tick);
}
audio.addEventListener("play", () => { $("#pl-play").innerHTML = icon("pause"); tick(); });
audio.addEventListener("pause", () => { $("#pl-play").innerHTML = icon("play"); tick(); });
audio.addEventListener("ended", () => {
  $$(".block.playing").forEach((el) => el.classList.remove("playing"));
  const c = S.chain;
  if (!c || !c.active) return;
  const next = c.queue.length && S.blocks.find((x) => x.id === c.queue.shift());
  if (next && next.url) return playBlock(next, true);
  if (c.then) { S.chain = null; loadPlayer({ ...c.then, autoplay: false }); }
  else if (!S.job) S.chain = null;  // nothing more coming
  // otherwise wait: the next "block done" event continues the sequence
});
audio.addEventListener("loadedmetadata", tick);
$("#pl-play").addEventListener("click", () => (audio.paused ? audio.play() : audio.pause()));
$(".pl-wave").addEventListener("click", (e) => {
  if (!audio.duration) return;
  const r = canvas.getBoundingClientRect();
  audio.currentTime = ((e.clientX - r.left) / r.width) * audio.duration;
  tick();
});
$("#pl-rate").addEventListener("click", (e) => {
  const cur = +(e.currentTarget.dataset.rate || 1);
  const next = RATES[(RATES.indexOf(cur) + 1) % RATES.length];
  e.currentTarget.dataset.rate = next; e.currentTarget.textContent = `${next}×`;
  audio.playbackRate = next;
});
window.addEventListener("resize", debounce(drawWave, 100));
function playBlock(b, chained = false) {
  if (!b.url) return;
  const i = S.blocks.indexOf(b) + 1;
  loadPlayer({ url: b.url, title: `Đoạn ${i}`, sub: b.text.slice(0, 60), autoplay: true, blockId: b.id, chained });
}
async function exportFile(kind) {
  if (S.blocks.some((b) => b.text.trim() && b.state !== "done")) return toast("Còn đoạn chưa tạo giọng. Bấm “Tạo giọng nói” trước.", true);
  try {
    const { result } = await call("render", payloadBlocks(), genSettings(), kind === "audio");
    const base = ($("#project-name").value.trim() || "Bigspy AI Voice").replace(/[\\/:*?"<>|]+/g, " ").slice(0, 80);
    const file = kind === "audio" ? result.file : result.srt;
    const r = await call("save_as", file, base + file.slice(file.lastIndexOf(".")));
    if (r.saved) toast("Đã lưu " + r.saved.split(/[\\/]/).pop());
    refreshStats();
  } catch (e) { toast(e.message, true); }
}
$("#pl-download").addEventListener("click", () => exportFile("audio"));
$("#pl-srt").addEventListener("click", () => exportFile("srt"));
$("#pl-folder").addEventListener("click", () => call("reveal", S.result?.file || null));

/* ================= clone ================= */
$("#dropzone").addEventListener("click", pickSample);
$("#dropzone").addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") pickSample(); });
async function pickSample() {
  try {
    const { path } = await call("pick_file", "audio");
    if (path) await useSample(path, path.split(/[\\/]/).pop());
  } catch (e) { toast(e.message, true); }
}
async function useSample(path, displayName) {
  try {
    S.samplePath = path;
    const { url } = await call("file_url", path);
    $("#sample-box").classList.remove("hidden");
    $("#sample-name").textContent = displayName;
    const a = $("#sample-audio");
    a.src = url;
    a.onloadedmetadata = () => {
      const d = a.duration;
      $("#sample-dur").textContent = `${d.toFixed(1)} giây`;
      const w = $("#sample-warn");
      w.classList.toggle("hidden", d >= 3 && d <= 30);
      w.textContent = d < 3 ? "File hơi ngắn: nên dùng đoạn ghi âm từ 3 giây trở lên." : "File dài: app chỉ dùng khoảng 8 giây đầu sau khi lọc.";
    };
    if (!$("#clone-name").value) $("#clone-name").value = $("#sample-name").textContent.replace(/\.[^.]+$/, "").slice(0, 40);
  } catch (e) { toast(e.message, true); }
}
$("#btn-clone").addEventListener("click", async () => {
  const name = $("#clone-name").value.trim();
  if (!S.samplePath) return toast("Hãy chọn file giọng mẫu", true);
  if (!name) return toast("Hãy đặt tên cho giọng", true);
  if (!$("#clone-consent").checked) return toast("Bạn cần xác nhận quyền sử dụng giọng nói", true);
  const btn = $("#btn-clone");
  btn.disabled = true; btn.innerHTML = icon("refresh") + "Đang phân tích giọng…";
  try {
    const r = await call("add_voice", name, S.samplePath, $("#clone-denoise").checked);
    S.voices = r.voices;
    S.voiceId = null; selectVoice(name);
    $("#clone-name").value = ""; $("#clone-consent").checked = false; S.samplePath = null;
    $("#sample-box").classList.add("hidden");
    toast(`Đã tạo giọng "${name}". Đang tạo câu nghe thử…`);
    go("studio");
    setTimeout(() => { const b = $("#cur-preview"); if (b) previewVoice(name, b); }, 300);
  } catch (e) { toast(e.message, true); }
  btn.disabled = false; btn.innerHTML = icon("sparkles") + "Tạo giọng";
});

/* ================= history ================= */
let histItems = [];
async function loadHistory() {
  try {
    const { items, stats } = await call("history");
    histItems = items;
    showStats(stats);
    renderHistory();
  } catch (e) { toast(e.message, true); }
}
function renderHistory() {
  const q = $("#hist-search").value.trim().toLowerCase();
  const list = histItems.filter((h) => !q || (h.text + " " + h.voice).toLowerCase().includes(q));
  $("#hist-sub").textContent = `${histItems.length} file đã tạo`;
  const box = $("#hist-list");
  if (!list.length) { box.innerHTML = `<div class="empty-note">${histItems.length ? "Không tìm thấy." : "Chưa có file nào. Tạo giọng nói đầu tiên trong Studio nhé!"}</div>`; return; }
  box.innerHTML = list.map((h, i) => `
    <div class="hist" style="animation-delay:${Math.min(i, 15) * 20}ms">
      <button class="play-btn" data-a="play" title="Nghe">${icon("play")}</button>
      <div class="grow"><p>${esc(h.text)}</p>
        <div class="sub"><span>${esc(h.voice)}</span><span>${fmtTime(h.duration)}</span><span>${new Date(h.created * 1000).toLocaleString(I18N.locale)}</span></div></div>
      <div class="hist-actions">
        ${h.blocks ? `<button class="icon-btn" data-a="open" title="Mở lại trong Studio">${icon("edit")}</button>` : ""}
        <button class="icon-btn" data-a="save" title="Lưu file">${icon("download")}</button>
        <button class="icon-btn" data-a="reveal" title="Mở thư mục">${icon("folder")}</button>
        <button class="icon-btn" data-a="del" title="Xoá">${icon("trash")}</button>
      </div>
    </div>`).join("");
  $$(".hist", box).forEach((el, i) => {
    const h = list[i];
    el.querySelectorAll("[data-a]").forEach((b) => b.addEventListener("click", async () => {
      const a = b.dataset.a;
      if (a === "play") loadPlayer({ url: h.url, title: h.text.slice(0, 50), sub: `${h.voice} · ${fmtTime(h.duration)}`, autoplay: true });
      if (a === "save") { const r = await call("save_as", h.file); if (r.saved) toast("Đã lưu"); }
      if (a === "reveal") call("reveal", h.file);
      if (a === "open") {
        S.blocks = h.blocks.map((x) => newBlock(x.text));
        if (h.blocks[0]?.voice && S.voices.some((v) => v.id === h.blocks[0].voice)) { S.voiceId = h.blocks[0].voice; renderCurrentVoice(); }
        if (h.settings) { Object.assign(S.settings, h.settings); applySettingsToUI(); persistSettings(); }
        renderBlocks(); saveDraft(); go("studio"); refreshBlockStatus();
      }
      if (a === "del") {
        if (!(await confirmBox("Xoá file này?", "File âm thanh và phụ đề sẽ bị xoá khỏi máy.", "Xoá"))) return;
        const r = await call("delete_history", h.file); histItems = r.items; showStats(r.stats); renderHistory();
      }
    }));
  });
}
$("#hist-search").addEventListener("input", renderHistory);
$("#btn-hist-clear").addEventListener("click", async () => {
  if (!histItems.length) return;
  if (!(await confirmBox("Xoá toàn bộ lịch sử?", `${histItems.length} file âm thanh sẽ bị xoá vĩnh viễn khỏi máy.`, "Xoá tất cả"))) return;
  const r = await call("delete_history", null); histItems = r.items; showStats(r.stats); renderHistory();
});
function showStats(st) {
  if (!st) return;
  $("#stat-min").textContent = `${st.minutes.toLocaleString(I18N.locale)} phút`;
  $("#stat-chars").textContent = `${st.chars.toLocaleString(I18N.locale)} ký tự · ${st.count} file`;
}
async function refreshStats() { try { const { stats } = await call("history"); showStats(stats); } catch {} }

/* ================= model / updates ================= */
let modelReady = false;
function onModel(status, error) {
  const pill = $("#model-pill");
  pill.className = "pill " + status;
  $("#model-text").textContent = { idle: "Chưa tải giọng đọc", loading: "Đang tải giọng đọc…", ready: "Sẵn sàng", error: "Lỗi tải giọng đọc" }[status] || status;
  if (status === "ready" && !modelReady) {
    modelReady = true;
    loadVoices().then(() => { refreshBlockStatus(); greetOnce(); });
    $("#welcome").classList.add("fade");
    if (!S.settings.toured) setTimeout(() => { if ($("#view-studio").classList.contains("hidden")) return; if ($("#empty").classList.contains("hidden") === false) setBlocksFromTexts(SAMPLES.news.text.split("\n"), SAMPLES.news.name); tourStep = 0; showTour(0); }, 900);
  }
  if (status === "error") {
    $("#welcome-text").textContent = "Không tải được giọng đọc: " + (error || "") + ". Kiểm tra kết nối mạng ở lần chạy đầu rồi mở lại app.";
    setTimeout(() => $("#welcome").classList.add("fade"), 6000);
  }
}
async function pollModel() {
  if (modelReady) return;
  try { const { status, error } = await call("model_status"); onModel(status, error); if (status !== "ready" && status !== "error") setTimeout(pollModel, 1500); } catch {}
}
async function greetOnce() {
  if (store.get("greeted", false)) return;
  store.set("greeted", true);
  const v = S.voices.find((x) => x.featured) || S.voices[0];
  if (v) setTimeout(() => { const b = $("#cur-preview"); if (b) previewVoice(v.id, b); }, 600);
}
let update = null;
async function checkUpdate(manual) {
  try {
    const u = await call("check_update");
    if (u.available) {
      update = u;
      $("#upd-ver").textContent = "v" + u.latest;
      $("#upd-notes").textContent = u.notes;
      $("#update-bar").classList.remove("hidden");
    } else if (manual) toast(`Bạn đang dùng bản mới nhất (v${u.current})`);
  } catch (e) { if (manual) toast("Không kiểm tra được cập nhật: " + e.message, true); }
}
$("#btn-check-update").addEventListener("click", () => checkUpdate(true));
$("#btn-update-later").addEventListener("click", () => $("#update-bar").classList.add("hidden"));
$("#btn-update").addEventListener("click", async () => {
  $("#btn-update").disabled = true; $("#upd-progress").classList.remove("hidden");
  try { await call("install_update", update.url, update.sums_url, update.name); } catch (e) { toast(e.message, true); $("#btn-update").disabled = false; }
});

/* ================= drag & drop files ================= */
const AUDIO_EXT = /\.(wav|mp3|flac|m4a|ogg)$/i, TEXT_EXT = /\.(txt|docx|srt)$/i;
let dragDepth = 0;
window.addEventListener("dragenter", (e) => {
  if (![...(e.dataTransfer?.types || [])].includes("Files")) return;
  e.preventDefault(); dragDepth++;
  const onClone = !$("#view-clone").classList.contains("hidden");
  $("#drop-text").textContent = onClone ? "Thả file giọng mẫu vào đây" : "Thả file văn bản (.txt, .docx, .srt) hoặc file giọng mẫu";
  $("#drop").classList.remove("hidden");
});
window.addEventListener("dragover", (e) => e.preventDefault());
window.addEventListener("dragleave", () => { if (--dragDepth <= 0) { dragDepth = 0; $("#drop").classList.add("hidden"); } });
window.addEventListener("drop", async (e) => {
  e.preventDefault(); dragDepth = 0; $("#drop").classList.add("hidden");
  const f = e.dataTransfer?.files?.[0];
  if (!f) return;
  if (!AUDIO_EXT.test(f.name) && !TEXT_EXT.test(f.name)) return toast("Chỉ nhận file âm thanh (WAV, MP3, FLAC, M4A, OGG) hoặc văn bản (TXT, DOCX, SRT)", true);
  if (f.size > 60 * 1024 * 1024) return toast("File quá lớn (tối đa 60 MB)", true);
  try {
    const b64 = await new Promise((res, rej) => { const r = new FileReader(); r.onload = () => res(r.result); r.onerror = rej; r.readAsDataURL(f); });
    const { path } = await call("save_upload", f.name, b64);
    if (AUDIO_EXT.test(f.name)) { go("clone"); await useSample(path, f.name); }
    else {
      const r = await call("import_text", path);
      if (!r.blocks?.length) return toast("File không có nội dung chữ", true);
      go("studio"); setBlocksFromTexts(r.blocks, f.name.replace(/\.[^.]+$/, ""));
      toast(`Đã nhập ${r.blocks.length} đoạn từ ${f.name}`);
    }
  } catch (er) { toast(er.message, true); }
});

/* ================= settings / about / theme ================= */
function applyTheme(t) {
  const dark = t === "dark" || (t === "system" && !window.matchMedia("(prefers-color-scheme: light)").matches);
  document.documentElement.dataset.theme = dark ? "dark" : "light";
  $$("#theme-seg button").forEach((b) => b.classList.toggle("on", b.dataset.theme === (t || "dark")));
}
window.matchMedia("(prefers-color-scheme: light)").addEventListener("change", () => applyTheme(S.settings.theme || "dark"));
$$("#theme-seg button").forEach((b) => b.addEventListener("click", () => {
  S.settings.theme = b.dataset.theme; applyTheme(b.dataset.theme); call("save_settings", { theme: b.dataset.theme });
}));
$$("#set-fmt button").forEach((b) => b.addEventListener("click", () => {
  S.settings.format = b.dataset.fmt; applySettingsToUI(); persistSettings();
}));
$("#set-autoupdate").addEventListener("change", (e) => { S.settings.auto_update = e.target.checked; call("save_settings", { auto_update: e.target.checked }); });
$$("[data-open]").forEach((b) => b.addEventListener("click", () => call("open_path", b.dataset.open)));
const fmtBytes = (n) => (n > 1e9 ? (n / 1e9).toFixed(2) + " GB" : n > 1e6 ? (n / 1e6).toFixed(1) + " MB" : Math.round(n / 1e3) + " KB");
async function loadSettingsPage() {
  try {
    const c = await call("cache_info");
    $("#cache-size").textContent = `Đang dùng ${fmtBytes(c.bytes)} (${c.files} file)`;
  } catch {}
  $$("#set-fmt button").forEach((b) => b.classList.toggle("on", b.dataset.fmt === S.settings.format));
  $("#set-autoupdate").checked = S.settings.auto_update !== false;
}
$("#btn-clear-cache").addEventListener("click", async () => {
  if (!(await confirmBox("Dọn bộ nhớ đệm?", "Xoá các bản giọng đã tạo sẵn và bản nghe thử. File bạn đã tải về và Lịch sử không bị ảnh hưởng; lần tới các đoạn sẽ phải tạo lại.", "Dọn ngay"))) return;
  const c = await call("clear_cache");
  $("#cache-size").textContent = `Đang dùng ${fmtBytes(c.bytes)} (${c.files} file)`;
  S.blocks.forEach((b) => setBlockState(b.id, "idle", null)); S.result = null; updateMeta();
  toast("Đã dọn bộ nhớ đệm");
});
let APP = {};
$("#btn-gh").addEventListener("click", () => call("open_url", `https://github.com/${APP.repo}`));
$("#btn-report").addEventListener("click", () => call("open_url", `https://github.com/${APP.repo}/issues/new/choose`));
$$("[data-url]").forEach((a) => a.addEventListener("click", (e) => { e.preventDefault(); call("open_url", a.dataset.url); }));

/* ================= language ================= */
const DEFAULT_NAMES = ["Dự án chưa đặt tên", "Untitled project"];
function applyLanguage(lang, save = false) {
  const name = $("#project-name");
  setLanguage(lang);
  if (DEFAULT_NAMES.includes(name.value)) name.value = untitled();
  S.settings.lang = I18N.lang;
  if (save) { call("save_settings", { lang: I18N.lang }); saveDraftSoon(); }
  updateMeta(); renderCurrentVoice();
  if (!$("#view-voices").classList.contains("hidden")) renderVoiceGrid();
  if (!$("#view-history").classList.contains("hidden")) renderHistory();
  drawWave();
}
document.addEventListener("click", (e) => {
  const b = e.target.closest("[data-lang]");
  if (b) applyLanguage(b.dataset.lang, true);
});

/* ================= first-run tour ================= */
const TOUR = [
  { sel: "#blocks", title: "1. Nhập văn bản", text: "Gõ, dán hoặc kéo thả file vào đây. Mỗi đoạn được tạo giọng riêng, sửa đoạn nào chỉ tạo lại đoạn đó." },
  { sel: ".panel", title: "2. Chọn giọng và tinh chỉnh", text: "Đổi giọng, chỉnh tốc độ, cao độ, âm lượng. Tốc độ và cao độ áp dụng ngay, không phải chờ." },
  { sel: "#btn-generate", title: "3. Tạo giọng nói", text: "Bấm để tạo (hoặc Ctrl+Enter). Nghe ở thanh dưới cùng rồi bấm Tải về để lưu MP3 hoặc WAV." },
];
let tourStep = 0;
function showTour(i) {
  const st = TOUR[i], el = $(st.sel), card = $("#tour .tour-card");
  if (!el) return endTour();
  $$(".tour-hl").forEach((x) => x.classList.remove("tour-hl"));
  el.classList.add("tour-hl");
  $("#tour-title").textContent = st.title; $("#tour-text").textContent = st.text;
  $("#tour-next").textContent = i === TOUR.length - 1 ? "Bắt đầu" : "Tiếp";
  $("#tour").classList.remove("hidden");
  const r = el.getBoundingClientRect();
  const top = r.bottom + 12 + 170 < window.innerHeight ? r.bottom + 12 : Math.max(12, r.top - 182);
  card.style.top = Math.min(top, window.innerHeight - 190) + "px";
  card.style.left = Math.min(Math.max(12, r.left), window.innerWidth - 352) + "px";
}
function endTour() { $("#tour").classList.add("hidden"); $$(".tour-hl").forEach((x) => x.classList.remove("tour-hl")); call("save_settings", { toured: true }); }
$("#tour-next").addEventListener("click", () => (++tourStep < TOUR.length ? showTour(tourStep) : endTour()));
$("#tour-skip").addEventListener("click", endTour);

/* ================= shortcuts ================= */
$$("#keys [data-close]").forEach((b) => b.addEventListener("click", () => $("#keys").classList.add("hidden")));
document.addEventListener("keydown", (e) => {
  const typing = /^(INPUT|TEXTAREA)$/.test(document.activeElement?.tagName);
  if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); generate(); }
  if (e.code === "Space" && !typing && !$("#pl-play").disabled) { e.preventDefault(); $("#pl-play").click(); }
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "s") { e.preventDefault(); if (!$("#pl-download").disabled) exportFile("audio"); }
  if ((e.ctrlKey || e.metaKey) && !e.shiftKey && e.key.toLowerCase() === "z" && document.activeElement?.tagName !== "TEXTAREA" && document.activeElement?.tagName !== "INPUT") { e.preventDefault(); undo(); }
  if (e.key === "?" && !typing) { e.preventDefault(); $("#keys").classList.remove("hidden"); }
  if (e.key === "Escape") { $("#modal-cancel")?.click(); $("#keys").classList.add("hidden"); $("#takes-pop").classList.add("hidden"); }
});

/* ================= boot ================= */
hydrateIcons();
startI18n(defaultLanguage());  // translate immediately so the welcome screen never flashes the other language
window.addEventListener("pywebviewready", async () => {
  try {
    const info = await call("app_info");
    APP = info;
    $("#version").textContent = "v" + info.version;
    $("#about-ver").textContent = info.version;
    $("#data-dir").textContent = info.data_dir;
    S.settings = { ...DEFAULTS, ...info.settings };
    setLanguage(S.settings.lang || defaultLanguage());
    applyTheme(S.settings.theme || "dark");
    S.voiceId = info.settings.voice || null;
    showStats(info.stats);
    applySettingsToUI();
    await call("warmup");
    await loadVoiceImages();
    let d = null;
    try { d = (await call("load_draft")).draft; } catch {}
    if (!d) d = store.get("draft", null);  // drafts from the previous version lived in localStorage
    if (d && d.blocks?.some((b) => b.text.trim())) { $("#project-name").value = d.name || $("#project-name").value; S.blocks = d.blocks.map((b) => ({ ...newBlock(b.text), id: b.id })); }
    else S.blocks = [newBlock()];
    renderBlocks();
    renderCurrentVoice();
    const lastView = store.get("view", "studio");
    if (lastView && lastView !== "studio" && $("#view-" + lastView)) go(lastView);
    if (!info.offline) $("#welcome-text").textContent = "Đang chuẩn bị giọng đọc… Lần đầu app cần mạng để tải giọng (khoảng 600 MB).";
    pollModel();
    if (S.settings.auto_update !== false) checkUpdate(false);
  } catch (e) { toast(e.message, true); }
});

/* ================= đóng / mở thanh bên và bảng giọng đọc (nhớ qua lần mở sau) ================= */
(() => {
  const get = (k) => { try { return localStorage.getItem(k) === "1"; } catch { return false; } };
  const put = (k, v) => { try { localStorage.setItem(k, v ? "1" : "0"); } catch {} };
  const set = (k, v) => { document.documentElement.classList.toggle("col-" + k, v); put("vs.col." + k, v); };
  for (const k of ["side", "panel"]) set(k, get("vs.col." + k));
  document.querySelectorAll("[data-pcol]").forEach((b) => b.addEventListener("click", () => {
    const k = b.dataset.pcol; set(k, !document.documentElement.classList.contains("col-" + k));
  }));
})();

/* từ trang tổng quan Bigspy AI Studio: /voice/#history mở thẳng trang Lịch sử */
if (location.hash === "#history") setTimeout(() => document.querySelector('.nav[data-view="history"]')?.click(), 0);
