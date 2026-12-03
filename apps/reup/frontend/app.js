// ====================== Reup Douyin – editor ======================
// Mô hình thời gian:
//   - Thời gian GỐC  (srcT): giây của file video gốc. Phụ đề, giọng đọc, lớp che gắn vào thời gian này.
//   - Thời gian TIMELINE (T): giây trên timeline sau khi tách / chèn / xóa đoạn. Sticker, hiệu ứng âm gắn vào thời gian này.
//   Track video chính (P.clips) quy đổi qua lại giữa 2 loại thời gian -> phụ đề luôn dính theo đoạn video của nó.
const $ = s => document.querySelector(s);
const $$ = s => [...document.querySelectorAll(s)];
const api = async (url, opt = {}) => {
  const r = await fetch(url, { headers: { 'Content-Type': 'application/json' }, ...opt });
  if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || r.statusText);
  return r.json();
};
const fmt = t => `${Math.floor(t / 60)}:${(t % 60).toFixed(1).padStart(4, '0')}`;
const clamp = (v, a, b) => Math.min(b, Math.max(a, v));
const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const stripTags = s => (s || '').replace(/\[[^\]]*\]\s*/g, '').trim();
const uid = () => Date.now() + Math.floor(Math.random() * 1000);
function toast(msg, ms = 2500) { const t = $('#toast'); t.textContent = msg; t.hidden = false; clearTimeout(t._h); t._h = setTimeout(() => t.hidden = true, ms); }

const EMOTIONS = { neutral: '😐 Bình thường', happy: '😊 Vui', sad: '😢 Buồn', angry: '😠 Giận', fear: '😱 Sợ', surprise: '😮 Ngạc nhiên', whisper: '🤫 Thì thầm' };
const FONTS = ['Arial', 'Tahoma', 'Segoe UI', 'Verdana', 'Times New Roman'];
const COLORS = ['#4f8cff', '#ff5c8a', '#3ecf8e', '#f5a524', '#a66cff', '#22c3e6'];
const MODE_INFO = {
  'zh-vi': { src: 'zh', dst: 'vi', flag: '🇨🇳', srcName: 'tiếng Trung', dstName: 'tiếng Việt', tag: '[cười] [thở dài] [hắng giọng]' },
  'en-vi': { src: 'en', dst: 'vi', flag: '🇬🇧', srcName: 'tiếng Anh', dstName: 'tiếng Việt', tag: '[cười] [thở dài] [hắng giọng]' },
  'vi-en': { src: 'vi', dst: 'en', flag: '🇻🇳', srcName: 'tiếng Việt', dstName: 'tiếng Anh', tag: '' },
};
const TNAME_W = 150;

let P = null, VOICES = [], MEDIA = [], sel = null, pps = 60, hist = [], fut = [], saveT = null, pollT = null;
let T = 0, playing = false, curIdx = -1, imgClock = 0, origPreview = null, uploadMode = 'zh-vi';
const video = $('#video'), video2 = $('#video2'), img2 = $('#img2');
const MI = () => MODE_INFO[P?.mode] || MODE_INFO['zh-vi'];

// ====================== Trang chủ ======================
async function loadHome() {
  $('#home').hidden = false; $('#editor').hidden = true; pause(); clearInterval(pollT);
  const list = await api('api/projects');
  $('#projectList').innerHTML = list.map(p => `
    <div class="card" data-id="${p.id}">
      <button class="x" data-del="${p.id}">✕</button>
      <img src="files/${p.id}/thumb.jpg" onerror="this.style.visibility='hidden'">
      <div><b class="ctitle" title="${esc(p.name)}">${esc(p.name)}</b><small class="muted">${p.video.width}×${p.video.height} · ${p.blank ? '✂ Dự án trống' : fmt(p.video.duration)} ·
      ${p.status === 'ready' ? '✅ Sẵn sàng' : p.status === 'error' ? '❌ Lỗi' : '⏳ ' + esc(p.job?.stage || 'Đang xử lý')}</small></div>
    </div>`).join('') || '<div class="libEmpty">Chưa có dự án nào – kéo một video vào ô bên trái để bắt đầu.</div>';
  $('#projCount').textContent = list.length ? `· ${list.length}` : '';
}
$('#projectList').onclick = async e => {
  const del = e.target.dataset.del;
  if (del) { e.stopPropagation(); if (confirm('Xóa dự án này?')) { await api('api/projects/' + del, { method: 'DELETE' }); loadHome(); } return; }
  const c = e.target.closest('.card'); if (c) openProject(c.dataset.id);
};
$('#modeBox').onclick = e => {
  const b = e.target.closest('[data-mode]'); if (!b) return;
  uploadMode = b.dataset.mode; document.querySelectorAll('#modeBox button').forEach(x => x.classList.toggle('on', x === b));
  const m = MODE_INFO[uploadMode]; $('#modeHint').textContent = `Video ${m.srcName} → phụ đề + giọng ${m.dstName} · 1080×1920 hoặc 1920×1080`;
};
function upload(file) {
  const fd = new FormData(); fd.append('file', file); fd.append('mode', uploadMode);
  const x = new XMLHttpRequest(); x.open('POST', 'api/projects');
  x.upload.onprogress = e => toast(`Đang tải lên ${Math.round(e.loaded / e.total * 100)}%`, 60000);
  x.onload = () => { toast('Đã tải lên, bắt đầu xử lý'); openProject(JSON.parse(x.responseText).id); };
  x.onerror = () => toast('Tải lên lỗi'); x.send(fd);
}
$('#newBlankBtn').onclick = () => { $('#blankName').value = ''; $('#blankDlg').showModal(); $('#blankName').focus(); };
$('#blankRatio').onclick = e => {
  const b = e.target.closest('[data-wh]'); if (!b) return;
  document.querySelectorAll('#blankRatio button').forEach(x => x.classList.toggle('on', x === b));
};
$('#blankDlg').onclose = async () => {
  if ($('#blankDlg').returnValue !== 'ok') return;
  const [width, height] = $('#blankRatio .on').dataset.wh.split('x').map(Number);
  try {
    const p = await api('api/projects/blank', { method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ name: $('#blankName').value, width, height, mode: uploadMode }) });
    toast('Đã tạo dự án trống – bấm Nhập trong thư viện để thêm video'); openProject(p.id);
  } catch (e) { toast('Tạo dự án lỗi: ' + e.message); }
};
$('#fileInput').onchange = e => e.target.files[0] && upload(e.target.files[0]);
const drop = $('#drop');
drop.ondragover = e => { e.preventDefault(); drop.classList.add('over'); };
drop.ondragleave = () => drop.classList.remove('over');
drop.ondrop = e => { e.preventDefault(); drop.classList.remove('over'); e.dataTransfer.files[0] && upload(e.dataTransfer.files[0]); };
$('#backBtn').onclick = () => { flushSave(); loadHome(); };

// ====================== Mở dự án ======================
async function openProject(id) {
  $('#home').hidden = true; $('#editor').hidden = false;
  await loadVoices();
  P = await api('api/projects/' + id); hist = []; fut = []; sel = null; multi = []; T = 0; curIdx = -1;
  P.trackState ||= {}; P.texts ||= []; normTracks();
  video.src = previewUrl();
  $('#projName').textContent = $('#projName').title = `${P.name}  ·  ${MI().flag} ${MI().srcName} → ${MI().dstName}`;
  layoutStage(); renderAll(); watchJob(); await renderMedia(); seek(0); scrollToMain();
}
function scrollToMain() {          // đưa track video chính vào giữa vùng nhìn của timeline
  const tl = $('#timeline'), m = $('.track.main'); if (!m) return;
  tl.scrollTop = Math.max(0, m.offsetTop - tl.clientHeight / 2 + m.offsetHeight / 2);
}
function watchJob() {
  clearInterval(pollT);
  const tick = async () => {
    const q = await api('api/projects/' + P.id); const j = q.job;
    if (q.source !== P.source) { clearInterval(pollT); toast('Đã ghép timeline – đang nhận dạng giọng'); return openProject(P.id); }
    $('#jobStatus').textContent = j ? `${j.stage}${j.running ? ' ' + Math.round(j.progress * 100) + '%' : ''}${j.error ? ' ⚠ ' + j.error : ''}` : '';
    const processing = P.status === 'processing';
    if (processing && (q.status !== P.status || q.segments.length !== P.segments.length || q.speakers.length !== P.speakers.length)) {
      Object.assign(P, { status: q.status, segments: q.segments, speakers: q.speakers, covers: q.covers });
      if (video.error || !video.duration) video.src = previewUrl();
      renderAll();
    }
    if (q.export && !(j && j.running)) showDownload(q.export);
    if (!(j && j.running) && q.status !== 'processing') clearInterval(pollT);
  };
  tick(); pollT = setInterval(tick, 2000);
}
// bản xem trước: dùng bản đã xoá chữ (lớp che kiểu Xoá chữ) nếu có
function previewUrl() { return `files/${P.id}/${P.clean_preview || 'preview.mp4'}?${Date.now()}`; }
function reloadPreview() { const t = video.currentTime; video.src = previewUrl(); video.addEventListener('loadedmetadata', () => { video.currentTime = t; }, { once: true }); }
function showDownload(name) {
  const a = $('#downloadLink'); a.href = `files/${P.id}/${encodeURIComponent(name)}?${Date.now()}`; a.setAttribute('download', name); a.hidden = false;
  const o = $('#openExportBtn'); if (o) o.hidden = false;
}
$('#openExportBtn') && ($('#openExportBtn').onclick = () => api(`api/projects/${P.id}/open-export`, { method: 'POST' }).catch(e => toast('⚠ ' + e.message)));

// ====================== Lưu + Hoàn tác ======================
const SNAP_KEYS = ['segments', 'covers', 'style', 'settings', 'speakers', 'clips', 'overlays', 'sfx', 'trackState', 'canvas', 'tracks', 'texts'];
const snap = () => JSON.stringify(Object.fromEntries(SNAP_KEYS.map(k => [k, P[k]])));
function commit() { rippleItems(P._last && JSON.parse(P._last).clips); hist.push(P._last ?? snap()); if (hist.length > 100) hist.shift(); fut = []; P._last = snap(); scheduleSave(); }
// ---- Tự đẩy (ripple): khi track video chính đổi (chèn / xóa / cắt / đổi thứ tự đoạn), sticker, chữ, âm thanh
// (gắn theo thời gian timeline) đi theo đúng khung hình của đoạn video mà chúng đang nằm trên. Track bị 🔒 khóa thì đứng yên.
// Phụ đề, giọng, lớp che vốn gắn thời gian gốc nên luôn đi theo sẵn.
function rippleItems(prev) {
  if (!prev || !P?.clips || $('#rippleChk')?.checked === false) return;
  if (prev.length === P.clips.length && prev.every((c, i) => P.clips[i].id === c.id && P.clips[i].in === c.in && P.clips[i].out === c.out && spdOf(P.clips[i]) === spdOf(c))) return;
  let t = 0; const old = prev.map(c => { const o = { ...c, _s: t }; t += clipLen(c); o._e = t; return o; });
  const oldEnd = t, oldIds = new Set(prev.map(c => c.id));
  layoutClips();
  const map = x => {
    const i = old.findIndex(c => x >= c._s - 1e-6 && x < c._e - 1e-6);
    if (i < 0) return x >= oldEnd - 1e-6 ? x - oldEnd + totalDur() : x;
    const o = old[i], local = toLocal(o, x), hit = c => local >= c.in - 1e-6 && local < c.out - 1e-6;
    const n = P.clips.find(c => c.id === o.id && hit(c)) || P.clips.find(c => !oldIds.has(c.id) && c.kind === o.kind && c.path === o.path && hit(c));
    if (n) return n.freeze ? n._s + (x - o._s) : toTl(n, local);
    for (const q of old.slice(i + 1)) { const m = P.clips.find(c => c.id === q.id); if (m) return m._s; }   // đoạn bị xóa -> dồn về đoạn kế tiếp
    return totalDur();
  };
  for (const l of [P.overlays, P.sfx, P.texts]) for (const it of l) {
    if (ts(it.row).locked) continue;
    const d = map(it.start) - it.start; if (Math.abs(d) < 1e-3) continue;
    it.start = +Math.max(0, it.start + d).toFixed(2); it.end = +(it.end + d).toFixed(2);
  }
}
// ---- Chọn nhiều + Nhóm
let multi = [];                    // [{type,id}] các khối đang được chọn cùng lúc (Ctrl / Shift + nhấp)
const LISTS = () => ({ clip: P.clips, seg: P.segments, cover: P.covers, ovl: P.overlays, sfx: P.sfx, txt: P.texts });
const itemOf = (t, id) => LISTS()[t]?.find(x => x.id == id);
const groupOf = g => Object.entries(LISTS()).flatMap(([ty, l]) => ty === 'clip' ? [] : l.filter(x => x.g === g).map(x => ({ type: ty, id: x.id })));
function groupSel() {
  const ms = multi.filter(m => m.type !== 'clip');
  if (ms.length < 2) return toast('Giữ Ctrl (hoặc Shift) + nhấp để chọn từ 2 khối trở lên rồi bấm Nhóm (Ctrl+G)', 4000);
  const g = 'g' + uid(); ms.forEach(m => { const it = itemOf(m.type, m.id); if (it) it.g = g; });
  commit(); renderTimeline(); toast(`🔗 Đã nhóm ${ms.length} khối – kéo 1 khối là cả nhóm đi theo`);
}
function ungroupSel() {
  const gs = new Set([...multi, sel].filter(Boolean).map(m => itemOf(m.type, m.id)?.g).filter(Boolean));
  if (!gs.size) return toast('Khối đang chọn không thuộc nhóm nào');
  Object.values(LISTS()).flat().forEach(x => { if (gs.has(x.g)) delete x.g; });
  commit(); renderTimeline(); toast('✂ Đã bỏ nhóm – các khối lại chỉnh sửa riêng được');
}
function scheduleSave() { clearTimeout(saveT); saveT = setTimeout(flushSave, 600); }
async function flushSave() {
  clearTimeout(saveT); if (!P) return;
  normTracks(); P.overlays.forEach(o => o.track = P.tracks.length - trackIdx(o.row));   // thứ tự lớp sticker khi xuất
  const body = Object.fromEntries([...SNAP_KEYS, 'name', 'source'].map(k => [k, P[k]]));
  body.hide_subs = !!P.trackState?.subs?.hidden;
  await api('api/projects/' + P.id, { method: 'PUT', body: JSON.stringify(body) });
}
function restore(s) { Object.assign(P, JSON.parse(s)); P._last = s; sel = null; multi = []; renderAll(); seek(T); scheduleSave(); }
function undo() { if (!hist.length) return; fut.push(snap()); restore(hist.pop()); }
function redo() { if (!fut.length) return; hist.push(snap()); restore(fut.pop()); }
$('#undoBtn').onclick = undo; $('#redoBtn').onclick = redo;

// ====================== Quy đổi thời gian ======================
const spdOf = c => c.freeze ? 1 : clamp(+c.speed || 1, 0.1, 10);
const clipLen = c => Math.max((c.out - c.in) / spdOf(c), 0.04);
// timeline -> thời gian trong file của đoạn c (và ngược lại); đóng băng = luôn đứng ở c.in
function toLocal(c, t) { const d = (t - c._s) * spdOf(c); return c.freeze ? c.in : c.reverse ? c.out - d : c.in + d; }
function toTl(c, x) { return c._s + (c.reverse ? c.out - x : x - c.in) / spdOf(c); }
// đoạn gốc "bình thường" mới mang phụ đề / giọng đọc / lớp che (quay ngược, đóng băng thì bỏ)
const carriesSrc = c => c.kind === 'source' && !c.freeze && !c.reverse;
const clockMode = c => c.media === 'image' || c.freeze || c.reverse;   // xem trước theo đồng hồ, không cho video tự chạy
function layoutClips() {           // gắn tlStart / tlEnd cho từng đoạn (nam châm, không khoảng trống)
  let t = 0;
  for (const c of P.clips) { c._s = t; t += clipLen(c); c._e = t; }
  return t;
}
const totalDur = () => P.clips.length ? P.clips[P.clips.length - 1]._e : 0;
function clipAt(t) {
  const i = P.clips.findIndex(c => t >= c._s && t < c._e);
  return i >= 0 ? i : (P.clips.length && t >= totalDur() ? P.clips.length - 1 : 0);
}
// thời gian gốc -> danh sách vị trí trên timeline (1 thời điểm gốc có thể xuất hiện nhiều lần nếu nhân bản đoạn)
function srcToTl(t) { return P.clips.filter(c => carriesSrc(c) && t >= c.in && t < c.out).map(c => toTl(c, t)); }
// khoảng thời gian gốc [a,b) -> các mảnh hiển thị trên timeline
function srcPieces(a, b) {
  const out = [];
  for (const c of P.clips) if (carriesSrc(c)) {
    const s = Math.max(a, c.in), e = Math.min(b, c.out);
    if (e > s) out.push({ s: toTl(c, s), e: toTl(c, e), clip: c });
  }
  return out;
}
function curSrcT() { const c = P.clips[clipAt(T)]; return c && carriesSrc(c) ? toLocal(c, T) : null; }
const ts = k => P.trackState[k] ||= {};

// ====================== Khung xem trước ======================
function layoutStage() {
  if (!P) return;
  const wrap = $('.stage-wrap'), st = $('#stage');
  const W = wrap.clientWidth - 20, H = wrap.clientHeight - 60, r = P.canvas.w / P.canvas.h;
  let w = W, h = W / r; if (h > H) { h = H; w = H * r; }
  st.style.width = Math.max(w, 50) + 'px'; st.style.height = Math.max(h, 50) + 'px';
  $('#safezone').hidden = !($('#safeChk').checked);
  renderOverlays();
}
window.onresize = layoutStage;
$('#safeChk').onchange = layoutStage;

function speaker(id) { return P.speakers.find(s => s.id === id) || { color: '#888', name: '?' }; }
function activeSeg(st) { return st == null ? null : P.segments.find(s => st >= s.start && st < s.end); }

// ====================== Khung hình xuất (canvas) ======================
const RATIOS = [['src', 'Gốc'], ['9:16', '9:16', 1080, 1920], ['16:9', '16:9', 1920, 1080], ['1:1', '1:1', 1080, 1080],
  ['4:5', '4:5', 1080, 1350], ['3:4', '3:4', 1080, 1440], ['4:3', '4:3', 1440, 1080]];
const FITS = [['blur', 'Nền mờ'], ['black', 'Viền đen'], ['fill', 'Phóng đầy']];
function ratioKey() { const c = P.canvas; const r = RATIOS.find(x => x[2] === c.w && x[3] === c.h); return c.w === P.video.width && c.h === P.video.height ? 'src' : r ? r[0] : 'custom'; }
// hình chữ nhật (px trong khung xem trước) của 1 nguồn iw×ih khi đặt vào khung theo kiểu lấp + phóng + dịch
function fitRect(iw, ih, W, H, isSrc) {
  const cv = P.canvas, fill = cv.fit === 'fill', z = isSrc ? (cv.zoom ?? 1) : 1;
  const k = (fill ? Math.max : Math.min)(W / iw, H / ih) * z, w = iw * k, h = ih * k;
  return { left: (W - w) / 2 + (isSrc ? (cv.ox || 0) * W : 0), top: (H - h) / 2 + (isSrc ? (cv.oy || 0) * H : 0), w, h };
}
function setRect(el, r) { Object.assign(el.style, { left: r.left + 'px', top: r.top + 'px', width: r.w + 'px', height: r.h + 'px' }); }
function positionMedia(W, H) {
  const c = P.clips[curIdx], isSrc = !c || c.kind === 'source';
  setRect($('#srcbox'), fitRect(P.video.width, P.video.height, W, H, true));
  let el = video;
  if (!isSrc) {
    el = c.media === 'image' ? img2 : video2;
    const iw = c.media === 'image' ? img2.naturalWidth : video2.videoWidth, ih = c.media === 'image' ? img2.naturalHeight : video2.videoHeight;
    if (iw) setRect(el, fitRect(iw, ih, W, H, false));
  }
  const bg = $('#bgcanvas'); bg.hidden = P.canvas.fit !== 'blur';
  if (!bg.hidden) {                // nền mờ = chính khung hình hiện tại, phóng đầy + làm mờ
    const bw = 64, bh = Math.max(Math.round(64 * H / W), 8); if (bg.width !== bw || bg.height !== bh) { bg.width = bw; bg.height = bh; }
    const iw = el.videoWidth || el.naturalWidth, ih = el.videoHeight || el.naturalHeight;
    if (iw) { const k = Math.max(bw / iw, bh / ih); try { bg.getContext('2d').drawImage(el, (bw - iw * k) / 2, (bh - ih * k) / 2, iw * k, ih * k); } catch { } }
  }
}

function renderOverlays() {
  if (!P) return;
  renderTrFx();
  const st = $('#stage'), H = st.clientHeight, W = st.clientWidth, sT = curSrcT();
  positionMedia(W, H);
  const sb = $('#srcbox'), SW = sb.clientWidth, SH = sb.clientHeight;
  // lớp che (theo thời gian gốc)
  const showCover = c => !ts(c.row).hidden && ((sT != null && sT >= c.start && sT <= c.end) || (sel?.type === 'cover' && sel.id === c.id && sT != null));
  const box = $('#overlays');
  box.innerHTML = P.covers.filter(showCover).map(c => `<div class="cover ${sel?.type === 'cover' && sel.id === c.id ? 'sel' : ''}" data-id="${c.id}" style="left:${c.x * 100}%;top:${c.y * 100}%;width:${c.w * 100}%;height:${c.h * 100}%">
      <canvas style="width:100%;height:100%;display:block;pointer-events:none"></canvas>${c.text ? `<div class="ctext" style="font-size:${(c.fs || .04) * SH}px;color:${c.tcolor || '#fff'};font-family:'${c.tfont || 'Arial'}'">${esc(c.text)}</div>` : ''}<span class="h"></span></div>`).join('');
  box.querySelectorAll('.cover').forEach(el => { const c = P.covers.find(c => c.id == el.dataset.id); if (c.mode !== 'erase') drawCover(el, c, SW, SH); });
  // sticker / ảnh phủ (theo thời gian timeline), track thấp vẽ trước
  $('#stickers').innerHTML = [...P.overlays].sort((a, b) => trackIdx(b.row) - trackIdx(a.row))   // track trên cùng vẽ sau = nằm trên
    .filter(o => !ts(o.row).hidden && ((T >= o.start && T < o.end) || (sel?.type === 'ovl' && sel.id === o.id)))
    .map(o => `<div class="sticker ${sel?.type === 'ovl' && sel.id === o.id ? 'sel' : ''}" data-id="${o.id}" style="left:${o.x * 100}%;top:${o.y * 100}%;width:${o.w * 100}%;opacity:${o.opacity ?? 1}">
      <img src="files/${P.id}/${o.path}"><span class="h"></span></div>`).join('');
  // chữ / tiêu đề tự nhập (theo thời gian timeline)
  $('#texts').innerHTML = [...P.texts].sort((a, b) => trackIdx(b.row) - trackIdx(a.row))
    .filter(t => !ts(t.row).hidden && ((T >= t.start && T < t.end) || (sel?.type === 'txt' && sel.id === t.id)))
    .map(t => `<div class="ttext ${sel?.type === 'txt' && sel.id === t.id ? 'sel' : ''}" data-id="${t.id}" style="${textCSS(t, H)}">${esc(t.text || ' ')}<span class="h"></span></div>`).join('');
  // phụ đề
  const s0 = activeSeg(sT), s = s0 && ts(s0.row).hidden ? null : s0, S = P.style, sub = $('#subtitle');
  sub.textContent = stripTags(s?.dst);
  const ow = Math.max(S.outline_w * H, .5);
  Object.assign(sub.style, {
    left: S.x * 100 + '%', top: S.y * 100 + '%', width: S.max_w * 100 + '%', fontFamily: S.font,
    fontSize: S.size * H + 'px', color: S.color, fontWeight: S.bold ? 700 : 400,
    textShadow: (S.bg === 'box' ? '' : [[-1, -1], [1, -1], [-1, 1], [1, 1], [0, 1], [1, 0], [0, -1], [-1, 0]].map(([a, b]) => `${a * ow}px ${b * ow}px 0 ${S.outline}`).join(',') + ',')
      + `0 ${S.shadow * 3}px ${S.shadow * 6}px #000a`,
  });
  // nền phụ đề: hộp màu / kính mờ (khung ôm sát chữ, giống bản xuất)
  const bgm = S.bg || 'none', pad = (S.bg_pad ?? .45) * S.size * H, sbg = $('#subbg');
  Object.assign(sub.style, bgm === 'none' ? { background: 'transparent', padding: '0', width: S.max_w * 100 + '%', maxWidth: '' }
    : { background: bgm === 'box' ? hexA(S.bg_color || '#000000', S.bg_op ?? .6) : 'transparent', padding: bgm === 'box' ? `${pad * .6}px ${pad * .6}px` : '0',
        borderRadius: (S.bg_round ?? .25) * S.size * H + 'px', width: 'max-content', maxWidth: S.max_w * 100 + '%' });
  sbg.hidden = bgm !== 'blur' || !sub.textContent.trim();
  if (!sbg.hidden) {
    const r = sub.getBoundingClientRect(), b = st.getBoundingClientRect(), f = (S.bg_feather ?? .3) * 50;
    const m = `linear-gradient(90deg,transparent,#000 ${f}%,#000 ${100 - f}%,transparent),linear-gradient(transparent,#000 ${f}%,#000 ${100 - f}%,transparent)`;
    Object.assign(sbg.style, { left: r.left - b.left - pad + 'px', top: r.top - b.top - pad + 'px', width: r.width + 2 * pad + 'px', height: r.height + 2 * pad + 'px',
      backdropFilter: `blur(${(S.bg_blur ?? .012) * H}px) brightness(${1 - (S.bg_dark ?? .15)})`, maskImage: m, webkitMaskImage: m, maskComposite: 'intersect' });
  }
}

// ====================== Chữ / tiêu đề ======================
const TEXT_ANIMS = { none: 'Không', fade: 'Hiện dần', pop: 'Bật nảy', slide: 'Trượt lên', zoom: 'Phóng to chậm' };
const TEXT_PRESETS = [
  ['Trắng viền đen', { color: '#ffffff', outline: '#000000', outline_w: .005, bg_on: false, shadow: 2, bold: true }],
  ['Vàng nổi bật', { color: '#ffe600', outline: '#000000', outline_w: .006, bg_on: false, shadow: 3, bold: true }],
  ['Nền đỏ', { color: '#ffffff', bg_on: true, bg: '#e0242e', bg_op: 1, shadow: 0, bold: true }],
  ['Nền đen mờ', { color: '#ffffff', bg_on: true, bg: '#000000', bg_op: .55, shadow: 0, bold: false }],
  ['Hồng neon', { color: '#ff4fd8', outline: '#ffffff', outline_w: .003, bg_on: false, shadow: 4, bold: true }],
  ['Xanh viền trắng', { color: '#1f6bff', outline: '#ffffff', outline_w: .006, bg_on: false, shadow: 2, bold: true }],
];
function hexA(h, a) { const n = parseInt((h || '#000000').slice(1), 16); return `rgba(${n >> 16},${n >> 8 & 255},${n & 255},${a})`; }
function textCSS(t, H) {
  const size = (t.size ?? .08) * H, ow = (t.outline_w ?? .004) * H;
  let op = 1, sc = 1, dy = 0;                          // hiệu ứng xem trước (khớp với bản xuất)
  const p = T - t.start, q = t.end - T, a = t.anim || 'none';
  if (playing && T >= t.start && T < t.end) {         // đang dừng thì hiện đầy đủ để dễ chỉnh
    if (a === 'fade') op = Math.min(1, p / .35, q / .35);
    if (a === 'pop') { op = Math.min(1, p / .12, q / .2); sc = p < .22 ? .2 + .95 * p / .22 : p < .34 ? 1.15 - .15 * (p - .22) / .12 : 1; }
    if (a === 'slide') { op = Math.min(1, p / .35, q / .25); dy = p < .35 ? .08 * H * (1 - p / .35) : 0; }
    if (a === 'zoom') { op = Math.min(1, p / .2, q / .2); sc = 1 + .18 * p / Math.max(t.end - t.start, .1); }
  }
  const shadow = t.bg_on ? '' : [[-1, -1], [1, -1], [-1, 1], [1, 1], [0, 1], [1, 0], [0, -1], [-1, 0]].map(([x, y]) => `${x * ow}px ${y * ow}px 0 ${t.outline || '#000'}`).join(',')
    + ((t.shadow || 0) ? `,${size * .03 * t.shadow}px ${size * .03 * t.shadow}px ${size * .05 * t.shadow}px #000c` : '');
  return `left:${t.x * 100}%;top:${t.y * 100}%;transform:translate(-50%,-50%) translateY(${dy}px) scale(${sc});opacity:${op};font-family:'${t.font || 'Arial'}';font-size:${size}px;color:${t.color || '#fff'};`
    + `font-weight:${t.bold ? 700 : 400};font-style:${t.italic ? 'italic' : 'normal'};text-shadow:${shadow || 'none'};background:${t.bg_on ? hexA(t.bg, t.bg_op ?? .6) : 'transparent'}`;
}
$('#addTextBtn').onclick = () => {
  const t = { id: uid(), text: 'Tiêu đề video', start: +T.toFixed(2), end: +(T + 3).toFixed(2), x: .5, y: .15, size: .08, font: 'Arial', anim: 'pop', ...TEXT_PRESETS[1][1] };
  P.texts.push(t); normTracks(); fixOverlap('txt', t); commit(); select('txt', t.id);
  setTimeout(() => $('#tTxt')?.select(), 50);
};

// Vẽ lớp kính mờ: cắt vùng video -> blur + tối -> viền tan mềm (giống bộ lọc FFmpeg khi xuất)
function drawCover(el, c, W, H) {
  // viền mềm toả RA NGOÀI khung: lõi che kín đúng khung đã vẽ (chữ sát mép không bị lộ)
  const cv = el.querySelector('canvas'), bw = Math.max(Math.round(c.w * W), 2), bh = Math.max(Math.round(c.h * H), 2);
  const f = Math.round((c.feather ?? .3) * Math.min(bw, bh) / 2), w = bw + 2 * f, h = bh + 2 * f;
  cv.width = w; cv.height = h;
  Object.assign(cv.style, { position: 'absolute', left: -f + 'px', top: -f + 'px', width: w + 'px', height: h + 'px', pointerEvents: 'none' });
  const ctx = cv.getContext('2d'), vw = video.videoWidth, vh = video.videoHeight;
  if (!vw) return;
  const blur = (c.blur ?? .012) * H, pad = blur * 3 + f, sx = vw / W, sy = vh / H;
  ctx.filter = `blur(${blur}px) brightness(${1 - (c.darken ?? .15)})`;
  ctx.drawImage(video, (c.x * W - pad) * sx, (c.y * H - pad) * sy, (bw + 2 * pad) * sx, (bh + 2 * pad) * sy, f - pad, f - pad, bw + 2 * pad, bh + 2 * pad);
  ctx.filter = 'none';
  if (f < 1) return;
  ctx.globalCompositeOperation = 'destination-in';
  for (const [x1, y1, len] of [[w, 0, w], [0, h, h]]) {
    const g = ctx.createLinearGradient(0, 0, x1, y1), k = Math.min(f / len, .5);
    g.addColorStop(0, 'rgba(0,0,0,0)'); g.addColorStop(k, '#000'); g.addColorStop(1 - k, '#000'); g.addColorStop(1, 'rgba(0,0,0,0)');
    ctx.fillStyle = g; ctx.fillRect(0, 0, w, h);
  }
  ctx.globalCompositeOperation = 'source-over';
}

// kéo lớp che / sticker / phụ đề trên khung hình
$('#stage').addEventListener('pointerdown', e => {
  const stg = $('#stage').getBoundingClientRect();
  const box = e.target.closest('.cover, .sticker'), tb = e.target.closest('.ttext');
  if (tb) {                         // chữ: kéo để di chuyển, chấm tím để đổi cỡ chữ
    const it = P.texts.find(t => t.id == tb.dataset.id); select('txt', it.id, false);
    const resize = e.target.classList.contains('h'), o = { ...it }, x0 = e.clientX, y0 = e.clientY;
    drag(ev => {
      const dx = (ev.clientX - x0) / stg.width, dy = (ev.clientY - y0) / stg.height;
      if (resize) it.size = +clamp(o.size + (dx + dy) / 4, .015, .4).toFixed(4);
      else { it.x = +clamp(o.x + dx, 0, 1).toFixed(4); it.y = +clamp(o.y + dy, 0, 1).toFixed(4); }
      renderOverlays();
    }, () => { commit(); renderProps(); });
  } else if (box) {
    const isCover = box.classList.contains('cover'), list = isCover ? P.covers : P.overlays;
    const st = isCover ? $('#srcbox').getBoundingClientRect() : stg;      // lớp che tính theo video gốc
    const it = list.find(c => c.id == box.dataset.id); select(isCover ? 'cover' : 'ovl', it.id, false);
    const resize = e.target.classList.contains('h'), o = { ...it }, x0 = e.clientX, y0 = e.clientY;
    drag(ev => {
      const dx = (ev.clientX - x0) / st.width, dy = (ev.clientY - y0) / st.height;
      if (resize) { it.w = clamp(o.w + dx, .02, 1.5); if (isCover) it.h = clamp(o.h + dy, .02, 1 - it.y); }
      else { it.x = clamp(o.x + dx, -.5, 1); it.y = clamp(o.y + dy, -.5, 1); }
      renderOverlays();
    }, () => { commit(); renderProps(); });
  } else if (e.target.id === 'subtitle') {
    const y0 = e.clientY, o = P.style.y;
    drag(ev => { P.style.y = clamp(o + (ev.clientY - y0) / stg.height, .05, .97); renderOverlays(); }, () => { commit(); renderStyle(); });
  } else {                         // bấm = phát/dừng · kéo video gốc = dịch video trong khung
    const x0 = e.clientX, y0 = e.clientY, cv = P.canvas, o = { ox: cv.ox || 0, oy: cv.oy || 0 }; let moved = false;
    const canMove = curSrcT() != null;
    drag(ev => {
      if (!canMove) return;
      if (!moved && Math.hypot(ev.clientX - x0, ev.clientY - y0) < 5) return;
      moved = true; $('#stage').classList.add('moving');
      cv.ox = +clamp(o.ox + (ev.clientX - x0) / stg.width, -1, 1).toFixed(3); cv.oy = +clamp(o.oy + (ev.clientY - y0) / stg.height, -1, 1).toFixed(3);
      renderOverlays();
    }, () => { $('#stage').classList.remove('moving'); if (moved) { commit(); renderCanvasTab(); } else togglePlay(); });
  }
});
function drag(move, up) {
  const mv = e => move(e), u = e => { removeEventListener('pointermove', mv); removeEventListener('pointerup', u); up && up(e); };
  addEventListener('pointermove', mv); addEventListener('pointerup', u);
}

// ====================== Trình phát theo đoạn ======================
const audios = {};
const audioEl = (key, url) => audios[key] ||= new Audio(url);
function stopAudio() { Object.values(audios).forEach(a => a.pause()); }
function showClip(i) {             // hiển thị đúng phần tử cho đoạn i
  const c = P.clips[i]; if (!c) return;
  const isSrc = c.kind === 'source', isImg = c.media === 'image';
  $('#srcbox').style.visibility = isSrc ? 'visible' : 'hidden';
  video2.hidden = isSrc || isImg; img2.hidden = !isImg || isSrc;
  if (!isSrc) {
    if (isImg) { const u = `files/${P.id}/${c.path}`; if (!img2.src.endsWith(c.path)) img2.src = u; }
    else { const u = c.preview || `files/${P.id}/${c.path}`; if (video2._u !== u) { video2.src = u; video2._u = u; } }
  }
  if (i !== curIdx) { video.pause(); video2.pause(); }
  curIdx = i;
}
function elFor(c) { return c.kind === 'source' ? video : c.media === 'image' ? null : video2; }
function seek(t) {
  if (!P) return;
  layoutClips();
  T = clamp(t, 0, Math.max(totalDur() - 0.01, 0));
  const i = clipAt(T), c = P.clips[i]; if (!c) return;
  showClip(i);
  const el = elFor(c), local = toLocal(c, T);
  if (el) {
    if (Math.abs(el.currentTime - local) > 0.05) el.currentTime = local;
    el.playbackRate = clamp(spdOf(c), 0.25, 4);
    if (playing && !clockMode(c)) el.play().catch(() => { }); else el.pause();
  }
  applyClipLook(c);
  imgClock = performance.now() - (T - c._s) * 1000;
  stopAudio(); renderOverlays(); updatePlayhead();
}
function play() {
  if (!P || !P.clips.length) return;
  if (T >= totalDur() - 0.05) T = 0;
  playing = true; $('#playBtn').textContent = '⏸'; seek(T);
}
function pause() {
  playing = false; video.pause(); video2.pause(); stopAudio(); $('#playBtn').textContent = '▶';
  if (origPreview) { origPreview.restore(); origPreview = null; }
}
function togglePlay() { playing ? pause() : play(); }
$('#playBtn').onclick = togglePlay;
video.onloadedmetadata = layoutStage; video2.onloadedmetadata = () => renderOverlays(); img2.onload = () => renderOverlays();

function syncAudio() {
  const c = P.clips[curIdx]; if (!c) return;
  const sT = carriesSrc(c) ? toLocal(c, T) : null;
  const voiceMuted = ts('voice').muted || origPreview;
  for (const s of P.segments) {
    if (!s.audio) continue;
    const a = audioEl('v:' + s.audio, `files/${P.id}/${s.audio}`);
    const on = playing && !voiceMuted && !s.mute && sT != null && sT >= s.start && sT < s.start + (s.audio_dur || 0) && s.start >= c.in - 0.05;
    a.volume = clamp(P.settings.voice_volume * (s.volume ?? 1), 0, 1);
    a.playbackRate = clamp(spdOf(c), 0.25, 4);
    if (on) { if (a.paused) { a.currentTime = sT - s.start; a.play().catch(() => { }); } } else if (!a.paused) a.pause();
  }
  for (const f of P.sfx) {
    const a = audioEl('f:' + f.id + f.path, `files/${P.id}/${f.path}`);
    const on = playing && !ts(f.row).muted && T >= f.start && T < f.end;
    a.volume = clamp(f.volume ?? 1, 0, 1);
    if (on) { if (a.paused) { a.currentTime = (f.in || 0) + T - f.start; a.play().catch(() => { }); } } else if (!a.paused) a.pause();
  }
  // âm lượng tiếng gốc
  video.volume = ts('main').muted ? 0 : clamp(P.settings.orig_volume * (c.kind === 'source' ? c.volume ?? 1 : 1), 0, 1);
  video2.volume = ts('main').muted ? 0 : clamp(c.volume ?? 1, 0, 1);
}

// Vòng lặp phát: chạy theo khung hình (rAF) + bộ đếm dự phòng 40ms (khi tab bị hạn chế rAF vẫn chuyển đoạn đúng lúc)
let lastTick = 0;
setInterval(() => { if (performance.now() - lastTick > 60) tick(); }, 40);
(function loop() { tick(); requestAnimationFrame(loop); })();
function tick() {
  lastTick = performance.now();
  if (P && !$('#editor').hidden) {
    if (playing) {
      const c = P.clips[curIdx];
      if (c) {
        const el = elFor(c);
        if (el && !clockMode(c)) {
          T = toTl(c, el.currentTime);
          if (el.paused && !el.seeking) el.play().catch(() => { });
        } else {
          T = (performance.now() - imgClock) / 1000 + c._s;
          if (el && c.reverse && !el.seeking) el.currentTime = toLocal(c, T);   // quay ngược: tua từng khung
        }
        if (T >= c._e - 0.02 || (el && el.ended)) {
          if (curIdx + 1 < P.clips.length) { T = P.clips[curIdx + 1]._s; seek(T); }
          else { T = totalDur(); pause(); }
        }
        if (origPreview && T >= origPreview.until) pause();
      }
      syncAudio(); renderOverlays(); updatePlayhead(); followPlayhead();
    }
  }
}
function updatePlayhead() {
  $('#timeLbl').textContent = `${fmt(T)} / ${fmt(totalDur())}`;
  $('#playhead').style.left = TNAME_W + T * pps + 'px';
}
function followPlayhead() { const tl = $('#timeline'), x = TNAME_W + T * pps; if (x > tl.scrollLeft + tl.clientWidth - 40 || x < tl.scrollLeft + TNAME_W) tl.scrollLeft = x - TNAME_W - 60; }

// ====================== Timeline nhiều track ======================
// Track chung: mỗi track (P.tracks) chứa được MỌI loại khối – phụ đề, lớp che, sticker, âm thanh.
// Riêng 🎞 Video chính là track nam châm (đoạn video / ảnh nối nhau); 🗣 Giọng và Câu gốc là hàng tham chiếu đi theo phụ đề.
const TYPE_LABEL = { seg: '💬 Phụ đề', cover: '🔲 Lớp che', ovl: '⭐ Sticker', sfx: '🔊 Âm thanh', txt: '🅣 Chữ' };
const itemLists = () => ({ seg: P.segments, cover: P.covers, ovl: P.overlays, sfx: P.sfx, txt: P.texts });
const trackIdx = id => P.tracks.findIndex(t => t.id === id);
function normTracks() {
  if (!P.tracks) {                                   // dự án cũ -> chuyển sang track chung, giữ nguyên thứ tự + trạng thái ẩn/khóa
    const maxO = Math.max(0, ...P.overlays.map(o => o.track || 1)), maxF = Math.max(0, ...P.sfx.map(f => f.track || 1));
    P.tracks = [];
    for (let k = maxO; k >= 1; k--) P.tracks.push({ id: 'ovl' + k });
    P.tracks.push({ id: 'subs' }, { id: 'covers' }, { id: 'main' });
    for (let k = 1; k <= maxF; k++) P.tracks.push({ id: 'sfx' + k });
  }
  if (trackIdx('main') < 0) P.tracks.push({ id: 'main' });
  const dflt = { seg: () => 'subs', cover: () => 'covers', ovl: o => 'ovl' + (o.track || 1), sfx: f => 'sfx' + (f.track || 1), txt: () => 'texts' };
  if (!P.tracks.length || (P.texts.some(t => !t.row) && trackIdx('texts') < 0)) P.tracks.unshift({ id: 'texts' });   // chữ mới: track trên cùng
  for (const [ty, list] of Object.entries(itemLists())) for (const it of list) {
    it.row ||= dflt[ty](it);
    if (trackIdx(it.row) < 0) { const mi = trackIdx('main'); P.tracks.splice(ty === 'sfx' ? mi + 1 : mi, 0, { id: it.row }); }
  }
}
function trackItems(id) { return Object.entries(itemLists()).flatMap(([ty, l]) => l.filter(x => x.row === id).map(it => ({ ty, it }))); }
function newTrack(at) { const id = 't' + uid(); P.tracks.splice(clamp(at, 0, P.tracks.length), 0, { id }); return id; }
function gcTracks() { P.tracks = P.tracks.filter(t => t.id === 'main' || t.name || trackItems(t.id).length); }
function trackName(t) {
  if (t.name) return esc(t.name);
  if (t.id === 'main') return '🎞 Video chính';
  const types = [...new Set(trackItems(t.id).map(x => x.ty))];
  if (types.length === 1) {                          // chỉ 1 loại khối -> tự đặt tên theo loại
    const same = P.tracks.filter(x => !x.name && x.id !== 'main' && (() => { const k = [...new Set(trackItems(x.id).map(y => y.ty))]; return k.length === 1 && k[0] === types[0]; })());
    return TYPE_LABEL[types[0]] + (types[0] === 'seg' ? ` ${MI().dst === 'vi' ? 'Việt' : 'Anh'}` : '') + (same.length > 1 ? ' ' + (same.indexOf(t) + 1) : '');
  }
  return types.length ? `▤ Track ${trackIdx(t.id) + 1}` : '▢ Track trống';
}
function trackRows() {
  normTracks();
  const rows = [{ key: '__top', kind: 'drop', at: 0, name: '＋ Thả vào track mới', drop: true }];
  for (const t of P.tracks) {
    if (t.id === 'main') rows.push({ key: 'main', kind: 'main', name: trackName(t), cls: 'main', named: true },
      { key: 'voice', kind: 'voice', name: `🗣 Giọng ${MI().dst === 'vi' ? 'Việt' : 'Anh'}`, audio: true });
    else rows.push({ key: t.id, kind: 'gen', name: trackName(t), named: true });
  }
  rows.push({ key: '__bot', kind: 'drop', at: P.tracks.length, name: '＋ Thả vào track mới', drop: true },
    { key: 'src', kind: 'src', name: `${MI().flag} Câu gốc`, cls: 'src' });
  return rows;
}
function trackHead(r) {
  if (r.drop) return `<span class="tname"><span class="tn muted">${r.name}</span></span>`;
  const s = ts(r.key), b = (k, icon, title) => `<button class="tb ${s[k] ? 'on' : ''}" data-tk="${r.key}" data-tf="${k}" title="${title}">${icon}</button>`;
  return `<span class="tname"><span class="tn" ${r.named ? `data-tk="${r.key}"` : ''} title="${r.named ? 'Nhấp đúp để đổi tên track' : ''}">${r.name}</span>${r.kind === 'src' ? '' :
    (r.audio || r.kind === 'main' || r.kind === 'gen' ? b('muted', '🔇', 'Tắt tiếng') : '') + (r.audio ? '' : b('hidden', '🙈', 'Ẩn')) + b('locked', '🔒', 'Khóa')}</span>`;
}
$('#tracks').addEventListener('dblclick', e => {        // đổi tên track
  const n = e.target.closest('.tn[data-tk]'); if (!n) return;
  const t = P.tracks.find(x => x.id === n.dataset.tk); if (!t) return;
  const v = prompt('Tên track (để trống = tự đặt theo loại khối):', t.name || n.textContent.trim()); if (v === null) return;
  t.name = v.trim() || undefined; commit(); renderTimeline();
});
// khoảng thời gian TIMELINE của 1 khối (phụ đề / lớp che tính theo giờ gốc -> quy đổi)
function spanOf(ty, it) {
  if (ty === 'ovl' || ty === 'sfx' || ty === 'txt') return [it.start, it.end];
  const p = srcPieces(it.start, it.end); return p.length ? [p[0].s, p.at(-1).e] : null;
}
// khối đè thời gian lên khối khác cùng track -> chuyển sang track mới ngay dưới
function fixOverlap(ty, it) {
  const a = spanOf(ty, it); if (!a) return;
  const hit = trackItems(it.row).some(x => x.it !== it && (() => { const b = spanOf(x.ty, x.it); return b && b[0] < a[1] - .01 && b[1] > a[0] + .01; })());
  if (hit) it.row = newTrack(trackIdx(it.row) + 1);
}
function clipBox(cls, left, width, inner, data, style = '') {
  return `<div class="clip ${cls}" ${data} style="left:${left}px;width:${Math.max(width, 3)}px;${style}"><span class="eh l"></span>${inner}<span class="eh r"></span></div>`;
}
const isSel = (t, id) => (sel?.type === t && sel.id === id) || multi.some(m => m.type === t && m.id == id) ? 'sel' : '';
function laneHTML(r) {
  const X = t => t * pps;
  switch (r.kind) {
    case 'main': return P.clips.map(c => clipBox(`vclip ${c.kind === 'media' ? 'media' : ''} ${isSel('clip', c.id)}`, X(c._s), X(clipLen(c)),
      `${c.kind === 'source' ? '🎞' : c.media === 'image' ? '🖼' : '😂'} ${esc(c.name || (c.kind === 'source' ? 'Video gốc' : c.path))} <small>${fmt(c.in)}–${fmt(c.out)}${clipBadges(c)}</small>`,
      `data-t="clip" data-id="${c.id}"`, c.thumb || c.kind === 'source' ? `background-image:url('${c.thumb || `files/${P.id}/thumb.jpg`}')` : ''));
    case 'gen': return laneHTML({ kind: 'subs', key: r.key }) + laneHTML({ kind: 'covers', key: r.key }) + laneHTML({ kind: 'ovl', key: r.key }) + laneHTML({ kind: 'sfx', key: r.key }) + laneHTML({ kind: 'txt', key: r.key });
    case 'txt': return P.texts.filter(t => t.row === r.key).map(t => clipBox(`txt ${isSel('txt', t.id)}`, X(t.start), X(t.end - t.start),
      `🅣 ${esc(t.text || '(trống)')}`, `data-t="txt" data-id="${t.id}"`)).join('');
    case 'subs': return P.segments.filter(s => s.row === r.key).flatMap(s => srcPieces(s.start, s.end).map(p => clipBox(`${isSel('seg', s.id)} ${s.overflow > .2 || s.tts_error || !s.audio ? 'warn' : ''}`,
      X(p.s), X(p.e - p.s), `${EMOTIONS[s.emotion]?.slice(0, 2) || ''} ${esc(stripTags(s.dst) || '(trống)')}`, `data-t="seg" data-id="${s.id}" title="${esc(s.dst)}"`,
      `background:${speaker(s.speaker).color}${s.mute ? '55' : ''}`))).join('');
    case 'covers': return P.covers.filter(c => c.row === r.key).flatMap(c => srcPieces(c.start, c.end).map(p => clipBox(isSel('cover', c.id), X(p.s), X(p.e - p.s), '🔲 Lớp che mờ',
      `data-t="cover" data-id="${c.id}"`, 'background:#5b6172'))).join('');
    case 'voice': return P.segments.filter(s => s.audio).flatMap(s => srcPieces(s.start, s.start + s.audio_dur).map(p =>
      `<div class="clip voice" data-t="seg" data-id="${s.id}" style="left:${X(p.s)}px;width:${Math.max(X(p.e - p.s), 3)}px;border-left:3px solid ${speaker(s.speaker).color}${s.mute ? ';opacity:.3' : ''}">〰 ${esc(speaker(s.speaker).name)}</div>`)).join('');
    case 'src': return P.segments.flatMap(s => srcPieces(s.start, s.end).map(p =>
      `<div class="clip srctxt" data-t="seg" data-id="${s.id}" style="left:${X(p.s)}px;width:${Math.max(X(p.e - p.s), 3)}px">${esc(s.src)}</div>`)).join('');
    case 'ovl': return P.overlays.filter(o => o.row === r.key).map(o => clipBox(`ovl ${isSel('ovl', o.id)}`, X(o.start), X(o.end - o.start),
      `🖼 ${esc(o.name || o.path)}`, `data-t="ovl" data-id="${o.id}"`)).join('');
    case 'sfx': return P.sfx.filter(f => f.row === r.key).map(f => clipBox(`sfx ${isSel('sfx', f.id)}`, X(f.start), X(f.end - f.start),
      `🔊 ${esc(f.name || f.path)}`, `data-t="sfx" data-id="${f.id}"`)).join('');
  }
  return '';
}
function renderTimeline() {
  if (!P) return;
  layoutClips();
  const D = Math.max(totalDur(), 1), W = (D + 5) * pps;
  $('#tlInner').style.width = TNAME_W + W + 'px';
  $('#ruler').style.width = W + 'px';
  const step = pps > 150 ? 1 : pps > 60 ? 2 : pps > 25 ? 5 : pps > 12 ? 10 : 30;
  let r = ''; for (let t = 0; t <= D + 5; t += step) r += `<span style="left:${t * pps}px">${fmt(t)}</span>`;
  $('#ruler').innerHTML = r;
  $('#tracks').innerHTML = trackRows().map(row => {
    const s = ts(row.key);
    return `<div class="track ${row.cls || ''} ${row.drop ? 'droprow' : ''} ${s.hidden ? 'hid' : ''} ${s.locked ? 'lock' : ''}" data-row="${row.key}" data-kind="${row.kind}" data-at="${row.at ?? ''}">
      ${trackHead(row)}<div class="lane" style="width:${W}px">${laneHTML(row)}</div></div>`;
  }).join('');
  document.querySelectorAll('#tracks .clip[data-t]').forEach(el => { if (itemOf(el.dataset.t, el.dataset.id)?.g) el.classList.add('grp'); });
  updatePlayhead();
}
$('#zoom').oninput = e => { pps = +e.target.value; renderTimeline(); };
$('#timeline').addEventListener('wheel', e => {           // Ctrl + lăn chuột = phóng to tại con trỏ
  if (!e.ctrlKey) return;
  e.preventDefault();
  const tl = $('#timeline'), rect = tl.getBoundingClientRect(), x = e.clientX - rect.left + tl.scrollLeft - TNAME_W, t = x / pps;
  pps = clamp(pps * (e.deltaY < 0 ? 1.15 : 1 / 1.15), 10, 400); $('#zoom').value = pps;
  renderTimeline(); tl.scrollLeft = t * pps - (e.clientX - rect.left - TNAME_W);
}, { passive: false });

// nút ẩn / khóa / tắt tiếng ở đầu track
$('#tracks').addEventListener('click', e => {
  const b = e.target.closest('.tb'); if (!b) return;
  const s = ts(b.dataset.tk); s[b.dataset.tf] = !s[b.dataset.tf]; commit(); renderTimeline(); renderOverlays(); syncAudio();
});

const timeAtX = x => clamp((x - $('#tracks').getBoundingClientRect().left - TNAME_W) / pps, 0, 1e6);
$('#ruler').addEventListener('pointerdown', e => {
  seek(timeAtX(e.clientX));
  drag(ev => seek(timeAtX(ev.clientX)));
});

// kéo thả các khối trên timeline
$('#tracks').addEventListener('pointerdown', e => {
  if (e.target.closest('.tname')) return;
  const el = e.target.closest('.clip'), row = e.target.closest('.track');
  if (!el) { if (row) seek(timeAtX(e.clientX)); return; }
  const type = el.dataset.t, id = +el.dataset.id || el.dataset.id;
  const list = { clip: P.clips, seg: P.segments, cover: P.covers, ovl: P.overlays, sfx: P.sfx, txt: P.texts }[type];
  const it = list.find(x => x.id == id); if (!it) return;
  if ((e.ctrlKey || e.shiftKey) && type !== 'clip') {          // Ctrl/Shift + nhấp: thêm / bớt khỏi vùng chọn
    const k = multi.findIndex(m => m.type === type && m.id == it.id);
    if (!multi.length && sel && sel.type !== 'clip') multi = [{ ...sel }];
    if (k >= 0 && multi.some(m => m.type === type && m.id == it.id)) multi.splice(multi.findIndex(m => m.type === type && m.id == it.id), 1);
    else multi.push({ type, id: it.id });
    sel = { type, id: it.id }; renderTimeline(); renderOverlays(); renderProps(); return;
  }
  const keep = multi.length > 1 && multi.some(m => m.type === type && m.id == it.id) ? multi : null;
  select(type, it.id, false);
  multi = keep || (it.g ? groupOf(it.g) : []); if (multi.length) renderTimeline();
  if (row.dataset.kind === 'src' || row.dataset.kind === 'voice') { seek(timeAtX(e.clientX)); return; }
  const mode = e.target.classList.contains('l') ? 'l' : e.target.classList.contains('r') ? 'r' : 'm';
  const x0 = e.clientX, y0 = e.clientY, o = { ...it }; let moved = false;
  if (type === 'clip') return dragClip(e, it, mode, x0);
  const maxT = type === 'seg' || type === 'cover' ? P.video.duration : 1e6;
  // lớp che sau khi tách: kéo mép không được đè lên lớp che liền kề
  const nb = type === 'cover' ? P.covers.filter(x => x !== it && x.row === it.row) : [];
  let newAt = null;
  const loLim = Math.max(0, ...nb.filter(x => x.end <= o.start + .01).map(x => x.end));
  const hiLim = Math.min(maxT, ...nb.filter(x => x.start >= o.end - .01).map(x => x.start));
  // các khối khác cùng nhóm / cùng vùng chọn đi theo khi kéo thân khối
  const mates = mode !== 'm' ? [] : multi.filter(m => !(m.type === type && m.id == it.id)).map(m => ({ ...m, it: itemOf(m.type, m.id) }))
    .filter(m => m.it && m.type !== 'clip' && !ts(m.it.row).locked).map(m => ({ ...m, o: { ...m.it } }));
  drag(ev => {
    const dt = (ev.clientX - x0) / pps; if (Math.abs(dt) > .02 || Math.abs(ev.clientY - y0) > 6) moved = true;
    if (mode === 'm') { const len = o.end - o.start; it.start = clamp(o.start + dt, 0, maxT - len); it.end = it.start + len; }
    if (mode === 'l') { it.start = clamp(o.start + dt, type === 'cover' ? loLim : 0, it.end - .2); if (type === 'sfx') it.in = Math.max(0, (o.in || 0) + it.start - o.start); }
    if (mode === 'r') it.end = clamp(o.end + dt, it.start + .2, type === 'sfx' && it.dur ? it.start + it.dur - (it.in || 0) : type === 'cover' ? hiLim : maxT);
    it.start = +it.start.toFixed(2); it.end = +it.end.toFixed(2);
    if (mode === 'm') {                 // kéo lên/xuống sang BẤT KỲ track nào (trừ video chính / hàng tham chiếu)
      const r = document.elementFromPoint(ev.clientX, ev.clientY)?.closest('.track');
      newAt = null;
      if (r?.dataset.kind === 'gen') it.row = r.dataset.row;
      else if (r?.dataset.kind === 'drop') newAt = +r.dataset.at;
    }
    if (mates.length) {
      let d = it.start - o.start;
      for (const m of mates) d = Math.max(d, -m.o.start), (m.type === 'seg' || m.type === 'cover') && (d = Math.min(d, P.video.duration - m.o.end));
      it.start = +(o.start + d).toFixed(2); it.end = +(o.end + d).toFixed(2);
      for (const m of mates) { m.it.start = +(m.o.start + d).toFixed(2); m.it.end = +(m.o.end + d).toFixed(2); }
    }
    renderTimeline(); renderOverlays();
    if (newAt != null) document.querySelector(`.track[data-kind="drop"][data-at="${newAt}"]`)?.classList.add('dragover');
  }, () => {
    if (!moved) { seek(timeAtX(e.clientX)); renderProps(); return; }
    if (newAt != null) it.row = newTrack(newAt);
    fixOverlap(type, it); gcTracks();
    if (type === 'seg') regen(it, 0, true);
    mates.filter(m => m.type === 'seg').forEach(m => regen(m.it, 0, true));
    P.segments.sort((a, b) => a.start - b.start);
    commit(); renderTimeline(); renderProps();
  });
});

// --- track video chính: kéo đổi thứ tự, kéo mép để cắt bớt ---
function srcMax(c) { return c.kind === 'source' ? P.video.duration : c.media === 'image' ? 3600 : (c.dur || c.out); }
function dragClip(e, c, mode, x0) {
  const o = { ...c }; let moved = false, target = null;
  const mark = $('#dropMark'), mainRow = $('.track.main');
  drag(ev => {
    const dt = (ev.clientX - x0) / pps * spdOf(c); if (Math.abs(dt) > .03) moved = true;
    if (mode === 'l') { c.in = clamp(o.in + dt, 0, c.out - .1); renderTimeline(); }
    else if (mode === 'r') { c.out = clamp(o.out + dt, c.in + .1, srcMax(c)); renderTimeline(); }
    else if (moved) {
      target = boundaryAt(timeAtX(ev.clientX));
      const r = mainRow.getBoundingClientRect(), base = $('#tlInner').getBoundingClientRect();
      Object.assign(mark.style, { left: TNAME_W + target.t * pps - 1 + 'px', top: r.top - base.top + 'px', height: r.height + 'px' }); mark.hidden = false;
    }
  }, () => {
    mark.hidden = true;
    if (!moved) { seek(timeAtX(e.clientX)); renderProps(); return; }
    if (mode === 'm' && target) {
      const from = P.clips.indexOf(c); let to = target.i; P.clips.splice(from, 1); if (to > from) to--;
      P.clips.splice(to, 0, c);
    }
    commit(); renderTimeline(); seek(T); renderProps();
  });
}
function boundaryAt(t) {           // ranh giới giữa các đoạn gần nhất với thời điểm t
  layoutClips();
  let best = { i: 0, t: 0 }, d = Infinity;
  P.clips.forEach((c, i) => { for (const [k, x] of [[i, c._s], [i + 1, c._e]]) if (Math.abs(x - t) < d) { d = Math.abs(x - t); best = { i: k, t: x }; } });
  return best;
}

// ====================== Tốc độ / quay ngược / đóng băng / lật / xoay / crop ======================
const SPEEDS = [0.5, 1, 1.5, 2, 3];
function clipBadges(c) {
  const b = [];
  if (c.freeze) b.push('🧊'); else if (spdOf(c) !== 1) b.push(`${+spdOf(c).toFixed(2)}x`);
  if (c.reverse) b.push('⏪'); if (c.flipH || c.flipV) b.push('⇋'); if (c.rotate) b.push(`⟳${c.rotate}`);
  if (c.crop && Object.values(c.crop).some(v => v > 0)) b.push('✂');
  if (c.tr && P.clips.indexOf(c) > 0) b.push('✨');
  return b.length ? ' · ' + b.join(' ') : '';
}
// xem trước: lật / xoay / crop bằng CSS trên đúng phần tử đang hiển thị
function applyClipLook(c) {
  const el = c.kind === 'source' ? video : c.media === 'image' ? img2 : video2;
  for (const x of [video, video2, img2]) if (x !== el) { x.style.transform = ''; x.style.clipPath = ''; }
  const cr = c.crop || {}, pc = k => ((cr[k] || 0) * 100).toFixed(1) + '%';
  el.style.transform = `rotate(${c.rotate || 0}deg) scale(${c.flipH ? -1 : 1},${c.flipV ? -1 : 1})`;
  el.style.clipPath = Object.values(cr).some(v => v > 0) ? `inset(${pc('t')} ${pc('r')} ${pc('b')} ${pc('l')})` : '';
}

// ====================== Chuyển cảnh (xuất bằng FFmpeg xfade) ======================
// Lưu ở đoạn SAU: clip.tr = {type, dur}. Khi xuất, khung đầu đoạn sau được giữ đứng yên d giây để xfade đè lên cuối đoạn trước
// -> tổng thời lượng không đổi, phụ đề / giọng đọc không lệch.
const TRANS = [
  ['Cơ bản', [['fade', 'Mờ dần'], ['dissolve', 'Hòa tan'], ['fadeblack', 'Qua màn đen'], ['fadewhite', 'Qua màn trắng (flash)'], ['fadegrays', 'Qua ảnh xám']]],
  ['Trượt / quét', [['slideleft', 'Trượt sang trái'], ['slideright', 'Trượt sang phải'], ['slideup', 'Trượt lên'], ['slidedown', 'Trượt xuống'],
    ['smoothleft', 'Lướt mượt trái'], ['smoothright', 'Lướt mượt phải'], ['smoothup', 'Lướt mượt lên'], ['smoothdown', 'Lướt mượt xuống'],
    ['wipeleft', 'Quét trái'], ['wiperight', 'Quét phải'], ['wipeup', 'Quét lên'], ['wipedown', 'Quét xuống'],
    ['coverleft', 'Phủ từ phải'], ['coverright', 'Phủ từ trái'], ['revealleft', 'Lộ dần trái'], ['revealright', 'Lộ dần phải']]],
  ['Hình khối', [['circleopen', 'Mở vòng tròn'], ['circleclose', 'Đóng vòng tròn'], ['radial', 'Quét kim đồng hồ'], ['rectcrop', 'Khung chữ nhật'],
    ['diagtl', 'Chéo góc trên'], ['diagbr', 'Chéo góc dưới'], ['horzopen', 'Mở ngang'], ['vertopen', 'Mở dọc']]],
  ['Kiểu CapCut', [['zoomin', 'Phóng to'], ['pixelize', 'Vỡ điểm ảnh'], ['hblur', 'Nhòe ngang'], ['squeezeh', 'Bóp ngang'], ['squeezev', 'Bóp dọc'],
    ['distance', 'Tan biến'], ['hlwind', 'Gió thổi trái'], ['hrwind', 'Gió thổi phải']]],
];
const TRANS_NAME = Object.fromEntries(TRANS.flatMap(g => g[1]));
const trDur = (c, i) => i > 0 && c.tr ? Math.min(+c.tr.dur || .5, 3, clipLen(P.clips[i - 1]) * .9) : 0;
function transPanel(clip) {
  const i = P.clips.indexOf(clip);
  if (i <= 0) return '<div class="row"><label>✨ Chuyển cảnh</label><span class="muted">Đoạn đầu tiên không có chuyển cảnh vào</span></div>';
  const t = clip.tr || {};
  return `<div class="row"><label>✨ Chuyển cảnh vào</label><select id="kTr"><option value="">Không (cắt thẳng)</option>${TRANS.map(([g, xs]) =>
    `<optgroup label="${g}">${xs.map(([v, n]) => `<option value="${v}" ${t.type === v ? 'selected' : ''}>${n}</option>`).join('')}</optgroup>`).join('')}</select></div>
    ${t.type ? `<div class="row"><label>Thời lượng</label><input type="number" id="kTrDur" min=".1" max="3" step=".1" value="${(+t.dur || .5).toFixed(1)}"> giây</div>` : ''}
    <div class="row"><button id="kTrAll" title="Dùng kiểu này cho mọi chỗ nối trên track chính">Áp dụng cho tất cả</button>
      <button id="kTrRnd" title="Mỗi chỗ nối một kiểu ngẫu nhiên">🎲 Ngẫu nhiên</button><button id="kTrNone" title="Bỏ chuyển cảnh ở mọi chỗ nối">Bỏ hết</button></div>`;
}
function bindTrans(clip) {
  if (!$('#kTr')) return;
  const redo = () => { commit(); renderTimeline(); renderProps(); seek(T); };
  $('#kTr').onchange = e => { if (e.target.value) clip.tr = { type: e.target.value, dur: clip.tr?.dur || .5 }; else delete clip.tr; redo(); };
  if ($('#kTrDur')) $('#kTrDur').onchange = e => { clip.tr.dur = +clamp(+e.target.value || .5, .1, 3).toFixed(2); redo(); };
  const all = f => { P.clips.forEach((c, i) => { if (i) { const t = f(); if (t) c.tr = t; else delete c.tr; } }); redo(); };
  $('#kTrAll').onclick = () => { if (!clip.tr) return toast('Chọn một kiểu chuyển cảnh trước'); const t = { ...clip.tr }; all(() => ({ ...t })); toast('✨ Đã áp dụng cho mọi chỗ nối'); };
  $('#kTrRnd').onclick = () => { const xs = TRANS.flatMap(g => g[1].map(x => x[0])); all(() => ({ type: xs[Math.floor(Math.random() * xs.length)], dur: clip.tr?.dur || .5 })); toast('🎲 Đã chọn ngẫu nhiên'); };
  $('#kTrNone').onclick = () => { all(() => null); toast('Đã bỏ chuyển cảnh'); };
}
// Xem trước gần đúng bằng CSS: nửa đầu đoạn trước mờ đi, nửa sau đoạn sau hiện lên quanh chỗ nối (bản xuất mới là chính xác).
function renderTrFx() {
  const fx = $('#trfx'); if (!fx || !P) return;
  let on = null;
  P.clips.forEach((c, i) => { const d = trDur(c, i); if (d && T >= c._s - d / 2 && T < c._s + d / 2) on = { c, d, p: (T - c._s + d / 2) / d }; });
  if (!on) { fx.hidden = true; return; }
  const k = 1 - Math.abs(on.p * 2 - 1), ty = on.c.tr.type;   // 0 -> 1 (ở chỗ nối) -> 0
  fx.hidden = false;
  fx.style.background = ty === 'fadewhite' ? '#fff' : ty === 'fadegrays' ? '#777' : '#000';
  fx.style.opacity = (ty === 'fadeblack' || ty === 'fadewhite' ? k : k * .55).toFixed(3);
  fx.dataset.name = '✨ ' + (TRANS_NAME[ty] || ty);
}
function bindClipTools(clip) {
  const redo = () => { commit(); layoutClips(); renderTimeline(); renderProps(); seek(T); };
  const setSpd = v => { const at = T - clip._s, old = spdOf(clip); clip.speed = +clamp(v, .25, 4).toFixed(2); redo(); seek(clip._s + at * old / clip.speed); };
  $$('.spdPick button').forEach(b => b.onclick = () => setSpd(+b.dataset.spd));
  if ($('#kSpd')) { $('#kSpd').onchange = e => setSpd(+e.target.value); }
  if ($('#kRev')) $('#kRev').onchange = e => { clip.reverse = e.target.checked; redo(); };
  if ($('#kFreeze')) $('#kFreeze').onclick = () => {
    const i = P.clips.indexOf(clip), at = clamp(toLocal(clip, T), clip.in, clip.out);
    const fr = { ...clip, id: uid(), freeze: true, reverse: false, speed: 1, in: +at.toFixed(3), out: +(at + 2).toFixed(3), volume: 0 };
    // cắt đoạn tại đầu phát rồi chèn khung đứng yên vào giữa
    if (at > clip.in + .05 && at < clip.out - .05) {
      const n = { ...clip, id: uid() };
      if (clip.reverse) { n.out = fr.in; clip.in = fr.in; } else { n.in = fr.in; clip.out = fr.in; }
      P.clips.splice(i + 1, 0, fr, n);
    } else P.clips.splice(i + 1, 0, fr);
    commit(); layoutClips(); renderTimeline(); select('clip', fr.id, false); seek(fr._s + .01); toast('🧊 Đã chèn khung hình đứng yên 2 giây');
  };
  if ($('#kFrzLen')) $('#kFrzLen').onchange = e => { clip.out = +(clip.in + clamp(+e.target.value, .2, 60)).toFixed(3); redo(); };
  $('#kFlipH').onclick = () => { clip.flipH = !clip.flipH; redo(); };
  $('#kFlipV').onclick = () => { clip.flipV = !clip.flipV; redo(); };
  $('#kRot').onclick = () => { clip.rotate = ((clip.rotate || 0) + 90) % 360; redo(); };
  for (const k of ['l', 't', 'r', 'b']) $('#kCrop_' + k).onchange = e => {
    clip.crop = { l: 0, t: 0, r: 0, b: 0, ...clip.crop, [k]: clamp(+e.target.value, 0, 45) / 100 }; redo();
  };
  $('#kLookReset').onclick = () => { delete clip.flipH; delete clip.flipV; delete clip.rotate; delete clip.crop; redo(); };
}

// ====================== Tách / xóa / chèn ======================
function splitClip(noSnap) {
  layoutClips();
  const i = clipAt(T), c = P.clips[i]; if (!c) return;
  if (c.freeze) { const L = T - c._s; if (L <= .05 || L >= clipLen(c) - .05) return toast('Đặt đầu phát vào giữa đoạn'); const n = { ...c, id: uid(), out: +(c.in + clipLen(c) - L).toFixed(3) }; c.out = +(c.in + L).toFixed(3); P.clips.splice(i + 1, 0, n); commit(); renderTimeline(); select('clip', n.id, false); return; }
  let local = toLocal(c, T);
  if (carriesSrc(c) && $('#snapChk').checked && !noSnap) {        // hít vào khoảng lặng giữa 2 câu
    const inside = P.segments.find(s => local > s.start + .05 && local < s.end - .05);
    if (inside) {
      const cands = [inside.start - .02, inside.end + .02].filter(x => x > c.in + .05 && x < c.out - .05);
      if (cands.length) {
        local = cands.sort((a, b) => Math.abs(a - local) - Math.abs(b - local))[0];
        toast('✂ Điểm cắt đã hít vào khoảng lặng gần nhất (giữ Alt + S để cắt đúng chỗ)', 3500);
      }
    }
  }
  if (local <= c.in + .05 || local >= c.out - .05) return toast('Đặt đầu phát vào giữa một đoạn video để tách');
  const cut = +local.toFixed(3), n = { ...c, id: uid() };
  if (c.reverse) { n.out = cut; c.in = cut; } else { n.in = cut; c.out = cut; }   // quay ngược: phần đầu timeline là phần sau của file
  P.clips.splice(i + 1, 0, n); commit(); renderTimeline(); select('clip', n.id, false); seek(c._s + clipLen(c));
}
// Tách đúng phần tử đang chọn (lớp che / sticker / âm thanh / câu / đoạn video) – không đụng các track khác
function splitSel(noSnap) {
  const t = sel?.type;
  if (t === 'seg') return splitSeg();
  if (t === 'cover' || t === 'ovl' || t === 'sfx' || t === 'txt') {
    const list = { cover: P.covers, ovl: P.overlays, sfx: P.sfx, txt: P.texts }[t], it = list.find(x => x.id === sel.id); if (!it) return;
    const at = t === 'cover' ? curSrcT() : T;          // lớp che tính theo thời gian video gốc, sticker/âm thanh theo timeline
    if (at == null || at <= it.start + .1 || at >= it.end - .1) return toast('Đặt đầu phát vào giữa khối đang chọn để tách');
    const cut = +at.toFixed(2), n = { ...it, id: uid(), start: cut };
    if (t === 'sfx') n.in = +((it.in || 0) + cut - it.start).toFixed(3);
    it.end = cut; list.push(n); commit(); select(t, n.id); return;
  }
  if (t === 'clip') { layoutClips(); const c = P.clips[clipAt(T)]; if (c && c.id !== sel.id) return toast('Đầu phát không nằm trên đoạn video đang chọn'); }
  splitClip(noSnap);
}
$('#splitClipBtn').onclick = e => splitSel(e.altKey);
function splitSeg() {
  const s = curSeg(), st = curSrcT(); if (!s || st == null || st <= s.start + .2 || st >= s.end - .2) return toast('Chọn một câu và đặt đầu phát vào giữa câu đó để tách');
  const id = Math.max(...P.segments.map(s => s.id)) + 1, words = (s.dst || '').split(' '), k = Math.round(words.length * (st - s.start) / (s.end - s.start));
  const n = { ...s, id, start: +st.toFixed(2), dst: words.slice(k).join(' '), audio: null }; s.end = n.start; s.dst = words.slice(0, k).join(' ');
  P.segments.push(n); P.segments.sort((a, b) => a.start - b.start); commit(); renderTimeline(); regen(s, 0, true); regen(n, 0, true);
}
$('#splitSegBtn').onclick = splitSeg;
function delSel() {
  if (multi.length > 1) {
    const ms = multi.filter(m => m.type !== 'clip');
    for (const m of ms) { const k = { seg: 'segments', cover: 'covers', ovl: 'overlays', sfx: 'sfx', txt: 'texts' }[m.type]; P[k] = P[k].filter(x => x.id != m.id); }
    multi = []; gcTracks(); sel = null; commit(); renderAll(); seek(T); return;
  }
  if (!sel) return;
  const key = { seg: 'segments', cover: 'covers', clip: 'clips', ovl: 'overlays', sfx: 'sfx', txt: 'texts' }[sel.type];
  if (sel.type === 'clip' && P.clips.length === 1) return toast('Track video chính cần ít nhất 1 đoạn');
  P[key] = P[key].filter(x => x.id !== sel.id);
  gcTracks();
  sel = null; commit(); renderAll(); seek(T); renderMedia();
}
$('#delBtn').onclick = delSel;
$('#groupBtn').onclick = groupSel; $('#ungroupBtn').onclick = ungroupSel;
$('#extractSubsBtn').onclick = async () => {
  if (!P.clips.length) return toast('Hãy kéo video vào track video chính trước');
  if (!confirm('Ghép track video chính thành 1 video gốc rồi tự nhận dạng giọng, dịch và đọc giọng?\n\n' +
    'Sau bước này các đoạn video chính sẽ gộp thành 1 đoạn (vẫn cắt / tách tiếp được). Sticker, chữ, âm thanh giữ nguyên.')) return;
  await flushSave();
  try { await api(`api/projects/${P.id}/extract_subs`, { method: 'POST' }); }
  catch (e) { return toast('Lỗi: ' + e.message); }
  P.status = 'processing'; toast('Đang ghép timeline…'); watchJob();
};
$('#ocrBtn').onclick = async () => {
  if (P.blank) return toast('Dự án trống: hãy 🎙 Trích xuất phụ đề trước');
  if (P.covers.some(c => c.auto === 'ocr') && !confirm('Dò lại chữ trên video?\nCác lớp che tự động lần trước (kể cả chữ bạn đã sửa trong đó) sẽ được thay mới. Lớp che bạn tự thêm giữ nguyên.')) return;
  await flushSave();
  try { await api(`api/projects/${P.id}/onscreen_text`, { method: 'POST' }); }
  catch (e) { return toast('Lỗi: ' + e.message); }
  toast('Đang dò chữ trên video…');
  clearInterval(pollT);
  pollT = setInterval(async () => {
    const q = await api('api/projects/' + P.id), j = q.job;
    $('#jobStatus').textContent = j ? `${j.stage}${j.running ? ' ' + Math.round(j.progress * 100) + '%' : ''}${j.error ? ' ⚠ ' + j.error : ''}` : '';
    if (j && j.running) return;
    clearInterval(pollT);
    P.covers = q.covers; P.clean_preview = q.clean_preview; commit(); renderAll(); reloadPreview();
    toast(j?.error ? '⚠ ' + j.error : j?.stage || 'Xong');
  }, 1500);
};
$('#addSegBtn').onclick = () => {
  const st = curSrcT(); if (st == null) return toast('Đặt đầu phát trên đoạn video gốc để thêm phụ đề');
  const id = Math.max(0, ...P.segments.map(s => s.id)) + 1;
  P.segments.push({ id, start: +st.toFixed(2), end: +Math.min(st + 2, P.video.duration).toFixed(2), src: '', dst: MI().dst === 'vi' ? 'Phụ đề mới' : 'New subtitle', emotion: 'neutral', speaker: P.speakers[0]?.id });
  P.segments.sort((a, b) => a.start - b.start); commit(); select('seg', id);
};
$('#addCoverBtn').onclick = () => {
  const id = uid(), y = P.style.y;
  P.covers.push({ id, start: 0, end: P.video.duration, x: .04, y: clamp(y - .05, 0, .9), w: .92, h: .1, blur: .012, darken: .15, feather: .3 });
  commit(); select('cover', id);
};

// ====================== Kéo thả từ khung Media xuống timeline ======================
let dragMedia = null;
$('#mediaList').addEventListener('dragstart', e => {
  const it = e.target.closest('.mitem'); if (!it) return;
  dragMedia = MEDIA.find(m => m.path === it.dataset.path);
  e.dataTransfer.setData('text/plain', it.dataset.path); e.dataTransfer.effectAllowed = 'copy';
});
$('#mediaList').addEventListener('dragend', () => { dragMedia = null; $('#dropMark').hidden = true; document.querySelectorAll('.track.dragover').forEach(r => r.classList.remove('dragover')); });
function dropTarget(e) {
  const row = document.elementFromPoint(e.clientX, e.clientY)?.closest('.track');
  if (!row || !dragMedia) return null;
  const k = row.dataset.kind, m = dragMedia;
  if (k === 'main' && (m.kind === 'video' || m.kind === 'image')) return { row, kind: 'main' };
  if ((k === 'gen' || k === 'drop') && m.kind === 'image') return { row, kind: 'ovl' };
  if ((k === 'gen' || k === 'drop') && m.kind === 'audio') return { row, kind: 'sfx' };
  return { row, bad: true };
}
$('#timeline').addEventListener('dragover', e => {
  const d = dropTarget(e); document.querySelectorAll('.track.dragover').forEach(r => r.classList.remove('dragover'));
  if (!d || d.bad) { $('#dropMark').hidden = true; return; }
  e.preventDefault(); d.row.classList.add('dragover');
  if (d.kind === 'main') {
    const b = boundaryAt(timeAtX(e.clientX)), r = d.row.getBoundingClientRect(), base = $('#tlInner').getBoundingClientRect();
    Object.assign($('#dropMark').style, { left: TNAME_W + b.t * pps - 1 + 'px', top: r.top - base.top + 'px', height: r.height + 'px' }); $('#dropMark').hidden = false;
  } else $('#dropMark').hidden = true;
});
$('#timeline').addEventListener('drop', e => {
  const d = dropTarget(e), m = dragMedia; $('#dropMark').hidden = true;
  document.querySelectorAll('.track.dragover').forEach(r => r.classList.remove('dragover'));
  if (!d) return;
  e.preventDefault();
  if (d.bad) return toast(m.kind === 'video' ? 'Video: thả vào track 🎞 Video chính' : 'Track 🎞 Video chính chỉ nhận video / ảnh nối đoạn – thả âm thanh vào track khác', 4000);
  const t = timeAtX(e.clientX);
  const row = d.kind === 'main' ? null : d.row.dataset.kind === 'drop' ? newTrack(+d.row.dataset.at) : d.row.dataset.row;
  if (d.kind === 'main') {
    const b = boundaryAt(t), isImg = m.kind === 'image';
    const c = m.source ? { id: uid(), kind: 'source', path: m.path, media: 'video', in: 0, out: P.video.duration, volume: 1 }
      : { id: uid(), kind: 'media', path: m.path, media: m.kind, in: 0, out: isImg ? 3 : m.duration, dur: m.duration, volume: 1,
          has_audio: m.has_audio, name: m.name, thumb: m.thumb, preview: m.preview };
    P.clips.splice(b.i, 0, c); commit(); renderTimeline(); select('clip', c.id, false); seek(b.t);
    toast(`✅ Đã chèn ${m.name} – các đoạn phía sau tự lùi lại, phụ đề vẫn dính theo đoạn của nó`, 3500);
  } else if (d.kind === 'ovl') {
    const ar = m.width ? m.height / m.width : 1, w = .3;
    const o = { id: uid(), row, track: 1, path: m.path, name: m.name, kind: 'image', start: +t.toFixed(2), end: +(t + 3).toFixed(2), x: .35, y: .15, w, ar, opacity: 1 };
    P.overlays.push(o); fixOverlap('ovl', o); commit(); renderTimeline(); select('ovl', o.id, false); seek(t);
  } else {
    const L = m.duration || 2;
    const f = { id: uid(), row, track: 1, path: m.path, name: m.name, start: +t.toFixed(2), end: +(t + L).toFixed(2), in: 0, dur: L, volume: 1 };
    P.sfx.push(f); fixOverlap('sfx', f); commit(); renderTimeline(); select('sfx', f.id, false);
  }
  renderMedia();
});

// ====================== Chọn + bảng thuộc tính ======================
function select(type, id, rerenderTl = true) { sel = { type, id }; multi = []; renderTimeline(); renderOverlays(); renderProps(); showTab('props'); void rerenderTl; }
function curSeg() { return sel?.type === 'seg' && P.segments.find(s => s.id === sel.id); }
const curOf = t => sel?.type === t && { cover: P.covers, clip: P.clips, ovl: P.overlays, sfx: P.sfx, txt: P.texts }[t].find(x => x.id === sel.id);
async function loadVoices() {
  const r = await api('api/voices'); VOICES = r.voices;
  if (r.loading) { toast('⏳ Đang nạp giọng đọc VieNeu (~20 giây)…', 4000); setTimeout(async () => { await loadVoices(); if (P) { renderChars(); renderProps(); } }, 5000); }
}
const ENGINE_LABEL = { vieneu: '🦜 VieNeu-TTS (offline)', edge: '☁ Edge (cần mạng)' };
const voiceOpts = (v, withDefault) => {
  let h = withDefault ? `<option value="">— Theo nhân vật —</option>` : '';
  const lang = MI().dst, pool = VOICES.filter(o => o.lang === lang);
  if (v && !pool.some(o => o.id === v)) h += `<option value="${esc(v)}" selected>${esc(v.split(':')[1] || v)}</option>`;
  for (const [eng, lbl] of Object.entries(ENGINE_LABEL)) {
    const list = pool.filter(o => o.engine === eng); if (!list.length) continue;
    for (const [g, gl] of [['male', 'Nam'], ['female', 'Nữ']]) {
      const sub = list.filter(o => o.gender === g); if (!sub.length) continue;
      h += `<optgroup label="${lbl} – ${gl}">` + sub.map(o => `<option value="${esc(o.id)}" ${o.id === v ? 'selected' : ''}>${esc(o.name)}</option>`).join('') + '</optgroup>';
    }
  }
  return h;
};
const sampleAudio = new Audio();
async function playSample(voice, btn) {
  if (!voice) return toast('Chọn giọng trước');
  btn && (btn.disabled = true); toast('⏳ Đang đọc thử…', 20000);
  try { const r = await api('api/voice_sample?voice=' + encodeURIComponent(voice)); sampleAudio.src = r.url; await sampleAudio.play(); toast('▶ ' + voice.split(':')[1]); }
  catch (e) { toast('❌ ' + e.message, 5000); } finally { btn && (btn.disabled = false); }
}
const sl = (id, lbl, v, min, max, step) => `<div class="row"><label>${lbl}</label><input type="range" id="${id}" min="${min}" max="${max}" step="${step}" value="${v}"></div>`;

function renderProps() {
  const el = $('#tab-props'), s = curSeg(), c = curOf('cover'), clip = curOf('clip'), o = curOf('ovl'), f = curOf('sfx');
  if (s) {
    el.innerHTML = `
      <div class="row"><b>Câu #${s.id}</b><span class="muted">gốc ${fmt(s.start)} → ${fmt(s.end)}</span></div>
      <div class="zh">${MI().flag} ${esc(s.src)}</div>
      <textarea id="pVi" rows="3">${esc(s.dst)}</textarea>
      <div class="row"><label>Nhân vật</label><select id="pSp">${P.speakers.map(p => `<option value="${p.id}" ${p.id === s.speaker ? 'selected' : ''}>${esc(p.name)}</option>`).join('')}<option value="__new">＋ Nhân vật mới…</option></select></div>
      <div class="row"><label>Giọng riêng</label><select id="pVoice">${voiceOpts(s.voice, true)}</select><button id="pTry" title="Nghe thử giọng">▶</button></div>
      ${MI().tag ? `<small class="muted">Mẹo: gõ <b>${MI().tag}</b> vào câu để giọng VieNeu phát ra tiếng đó (không hiện trên phụ đề).</small>` : ''}
      <div class="row"><label>Cảm xúc</label><select id="pEmo">${Object.entries(EMOTIONS).map(([k, v]) => `<option value="${k}" ${k === s.emotion ? 'selected' : ''}>${v}</option>`).join('')}</select></div>
      <div class="row"><label>Tốc độ đọc</label><input type="range" id="pRate" min="-30" max="40" value="${s.rate || 0}"></div>
      <div class="row"><label>Âm lượng</label><input type="range" id="pVol" min="0" max="2" step=".05" value="${s.volume ?? 1}"></div>
      <div class="row"><label>Tắt giọng</label><input type="checkbox" id="pMute" ${s.mute ? 'checked' : ''}><small class="muted">giữ tiếng gốc (hét, cười…)</small></div>
      <div class="row"><button id="pRegen" class="primary">🔄 Đọc lại</button><button id="pVar">🎲 Bản khác</button><button id="pOrig">▶ Nghe gốc</button></div>
      <small class="muted">${s.tts_error ? '⚠ ' + esc(s.tts_error) : s.audio ? `Giọng: ${s.audio_dur}s · tăng tốc ×${s.tempo}${s.overflow > .2 ? ` · ⚠ tràn ${s.overflow}s` : ''}` : 'Chưa có giọng'}</small>`;
    $('#pVi').onchange = e => { s.dst = e.target.value; commit(); renderTimeline(); renderOverlays(); regen(s); };
    $('#pSp').onchange = e => {
      if (e.target.value === '__new') {
        const id = 'sp' + Date.now(); P.speakers.push({ id, name: 'Nhân vật ' + (P.speakers.length + 1), voice: VOICES.find(v => v.lang === MI().dst)?.id, color: COLORS[P.speakers.length % COLORS.length], rate: 0 });
        s.speaker = id; renderChars();
      } else s.speaker = e.target.value;
      commit(); renderTimeline(); renderProps(); regen(s);
    };
    $('#pVoice').onchange = e => { s.voice = e.target.value || undefined; commit(); regen(s); };
    $('#pTry').onclick = e => playSample($('#pVoice').value || speaker(s.speaker).voice, e.target);
    $('#pEmo').onchange = e => { s.emotion = e.target.value; commit(); regen(s); };
    $('#pRate').onchange = e => { s.rate = +e.target.value; commit(); regen(s); };
    $('#pVol').oninput = e => { s.volume = +e.target.value; };
    $('#pVol').onchange = () => commit();
    $('#pMute').onchange = e => { s.mute = e.target.checked; commit(); renderTimeline(); };
    $('#pRegen').onclick = () => regen(s);
    $('#pVar').onclick = () => regen(s, (s._v = (s._v || 0) + 1));
    $('#pOrig').onclick = () => playOriginal(s);
  } else if (c) {
    el.innerHTML = `<b>Lớp che${c.auto === 'ocr' ? ' <small class="muted">(tự dò chữ)</small>' : ''}</b>
      <div class="row"><label>Cách che</label><select id="cMode"><option value="erase" ${c.mode === 'erase' ? 'selected' : ''}>Xoá chữ, vẽ lại nền (tự nhiên)</option><option value="blur" ${c.mode !== 'erase' ? 'selected' : ''}>Làm mờ</option></select></div>
      ${c.mode === 'erase' ? `<div class="row"><button id="cClean">🔄 Cập nhật bản xem trước</button></div><small class="muted">Sửa vị trí / thời gian lớp xoá chữ xong thì bấm nút này để xem lại. Khi xuất video luôn dùng đúng vị trí mới.</small>` : ''}
      ${c.orig ? `<div class="muted">Chữ gốc: ${esc(c.orig)}</div>` : ''}
      <div class="row"><label>Chữ đè lên</label><textarea id="cTxt" rows="2" placeholder="Bỏ trống = chỉ che mờ">${esc(c.text || '')}</textarea></div>
      ${c.text ? `${sl('cFs', 'Cỡ chữ', c.fs ?? .04, .01, .15, .002)}
      <div class="row"><label>Màu chữ</label><input type="color" id="cCol" value="${c.tcolor || '#ffffff'}"></div>` : ''}
      <div class="row"><label>Bắt đầu (gốc)</label><input type="number" step=".1" id="cS" value="${c.start}"></div>
      <div class="row"><label>Kết thúc (gốc)</label><input type="number" step=".1" id="cE" value="${c.end}"></div>
      ${c.mode === 'erase' ? '' : `${sl('cBlur', 'Độ mờ', c.blur ?? .012, .002, .04, .001)}
      ${sl('cDark', 'Độ tối', c.darken ?? .15, 0, .6, .01)}
      ${sl('cFea', 'Mềm viền', c.feather ?? .3, 0, 1, .02)}`}
      <div class="row"><button id="cAll">Phủ cả video</button><button id="cDup">Nhân bản tại đầu phát</button></div>
      <div class="row"><button id="cSplit">✂ Tách lớp che tại đầu phát</button><button id="cDel">🗑 Xóa</button></div>
      <small class="muted">Kéo trên khung hình để di chuyển, chấm xanh góc dưới để đổi kích thước. Lớp che dính theo video gốc nên không che lên đoạn chèn.</small>`;
    const upd = id => k => { $(id).oninput = e => { c[k] = +e.target.value; renderOverlays(); renderTimeline(); }; $(id).onchange = () => commit(); };
    $('#cTxt').oninput = e => { const had = !!c.text; c.text = e.target.value; if (!c.fs) c.fs = +(c.h * .55).toFixed(3); renderOverlays(); if (had !== !!c.text) { renderProps(); $('#cTxt').focus(); $('#cTxt').setSelectionRange(1e4, 1e4); } };
    $('#cTxt').onchange = () => commit();
    if (c.text) { upd('#cFs')('fs'); $('#cCol').oninput = e => { c.tcolor = e.target.value; renderOverlays(); }; $('#cCol').onchange = () => commit(); }
    upd('#cS')('start'); upd('#cE')('end');
    if (c.mode !== 'erase') { upd('#cBlur')('blur'); upd('#cDark')('darken'); upd('#cFea')('feather'); }
    $('#cMode').onchange = e => { c.mode = e.target.value; commit(); renderOverlays(); renderProps(); };
    if ($('#cClean')) $('#cClean').onclick = async () => {
      await flushSave();
      try { await api(`api/projects/${P.id}/clean_preview`, { method: 'POST' }); } catch (e) { return toast('Lỗi: ' + e.message); }
      clearInterval(pollT);
      pollT = setInterval(async () => {
        const q = await api('api/projects/' + P.id), j = q.job;
        $('#jobStatus').textContent = j ? `${j.stage}${j.running ? ' ' + Math.round(j.progress * 100) + '%' : ''}${j.error ? ' ⚠ ' + j.error : ''}` : '';
        if (j && j.running) return;
        clearInterval(pollT); P.clean_preview = q.clean_preview; reloadPreview(); toast(j?.error ? '⚠ ' + j.error : 'Đã cập nhật bản xem trước');
      }, 1500);
    };
    $('#cAll').onclick = () => { c.start = 0; c.end = P.video.duration; commit(); renderAll(); };
    $('#cDup').onclick = () => { const st = curSrcT() ?? 0; const n = { ...c, id: uid(), start: st, end: Math.min(st + 3, P.video.duration) }; P.covers.push(n); commit(); select('cover', n.id); };
    $('#cSplit').onclick = () => splitSel(); $('#cDel').onclick = delSel;
  } else if (clip) {
    el.innerHTML = `<b>${clip.kind === 'source' ? '🎞 Đoạn video gốc' : clip.media === 'image' ? '🖼 Ảnh trên track chính' : '😂 Đoạn video chèn'}</b>
      <div class="muted">${esc(clip.name || clip.path)}</div>
      <div class="row"><label>Từ giây</label><input type="number" step=".1" id="kIn" value="${(+clip.in).toFixed(2)}"></div>
      <div class="row"><label>Đến giây</label><input type="number" step=".1" id="kOut" value="${(+clip.out).toFixed(2)}"></div>
      <div class="row"><label>Độ dài</label><span>${fmt(clipLen(clip))}</span></div>
      ${clip.media === 'image' ? '' : sl('kVol', 'Âm lượng', clip.volume ?? 1, 0, 2, .05)}
      ${clip.media === 'image' || clip.freeze ? '' : `
      <div class="row"><label>Tốc độ</label><span class="spdPick">${SPEEDS.map(v => `<button data-spd="${v}" class="${spdOf(clip) === v ? 'on' : ''}">${v}x</button>`).join('')}</span></div>
      ${sl('kSpd', 'Tùy chỉnh', spdOf(clip), 0.25, 4, 0.05)}
      <div class="row"><label><input type="checkbox" id="kRev" ${clip.reverse ? 'checked' : ''}> ⏪ Quay ngược</label>
        <button id="kFreeze" title="Chèn 1 khung hình đứng yên tại đầu phát">🧊 Đóng băng 2s</button></div>`}
      ${clip.freeze ? `<div class="row"><label>Đứng yên</label><input type="number" step=".1" min=".2" id="kFrzLen" value="${clipLen(clip).toFixed(2)}"> giây</div>` : ''}
      <div class="row"><label>Lật / xoay</label>
        <button id="kFlipH" class="${clip.flipH ? 'on' : ''}" title="Lật ngang">⇋</button>
        <button id="kFlipV" class="${clip.flipV ? 'on' : ''}" title="Lật dọc">⇵</button>
        <button id="kRot" title="Xoay 90°">⟳ ${clip.rotate || 0}°</button></div>
      <div class="row"><label>Cắt khung (crop) %</label></div>
      <div class="cropGrid">${['l', 't', 'r', 'b'].map(k => `<label>${{ l: 'Trái', t: 'Trên', r: 'Phải', b: 'Dưới' }[k]}
        <input type="number" min="0" max="45" step="1" id="kCrop_${k}" value="${Math.round((clip.crop?.[k] || 0) * 100)}"></label>`).join('')}</div>
      <div class="row"><button id="kLookReset">↺ Bỏ lật / xoay / crop</button></div>
      ${transPanel(clip)}
      <div class="row"><button id="kSplit">✂ Tách tại đầu phát</button><button id="kDel">🗑 Xóa đoạn</button></div>
      <small class="muted">Kéo đoạn sang trái/phải để đổi thứ tự · kéo 2 mép để cắt bớt đầu/cuối. ${clip.kind === 'source' ? 'Phụ đề, giọng đọc, lớp che của đoạn này đi theo đoạn.' : ''}</small>`;
    const num = (id, k) => $(id).onchange = e => { clip[k] = clamp(+e.target.value, k === 'in' ? 0 : clip.in + .1, k === 'in' ? clip.out - .1 : srcMax(clip)); commit(); renderTimeline(); renderProps(); seek(T); };
    num('#kIn', 'in'); num('#kOut', 'out');
    if ($('#kVol')) { $('#kVol').oninput = e => { clip.volume = +e.target.value; }; $('#kVol').onchange = () => commit(); }
    $('#kSplit').onclick = () => splitClip(); $('#kDel').onclick = delSel;
    bindClipTools(clip); bindTrans(clip);
  } else if (curOf('txt')) {
    const t = curOf('txt'), col = (id, lbl, v) => `<div class="row"><label>${lbl}</label><input type="color" id="${id}" value="${v}"></div>`;
    el.innerHTML = `<b>🅣 Chữ / tiêu đề</b> <small class="muted">không đọc thành giọng</small>
      <textarea id="tTxt" rows="2">${esc(t.text)}</textarea>
      <div class="row"><label>Mẫu nhanh</label></div><div class="tpre">${TEXT_PRESETS.map(([n, p], i) =>
        `<button data-pre="${i}" title="${n}" style="color:${p.color};background:${p.bg_on ? p.bg : '#222'};text-shadow:${p.bg_on ? 'none' : `0 0 2px ${p.outline}`}">${n}</button>`).join('')}</div>
      <div class="row"><label>Font</label><select id="tFont">${FONTS.map(x => `<option ${x === t.font ? 'selected' : ''}>${x}</option>`).join('')}</select>
        <label><input type="checkbox" id="tB" ${t.bold ? 'checked' : ''}> <b>B</b></label><label><input type="checkbox" id="tI" ${t.italic ? 'checked' : ''}> <i>I</i></label></div>
      ${sl('tSize', 'Cỡ chữ', t.size ?? .08, .015, .4, .002)}
      ${col('tColor', 'Màu chữ', t.color || '#ffffff')}
      ${col('tOut', 'Màu viền', t.outline || '#000000')}
      ${sl('tOutW', 'Độ dày viền', t.outline_w ?? .004, 0, .02, .0005)}
      ${sl('tShadow', 'Đổ bóng', t.shadow ?? 0, 0, 6, .5)}
      <div class="row"><label>Nền chữ</label><input type="checkbox" id="tBgOn" ${t.bg_on ? 'checked' : ''}><input type="color" id="tBg" value="${t.bg || '#000000'}"></div>
      ${sl('tBgOp', 'Độ đậm nền', t.bg_op ?? .6, .1, 1, .05)}
      <div class="row"><label>Hiệu ứng</label><select id="tAnim">${Object.entries(TEXT_ANIMS).map(([k, v]) => `<option value="${k}" ${k === (t.anim || 'none') ? 'selected' : ''}>${v}</option>`).join('')}</select><button id="tPrev">▶ Xem</button></div>
      <div class="row"><label>Bắt đầu</label><input type="number" step=".1" id="tS" value="${t.start}"></div>
      <div class="row"><label>Kết thúc</label><input type="number" step=".1" id="tE" value="${t.end}"></div>
      <div class="row"><button id="tSplit">✂ Tách tại đầu phát</button><button id="tDup">⧉ Nhân bản</button><button id="tDel">🗑 Xóa</button></div>
      <small class="muted">Kéo chữ trên khung hình để di chuyển, chấm tím góc dưới để phóng to/thu nhỏ. Viền bị thay bằng khung nền khi bật "Nền chữ".</small>`;
    const live = () => { renderOverlays(); renderTimeline(); };
    const on = (id, fn, ev = 'oninput') => { const n = $(id); n[ev] = e => { fn(e.target); live(); }; n.onchange = e => { fn(e.target); commit(); live(); }; };
    on('#tTxt', n => t.text = n.value);
    on('#tFont', n => t.font = n.value); on('#tB', n => t.bold = n.checked); on('#tI', n => t.italic = n.checked);
    on('#tSize', n => t.size = +n.value); on('#tColor', n => t.color = n.value); on('#tOut', n => t.outline = n.value);
    on('#tOutW', n => t.outline_w = +n.value); on('#tShadow', n => t.shadow = +n.value);
    on('#tBgOn', n => t.bg_on = n.checked); on('#tBg', n => t.bg = n.value); on('#tBgOp', n => t.bg_op = +n.value);
    on('#tAnim', n => t.anim = n.value);
    on('#tS', n => t.start = clamp(+n.value, 0, t.end - .1)); on('#tE', n => t.end = Math.max(+n.value, t.start + .1));
    el.querySelectorAll('[data-pre]').forEach(b => b.onclick = () => { Object.assign(t, TEXT_PRESETS[+b.dataset.pre][1]); commit(); renderProps(); live(); });
    $('#tPrev').onclick = () => { seek(t.start); if (!playing) togglePlay(); };
    $('#tSplit').onclick = () => splitSel(); $('#tDel').onclick = delSel;
    $('#tDup').onclick = () => { const L = t.end - t.start, n = { ...t, id: uid(), start: t.end, end: t.end + L }; P.texts.push(n); fixOverlap('txt', n); commit(); select('txt', n.id); };
  } else if (o || f) {
    const it = o || f;
    el.innerHTML = `<b>${o ? '⭐ Sticker / ảnh phủ' : '🔊 Âm thanh hiệu ứng'}</b><div class="muted">${esc(it.name || it.path)}</div>
      <div class="row"><label>Bắt đầu</label><input type="number" step=".1" id="xS" value="${it.start}"></div>
      <div class="row"><label>Kết thúc</label><input type="number" step=".1" id="xE" value="${it.end}"></div>
      ${o ? sl('xW', 'Kích thước', o.w, .05, 1.2, .01) + sl('xOp', 'Độ trong', o.opacity ?? 1, .1, 1, .05) : sl('xVol', 'Âm lượng', f.volume ?? 1, 0, 2, .05)}
      <div class="row"><button id="xSplit">✂ Tách tại đầu phát</button><button id="xDel">🗑 Xóa</button></div>
      <small class="muted">${o ? 'Kéo trên khung hình để di chuyển, chấm cam để đổi kích thước. Kéo khối trên timeline lên/xuống để đổi lớp.' : 'Kéo khối lên/xuống để sang track âm thanh khác.'}</small>`;
    const bind = (id, k) => { const n = $(id); if (!n) return; n.oninput = e => { it[k] = +e.target.value; renderOverlays(); renderTimeline(); }; n.onchange = () => { fixOverlap(o ? 'ovl' : 'sfx', it); commit(); renderTimeline(); }; };
    bind('#xS', 'start'); bind('#xE', 'end'); bind('#xW', 'w'); bind('#xOp', 'opacity'); bind('#xVol', 'volume');
    $('#xSplit').onclick = () => splitSel(); $('#xDel').onclick = delSel;
  } else el.innerHTML = `<p class="muted">Bấm vào một khối trên timeline để chỉnh: đoạn video, câu phụ đề, lớp che, sticker, âm thanh.</p>
    <p class="muted">Kéo file từ khung 📁 Media thả xuống timeline: video/ảnh → 🎞 Video chính, ảnh → track sticker phía trên, âm thanh → track phía dưới.</p>
    <p class="muted">Phím tắt: Space phát/dừng · S tách video · Shift+S tách câu · Delete xóa · Ctrl+Z / Ctrl+Y · Ctrl + lăn chuột phóng to timeline</p>
    ${P.status === 'processing' ? '<p>⏳ App đang xử lý tự động, các câu sẽ hiện dần…</p>' : ''}
    ${P.status === 'error' ? '<p>❌ Xử lý bị lỗi.</p><button id="reBtn" class="primary">🔁 Chạy lại xử lý tự động</button>' : ''}`;
  const re = $('#reBtn'); if (re) re.onclick = async () => { await api(`api/projects/${P.id}/reprocess`, { method: 'POST' }); P.status = 'processing'; renderProps(); watchJob(); };
}

function playOriginal(s) {
  const at = srcToTl(s.start)[0]; if (at == null) return toast('Câu này nằm trong đoạn đã bị xóa khỏi timeline');
  const old = P.settings.orig_volume; P.settings.orig_volume = 1;
  origPreview = { until: at + (s.end - s.start), restore: () => { P.settings.orig_volume = old; } };
  T = at; play();
}

async function regen(s, variant = 0, quiet = false) {
  if (!s.dst?.trim()) return;
  if (!quiet) toast('⏳ Đang đọc lại câu #' + s.id, 20000);
  try {
    await flushSave();
    const r = await api(`api/projects/${P.id}/tts/${s.id}?variant=${variant}`, { method: 'POST' });
    ['audio', 'audio_dur', 'tempo', 'overflow'].forEach(k => s[k] = r[k]); delete s.tts_error;
    P._last = snap(); renderTimeline(); if (curSeg() === s) renderProps();
    if (!quiet) toast('✅ Đã đọc lại câu #' + s.id);
  } catch (e) { toast('❌ ' + e.message, 5000); }
}

// ====================== Nhân vật ======================
function renderChars() {
  $('#tab-chars').innerHTML = P.speakers.map((p, i) => `
    <div style="border:1px solid var(--line);border-radius:8px;padding:8px;display:flex;flex-direction:column;gap:6px">
      <div class="row"><input type="color" data-i="${i}" data-k="color" value="${p.color}"><input data-i="${i}" data-k="name" value="${esc(p.name)}"></div>
      <div class="row"><label>Giọng</label><select data-i="${i}" data-k="voice">${voiceOpts(p.voice)}</select><button data-try="${i}" title="Nghe thử giọng">▶</button></div>
      <div class="row"><label>Tốc độ</label><input type="range" min="-30" max="40" data-i="${i}" data-k="rate" value="${p.rate || 0}"></div>
      <div class="row"><small class="muted">${P.segments.filter(s => s.speaker === p.id).length} câu</small><span class="spacer"></span><button data-regen="${p.id}">🔄 Đọc lại tất cả</button></div>
    </div>`).join('') + `<button id="addSp">＋ Thêm nhân vật</button>
    <small class="muted">Đổi giọng của nhân vật → bấm "Đọc lại tất cả" để áp dụng cho mọi câu của người đó.</small>`;
  $('#tab-chars').querySelectorAll('[data-k]').forEach(el => el.onchange = e => {
    const p = P.speakers[e.target.dataset.i], k = e.target.dataset.k; p[k] = k === 'rate' ? +e.target.value : e.target.value;
    commit(); renderTimeline(); if (k === 'voice' || k === 'rate') toast('Bấm "Đọc lại tất cả" để áp dụng giọng mới');
  });
  $('#tab-chars').querySelectorAll('[data-try]').forEach(b => b.onclick = () => playSample(P.speakers[b.dataset.try].voice, b));
  $('#tab-chars').querySelectorAll('[data-regen]').forEach(b => b.onclick = async () => {
    const list = P.segments.filter(s => s.speaker === b.dataset.regen);
    for (let i = 0; i < list.length; i++) { toast(`⏳ Đọc lại ${i + 1}/${list.length}`, 30000); await regen(list[i], 0, true); }
    toast('✅ Xong');
  });
  $('#addSp').onclick = () => { P.speakers.push({ id: 'sp' + Date.now(), name: 'Nhân vật ' + (P.speakers.length + 1), voice: VOICES.find(v => v.lang === MI().dst)?.id, color: COLORS[P.speakers.length % COLORS.length], rate: 0 }); commit(); renderChars(); };
}

// ====================== Kiểu phụ đề ======================
const SUB_PRESETS = [
  ['Trắng viền đen', { color: '#ffffff', outline: '#000000', outline_w: .003, bg: 'none', bold: true }],
  ['Vàng viền đen', { color: '#ffe600', outline: '#000000', outline_w: .0035, bg: 'none', bold: true }],
  ['Nền đen mờ', { color: '#ffffff', bg: 'box', bg_color: '#000000', bg_op: .55, bold: false }],
  ['Nền đỏ', { color: '#ffffff', bg: 'box', bg_color: '#e0242e', bg_op: 1, bold: true }],
  ['Nền vàng', { color: '#111111', bg: 'box', bg_color: '#ffd400', bg_op: 1, bold: true }],
  ['Kính mờ', { color: '#ffffff', outline: '#000000', outline_w: .002, bg: 'blur', bg_blur: .012, bg_dark: .2, bold: true }],
];
function renderStyle() {
  const S = P.style;
  $('#tab-style').innerHTML = `
    <div class="row"><label>Font</label><select id="sFont">${FONTS.map(f => `<option ${f === S.font ? 'selected' : ''}>${f}</option>`).join('')}</select></div>
    <div class="row"><label>Cỡ chữ</label><input type="range" id="sSize" min=".015" max=".09" step=".001" value="${S.size}"></div>
    <div class="row"><label>Màu chữ</label><input type="color" id="sColor" value="${S.color}"><label style="min-width:auto">Viền</label><input type="color" id="sOut" value="${S.outline}"></div>
    <div class="row"><label>Độ dày viền</label><input type="range" id="sOw" min="0" max=".008" step=".0002" value="${S.outline_w}"></div>
    <div class="row"><label>Bóng đổ</label><input type="range" id="sSh" min="0" max="2" step=".1" value="${S.shadow}"></div>
    <div class="row"><label>In đậm</label><input type="checkbox" id="sBold" ${S.bold ? 'checked' : ''}></div>
    <div class="row"><label>Vị trí dọc</label><input type="range" id="sY" min=".05" max=".97" step=".005" value="${S.y}"></div>
    <div class="row"><label>Độ rộng dòng</label><input type="range" id="sW" min=".4" max="1" step=".01" value="${S.max_w}"></div>
    <div class="row"><label>Nền chữ</label><select id="sBg">${[['none', 'Không nền'], ['box', '▬ Hộp màu'], ['blur', '🔲 Kính mờ (che phụ đề gốc)']].map(([k, v]) => `<option value="${k}" ${k === (S.bg || 'none') ? 'selected' : ''}>${v}</option>`).join('')}</select></div>
    <div class="tpre">${SUB_PRESETS.map(([n, p], i) => `<button data-spre="${i}" style="color:${p.color};background:${p.bg === 'box' ? p.bg_color : '#222'}">${n}</button>`).join('')}</div>
    ${S.bg === 'box' ? `<div class="row"><label>Màu nền</label><input type="color" id="sBgC" value="${S.bg_color || '#000000'}"></div>
      ${sl('sBgOp', 'Độ đậm nền', S.bg_op ?? .6, .1, 1, .05)}${sl('sBgR', 'Bo góc', S.bg_round ?? .25, 0, .6, .02)}` : ''}
    ${S.bg === 'blur' ? sl('sBgBl', 'Độ mờ', S.bg_blur ?? .012, .002, .04, .001) + sl('sBgDk', 'Độ tối', S.bg_dark ?? .15, 0, .6, .01) + sl('sBgFe', 'Mềm viền', S.bg_feather ?? .3, 0, 1, .02) : ''}
    ${S.bg && S.bg !== 'none' ? sl('sBgPad', 'Lề nền', S.bg_pad ?? .45, .1, 1.2, .05) : ''}
    <small class="muted">Mẹo: kéo trực tiếp phụ đề trên khung hình để đổi vị trí. Chọn nền "Kính mờ" để tự che phụ đề gốc mà không cần thêm lớp che riêng. Khi dùng "Hộp màu" thì viền chữ được thay bằng hộp nền.</small>`;
  $('#sBg').onchange = e => { S.bg = e.target.value; commit(); renderStyle(); renderOverlays(); };
  document.querySelectorAll('[data-spre]').forEach(x => x.onclick = () => { Object.assign(S, SUB_PRESETS[+x.dataset.spre][1]); commit(); renderStyle(); renderOverlays(); });
  for (const [id, k] of [['#sBgOp', 'bg_op'], ['#sBgR', 'bg_round'], ['#sBgBl', 'bg_blur'], ['#sBgDk', 'bg_dark'], ['#sBgFe', 'bg_feather'], ['#sBgPad', 'bg_pad']])
    if ($(id)) { $(id).oninput = e => { S[k] = +e.target.value; renderOverlays(); }; $(id).onchange = () => commit(); }
  if ($('#sBgC')) { $('#sBgC').oninput = e => { S.bg_color = e.target.value; renderOverlays(); }; $('#sBgC').onchange = () => commit(); }
  const b = (id, k, f = v => v) => { $(id).oninput = e => { S[k] = f(e.target.type === 'checkbox' ? e.target.checked : e.target.value); renderOverlays(); }; $(id).onchange = () => commit(); };
  b('#sFont', 'font'); b('#sSize', 'size', Number); b('#sColor', 'color'); b('#sOut', 'outline'); b('#sOw', 'outline_w', Number);
  b('#sSh', 'shadow', Number); b('#sBold', 'bold'); b('#sY', 'y', Number); b('#sW', 'max_w', Number);
}

// ====================== Âm lượng ======================
function renderAudio() {
  const st = P.settings;
  $('#tab-audio').innerHTML = `
    ${sl('aO', 'Video gốc', st.orig_volume, 0, 1.5, .05)}
    ${sl('aV', MI().dst === 'vi' ? 'Giọng Việt' : 'Giọng Anh', st.voice_volume, 0, 2, .05)}
    <small class="muted">Âm lượng từng câu chỉnh ở tab Thuộc tính, từng đoạn video khi chọn đoạn đó. Nút 🔇 ở đầu track để tắt tiếng cả track.</small>`;
  const b = (id, k) => { $(id).oninput = e => { st[k] = +e.target.value; }; $(id).onchange = () => commit(); };
  b('#aO', 'orig_volume'); b('#aV', 'voice_volume');
}

// ====================== Tab Khung hình ======================
function setRatio(key) {
  const cv = P.canvas, r = RATIOS.find(x => x[0] === key); if (!r) return;
  const [w, h] = key === 'src' ? [P.video.width, P.video.height] : [r[2], r[3]];
  const was = Math.sign(cv.w - cv.h), now = Math.sign(w - h);
  cv.w = w; cv.h = h;
  if (was !== now) {               // đổi chiều khung -> cỡ chữ + vị trí phụ đề về mặc định của khung mới
    Object.assign(P.style, now < 0 ? { size: .034, y: .72 } : now > 0 ? { size: .055, y: .88 } : { size: .045, y: .82 });
    renderStyle();
  }
  commit(); layoutStage(); renderCanvasTab();
}
function renderCanvasTab() {
  if (!P) return;
  const cv = P.canvas, cur = ratioKey();
  $('#ratioSel').innerHTML = RATIOS.map(r => `<option value="${r[0]}" ${r[0] === cur ? 'selected' : ''}>${r[0] === 'src' ? `Gốc ${P.video.width}×${P.video.height}` : r[1]}</option>`).join('') + (cur === 'custom' ? `<option selected>${cv.w}×${cv.h}</option>` : '');
  $('#tab-canvas').innerHTML = `
    <b>Khung hình video xuất</b>
    <div class="ratios">${RATIOS.map(r => { const [w, h] = r[0] === 'src' ? [P.video.width, P.video.height] : [r[2], r[3]], k = 26 / Math.max(w, h);
      return `<button data-ratio="${r[0]}" class="${r[0] === cur ? 'on' : ''}"><i style="width:${w * k}px;height:${h * k}px"></i>${r[1]}<small class="muted">${w}×${h}</small></button>`; }).join('')}</div>
    <b>Cách lấp khung</b>
    <div class="fits">${FITS.map(f => `<button data-fit="${f[0]}" class="${cv.fit === f[0] ? 'on' : ''}">${f[1]}</button>`).join('')}</div>
    ${sl('zZoom', 'Phóng to', cv.zoom ?? 1, .5, 3, .01)}
    ${sl('zOx', 'Dịch ngang', cv.ox || 0, -1, 1, .005)}
    ${sl('zOy', 'Dịch dọc', cv.oy || 0, -1, 1, .005)}
    <div class="row"><button id="zReset">↺ Đặt lại vị trí</button></div>
    <small class="muted">Kéo trực tiếp video trên khung xem trước để dịch vị trí. Áp dụng cho các đoạn video gốc; đoạn chèn (meme, ảnh) tự căn giữa.
    Lớp che luôn bám theo video gốc, phụ đề và sticker đặt theo khung mới.</small>`;
  $('#tab-canvas').querySelectorAll('[data-ratio]').forEach(b => b.onclick = () => setRatio(b.dataset.ratio));
  $('#tab-canvas').querySelectorAll('[data-fit]').forEach(b => b.onclick = () => { cv.fit = b.dataset.fit; commit(); renderOverlays(); renderCanvasTab(); });
  const bind = (id, k) => { $(id).oninput = e => { cv[k] = +e.target.value; renderOverlays(); }; $(id).onchange = () => commit(); };
  bind('#zZoom', 'zoom'); bind('#zOx', 'ox'); bind('#zOy', 'oy');
  $('#zReset').onclick = () => { Object.assign(cv, { zoom: 1, ox: 0, oy: 0 }); commit(); renderOverlays(); renderCanvasTab(); };
}
$('#ratioSel').onchange = e => setRatio(e.target.value);

// ====================== Bố cục: thu gọn khung + thanh chia kéo được ======================
// Mũi tên đóng / mở theo hướng bảng: trái (Media), phải (Thuộc tính), dưới (Timeline).
const CHEV = d => `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="${d}"/></svg>`;
const ARROW = { left: CHEV('m15 6-6 6 6 6'), right: CHEV('m9 6 6 6-6 6'), down: CHEV('m6 9 6 6 6-6'), up: CHEV('m6 15 6-6 6 6') };
const paneDir = p => p.id === 'paneTimeline' ? ['down', 'up'] : p.id === 'paneProps' ? ['right', 'left'] : ['left', 'right'];   // [đang mở, đã đóng]
const LAYOUT_KEY = 'reup.layout.v1';
let LAYOUT = {};
try { LAYOUT = JSON.parse(localStorage.getItem(LAYOUT_KEY)) || {}; } catch { LAYOUT = {}; }
const saveLayout = () => { try { localStorage.setItem(LAYOUT_KEY, JSON.stringify(LAYOUT)); } catch { } };
const isVertical = pane => !pane.classList.contains('side');
function applyPane(pane) {
  const st = LAYOUT[pane.id] || {}, size = st.size || +pane.dataset.default;
  pane.style[isVertical(pane) ? 'height' : 'width'] = size + 'px';
  pane.classList.toggle('collapsed', !!st.collapsed);
  const b = pane.querySelector('.pbtn');
  const [o, c] = paneDir(pane);
  b.innerHTML = ARROW[st.collapsed ? c : o]; b.title = st.collapsed ? 'Mở lại bảng' : 'Đóng bảng';
}
function afterLayout() { layoutStage(); if (P) renderTimeline(); }
function togglePane(id) {
  const st = LAYOUT[id] ||= {}; st.collapsed = !st.collapsed; saveLayout();
  applyPane(document.getElementById(id)); afterLayout();
}
document.querySelectorAll('.pane[data-default]').forEach(p => {
  applyPane(p);
  p.querySelector('.pbtn').onclick = () => togglePane(p.id);
  p.querySelector('.phead b').ondblclick = () => togglePane(p.id);
  p.querySelector('.phead b').onclick = () => p.classList.contains('collapsed') && togglePane(p.id);
  // bảng bên đã đóng: cả dải mép bấm được để mở lại
  if (p.classList.contains('side')) p.addEventListener('click', e => { if (p.classList.contains('collapsed') && !e.target.closest('.pbtn')) togglePane(p.id); });
});
document.querySelectorAll('.split').forEach(sp => {
  const pane = document.getElementById(sp.dataset.pane), dir = +sp.dataset.dir, vert = sp.classList.contains('h');
  sp.addEventListener('pointerdown', e => {
    e.preventDefault();
    const st = LAYOUT[pane.id] ||= {};
    if (st.collapsed) { st.collapsed = false; applyPane(pane); }
    const start = vert ? pane.offsetHeight : pane.offsetWidth, p0 = vert ? e.clientY : e.clientX;
    const max = vert ? innerHeight * .75 : innerWidth * .45, min = vert ? 90 : 200;
    sp.classList.add('drag'); document.body.classList.add('resizing', vert ? 'h' : 'v');
    drag(ev => {
      const size = clamp(start + ((vert ? ev.clientY : ev.clientX) - p0) * dir, min, max);
      pane.style[vert ? 'height' : 'width'] = size + 'px'; st.size = Math.round(size); layoutStage();
    }, () => { sp.classList.remove('drag'); document.body.classList.remove('resizing', 'h', 'v'); saveLayout(); afterLayout(); });
  });
  sp.ondblclick = () => { LAYOUT[pane.id] = {}; saveLayout(); applyPane(pane); afterLayout(); };
});

// ====================== Khung Media ======================
async function renderMedia() {
  if (!P) return;
  try { MEDIA = await api(`api/projects/${P.id}/media`); } catch { MEDIA = []; }
  const icon = { video: '🎬', audio: '🎵', image: '🖼' };
  $('#mediaList').innerHTML = MEDIA.map(m => `
    <div class="mitem" draggable="true" data-path="${esc(m.path)}" title="${esc(m.name)} – kéo xuống timeline">
      <div class="mthumb" style="${m.thumb ? `background-image:url('${m.thumb}')` : ''}">${m.thumb ? '' : icon[m.kind] || '📄'}
        ${m.duration ? `<span class="dur">${fmt(m.duration)}</span>` : ''}${m.used ? '<span class="used">✓ đang dùng</span>' : ''}
        ${m.path.startsWith('media/') ? `<button class="mdel" data-mdel="${esc(m.path)}" title="Xóa khỏi dự án">✕</button>` : ''}</div>
      <div class="mname">${esc(m.name)}</div></div>`).join('') || '<p class="muted" style="grid-column:1/-1">Chưa có file.</p>';
}
$('#mediaList').addEventListener('click', async e => {
  const p = e.target.dataset.mdel; if (!p) return;
  if (!confirm('Xóa file này khỏi dự án?')) return;
  try { await api(`api/projects/${P.id}/media?path=${encodeURIComponent(p)}`, { method: 'DELETE' }); renderMedia(); }
  catch (err) { toast('❌ ' + err.message, 4000); }
});
$('#mediaInput').onchange = async e => {
  for (const f of e.target.files) {
    const fd = new FormData(); fd.append('file', f); toast('⏳ Đang nhập ' + f.name, 30000);
    const r = await fetch(`api/projects/${P.id}/media`, { method: 'POST', body: fd });
    toast(r.ok ? '✅ Đã nhập ' + f.name : '❌ Nhập lỗi ' + f.name);
  }
  e.target.value = ''; renderMedia();
};

// ====================== Thanh kéo + ô số đồng bộ ======================
const UNITS = {
  pRate: [1, '%'], rate: [1, '%'], pVol: [100, '%'], aO: [100, '%'], aV: [100, '%'], kVol: [100, '%'], xVol: [100, '%'],
  cBlur: [1000, ''], cDark: [100, '%'], cFea: [100, '%'], xW: [100, '%'], xOp: [100, '%'],
  sSize: [1000, ''], sOw: [1000, ''], sSh: [10, ''], sY: [100, '%'], sW: [100, '%'],
  zZoom: [100, '%'], zOx: [100, '%'], zOy: [100, '%'],
};
function numify(root) {
  root.querySelectorAll('input[type=range]').forEach(r => {
    if (r._num) return;
    const [mul, unit] = UNITS[r.id || r.dataset.k] || [1, ''];
    if (r.nextElementSibling?.tagName === 'SPAN') r.nextElementSibling.remove();
    const step = (+r.step || 1) * mul, dec = Math.max(0, -Math.floor(Math.log10(step) + 1e-9));
    const show = v => (+v * mul).toFixed(dec);
    const box = document.createElement('span'); box.className = 'num';
    const n = document.createElement('input');
    Object.assign(n, { type: 'number', step, min: +r.min * mul, max: +r.max * mul, value: show(r.value) });
    box.append(n); if (unit) box.append(unit); r.after(box); r._num = n;
    r.addEventListener('input', () => n.value = show(r.value));
    r.addEventListener('change', () => n.value = show(r.value));
    n.addEventListener('input', () => {
      if (n.value === '' || isNaN(+n.value)) return;
      r.value = clamp(+n.value / mul, +r.min, +r.max); r.dispatchEvent(new Event('input'));
    });
    n.addEventListener('change', () => { n.value = show(r.value); r.dispatchEvent(new Event('change')); });
    n.addEventListener('keydown', e => e.stopPropagation());
  });
}
new MutationObserver(() => numify($('.panel'))).observe($('.panel'), { childList: true, subtree: true });

function showTab(n) { document.querySelectorAll('.tabs button').forEach(b => b.classList.toggle('on', b.dataset.tab === n)); document.querySelectorAll('.tab').forEach(t => t.hidden = t.id !== 'tab-' + n); }
document.querySelectorAll('.tabs button').forEach(b => b.onclick = () => showTab(b.dataset.tab));
function renderAll() { P._last = snap(); $('#extractSubsBtn').hidden = !P.blank; renderTimeline(); renderOverlays(); renderProps(); renderChars(); renderStyle(); renderAudio(); renderCanvasTab(); }

addEventListener('keydown', e => {
  if ($('#editor').hidden || /INPUT|TEXTAREA|SELECT/.test(document.activeElement.tagName)) return;
  if (e.code === 'Space') { e.preventDefault(); togglePlay(); }
  else if (e.ctrlKey && e.key.toLowerCase() === 'z') { e.preventDefault(); undo(); }
  else if (e.ctrlKey && e.key.toLowerCase() === 'g') { e.preventDefault(); e.shiftKey ? ungroupSel() : groupSel(); }
  else if (e.key === 'Escape' && multi.length) { multi = []; renderTimeline(); }
  else if (e.ctrlKey && e.key.toLowerCase() === 'y') { e.preventDefault(); redo(); }
  else if (e.key === 'Delete') delSel();
  else if (e.key.toLowerCase() === 's' && e.shiftKey) splitSeg();
  else if (e.key.toLowerCase() === 's') splitSel(e.altKey);
  else if (e.key === 'ArrowLeft') seek(T - (e.shiftKey ? 1 : 1 / 30));
  else if (e.key === 'ArrowRight') seek(T + (e.shiftKey ? 1 : 1 / 30));
});

// ====================== Xuất video ======================
// ====================== Hộp thoại xuất video ======================
const EXP_PRESETS = {
  tiktok: { height: 1080, fps: 30, quality: 'high', format: 'mp4', abitrate: 192 },
  youtube: { height: 1080, fps: 0, quality: 'best', format: 'mp4', abitrate: 320 },
  reels: { height: 1080, fps: 30, quality: 'medium', format: 'mp4', abitrate: 128 },
  zalo: { height: 720, fps: 30, quality: 'low', format: 'mp4', abitrate: 128 },
};
const EXP_IDS = { height: 'expHeight', fps: 'expFps', quality: 'expQuality', format: 'expFormat', speed: 'expSpeed', abitrate: 'expAbr' };
function expRead() {
  const o = Object.fromEntries(Object.entries(EXP_IDS).map(([k, id]) => [k, $('#' + id).value]));
  ['height', 'fps', 'abitrate'].forEach(k => o[k] = +o[k]);
  return { ...o, name: $('#expName').value.trim(), burn_subs: $('#expBurn').checked, srt: $('#expSrt').checked, loudnorm: $('#expLoud').checked };
}
function expWrite(o) { for (const [k, id] of Object.entries(EXP_IDS)) if (o[k] != null) $('#' + id).value = String(o[k]); expEstimate(); }
function expEstimate() {
  const o = expRead(), dur = (P.clips || []).reduce((a, c) => a + clipLen(c), 0);
  const h = o.height || P.canvas?.h || 1080, w = h * ((P.canvas?.w || 16) / (P.canvas?.h || 9));
  const bpp = { low: .045, medium: .07, high: .1, best: .16 }[o.quality] * (o.format === 'hevc' ? .6 : o.format === 'webm' ? .7 : 1);
  const vbr = o.format === 'mp3' ? 0 : w * h * (o.fps || 30) * bpp;
  const mb = dur * (vbr + o.abitrate * 1000) / 8 / 1048576;
  $('#expEstimate').textContent = `⏱ ${fmt(dur)} · ước tính ~${mb < 1 ? mb.toFixed(1) : Math.round(mb)} MB · lưu vào thư mục exports/`;
}
$('#expPresets').onclick = e => {
  const b = e.target.closest('button'); if (!b) return;
  $$('#expPresets button').forEach(x => x.classList.toggle('on', x === b)); expWrite(EXP_PRESETS[b.dataset.p]);
};
$('#exportDlg').oninput = expEstimate;
$('#exportBtn').onclick = () => {
  let saved = {}; try { saved = JSON.parse(localStorage.getItem('exportOpts') || '{}'); } catch {}
  expWrite({ height: 0, fps: 0, quality: 'high', format: 'mp4', speed: 'fast', abitrate: 192, ...saved });
  if (saved.burn_subs != null) $('#expBurn').checked = saved.burn_subs;
  $('#expSrt').checked = !!saved.srt; $('#expLoud').checked = !!saved.loudnorm;
  $('#expName').value = (P.name || 'video').replace(/[\\/:*?"<>|#%&]/g, '').trim();
  $$('#expPresets button').forEach(x => x.classList.remove('on'));
  expEstimate(); $('#exportDlg').showModal();
};
$('#exportDlg').onclose = async () => {
  if ($('#exportDlg').returnValue !== 'ok') return;
  const o = expRead();
  try { const { name, ...keep } = o; localStorage.setItem('exportOpts', JSON.stringify(keep)); } catch {}
  try {
    await flushSave(); await api(`api/projects/${P.id}/export`, { method: 'POST', body: JSON.stringify(o) });
    $('#downloadLink').hidden = true; $('#openExportBtn') && ($('#openExportBtn').hidden = true); toast('⏳ Bắt đầu xuất video'); watchJob();
  } catch (e) { toast('❌ ' + e.message, 5000); }
};

loadHome().then(() => { const id = new URLSearchParams(location.search).get('p'); if (id) { history.replaceState(null, '', location.pathname); openProject(id); } });

/* Bigspy AI Studio: Reup Douyin chỉ còn phần TẠO (tải video -> nhận giọng, dịch, đọc giọng). Chỉnh sửa & xuất làm trong Studio chung:
   dự án xử lý xong tự mở Studio, mở dự án cũ cũng vào Studio. */
async function goStudio(id, btn) {
  const b = btn || $('#studioBtn');
  if (b) { b.disabled = true; b.textContent = 'Đang mở Studio…'; }
  try {
    if (P && P.id === id) await flushSave();
    const call = async (fresh) => {
      const r = await fetch(`/api/reup/${id}/studio`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ fresh }) });
      const j = await r.json(); if (!r.ok) throw new Error(j.detail || 'Lỗi'); return j;
    };
    let j = await call(false);
    if (j.stale && confirm('Dự án này đã được mở trong Studio trước đó, nhưng bạn đã sửa thêm ở bản Reup Douyin.\n\nOK = chuyển lại thành dự án Studio mới (theo bản hiện tại)\nHuỷ = mở dự án Studio cũ')) j = await call(true);
    if (j.notes) alert(j.notes);
    location.href = `/editor?id=${j.id}`;
  } catch (e) { toast('Mở trong Studio lỗi: ' + e.message); if (b) { b.disabled = false; b.textContent = '🎬 Mở trong Studio'; } }
}
$('#studioBtn').onclick = () => { if (!P) return; if (P.status === 'processing') return toast('Dự án đang xử lý – xong sẽ tự mở trong Studio'); goStudio(P.id); };

const _openEditor = openProject;
let studioWatch;
openProject = async function (id) {
  const p = await api('api/projects/' + id);
  if (p.status !== 'processing') return goStudio(id);
  await _openEditor(id);                         // đang xử lý: xem tiến độ ở đây, xong tự chuyển sang Studio
  toast('Đang xử lý – xong sẽ tự mở trong Studio để chỉnh sửa và xuất', 6000);
  clearInterval(studioWatch);
  studioWatch = setInterval(async () => {
    const q = await api('api/projects/' + id).catch(() => null);
    if (!q || q.status === 'processing') return;
    clearInterval(studioWatch);
    if (q.job?.error) return toast('Xử lý lỗi: ' + q.job.error, 8000);
    goStudio(id);
  }, 3000);
};
// dự án trống: dựng thẳng trong Studio (trang tổng quan mở sẵn hộp "Dự án mới")
$('#newBlankBtn').onclick = () => { location.href = '/?new=1'; };
