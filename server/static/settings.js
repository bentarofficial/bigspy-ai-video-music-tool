// Cài đặt chung của Bigspy AI Studio – một bảng duy nhất cho cả app, mở từ nút ⚙ trên thanh tab.
// Dòng "Dùng cho: …" dưới mỗi mục được tạo tự động từ khai báo `uses` của từng công cụ trong tabs.js:
// thêm công cụ mới hoặc cho công cụ dùng thêm một kết nối thì chỉ cần sửa `uses` ở đó, không sửa file này.
(() => {
  if (window.openStudioSettings) return;
  const TABS = (window.STUDIO && window.STUDIO.tabs) || [];
  const api = (u, o) => fetch(u, o).then(async r => { if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || r.statusText); return r.json(); });
  const vcall = (name, ...args) => api('/voice/api/' + name, {method: 'POST', headers: {'content-type': 'application/json'}, body: JSON.stringify(args)})
    .then(r => { if (!r || !r.ok) throw new Error((r && r.error) || 'Lỗi Voice Studio'); return r; });
  const fmtBytes = b => b >= 1e9 ? (b / 1e9).toFixed(1).replace('.', ',') + ' GB' : b >= 1e6 ? Math.round(b / 1e6) + ' MB' : Math.round(b / 1e3) + ' KB';
  const changed = (what) => window.dispatchEvent(new CustomEvent('studio-settings-changed', {detail: what}));

  function usesText(key) {
    if (key === 'all') return 'Dùng cho: toàn bộ app';
    const names = TABS.filter(t => (t.uses || []).includes(key)).map(t => t.name);
    return names.length ? 'Dùng cho: ' + names.join(', ') : 'Chưa công cụ nào dùng';
  }
  const U = (key) => `<div class="s-uses" data-uses="${key}"></div>`;

  const css = `#stSet{position:fixed;inset:0;z-index:100000;padding:24px;background:rgba(0,0,0,.55);display:grid;place-items:center;font:13px/1.45 "Inter","Segoe UI",system-ui,sans-serif;color:#e6e6e9}
#stSet[hidden]{display:none}#stSet [hidden]{display:none!important}
#stSet .sdlg{width:min(880px,100%);height:min(660px,100%);background:#151518;border:1px solid rgba(255,255,255,.08);border-radius:14px;box-shadow:0 20px 60px rgba(0,0,0,.6);display:grid;grid-template-columns:200px 1fr;grid-template-rows:auto 1fr;overflow:hidden}
#stSet .shead{grid-column:1/-1;display:flex;align-items:center;justify-content:space-between;padding:14px 18px;border-bottom:1px solid rgba(255,255,255,.08)}#stSet .shead b{font-size:15px}
#stSet .sclose{background:none;border:0;color:#9b9ba4;font-size:16px;cursor:pointer;padding:4px 8px;border-radius:6px}#stSet .sclose:hover{background:rgba(255,255,255,.08);color:#fff}
#stSet .snav{padding:10px;border-right:1px solid rgba(255,255,255,.08);display:flex;flex-direction:column;gap:2px;overflow:auto}
#stSet .snav button{display:flex;align-items:center;gap:10px;width:100%;text-align:left;padding:8px 10px;border-radius:8px;background:none;border:0;color:#e6e6e9;font:inherit;cursor:pointer}
#stSet .snav button span{width:18px;text-align:center}#stSet .snav button:hover{background:rgba(255,255,255,.05)}#stSet .snav button.on{background:rgba(255,255,255,.1)}
#stSet .sbody{overflow:auto;padding:18px 24px}#stSet h2{font-size:15px;margin:0 0 4px;text-transform:none;letter-spacing:0;color:#e6e6e9;font-weight:600}#stSet .ssub{color:#66666e;font-size:12px;margin:0 0 14px}
#stSet .svc{max-width:540px;padding:14px 0;border-top:1px solid rgba(255,255,255,.08)}
#stSet .svc-top{display:flex;align-items:center;gap:9px}
#stSet .svc-ic{width:28px;height:28px;border-radius:8px;background:#1f1f23;display:grid;place-items:center;font-size:13px;flex:none;overflow:hidden}
#stSet .svc-ic img{width:28px;height:28px;object-fit:cover}
#stSet .svc-name{flex:1;min-width:0}#stSet .svc-name b{display:block;font-size:12.5px}#stSet .svc-name small{display:block;color:#66666e;font-size:11px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
#stSet .s-uses{margin-top:7px;font-size:11px;color:#8b7bff}
#stSet .pill{font-size:10.5px;font-weight:600;padding:2px 8px;border-radius:99px;white-space:nowrap;background:rgba(255,255,255,.06);color:#9b9ba4}
#stSet .pill.on{color:#4ade80}#stSet .pill.on::before{content:"● "}#stSet .pill.warn{background:rgba(255,255,255,.12);color:#d4a72c}
#stSet input{background:#0e0e10;color:#e6e6e9;border:1px solid rgba(255,255,255,.14);border-radius:8px;padding:7px 9px;font:inherit;width:100%;box-sizing:border-box}
#stSet .inline{display:flex;gap:6px;margin-top:9px}#stSet .inline input{flex:1}
#stSet button.b{background:#f2f2f2;color:#111;border:1px solid #f2f2f2;border-radius:8px;padding:7px 12px;font:inherit;font-weight:600;cursor:pointer}
#stSet button.ghost{background:rgba(255,255,255,.04);border:1px solid rgba(255,255,255,.14);color:#e6e6e9;font-weight:400}
#stSet button.ghost:hover{background:rgba(255,255,255,.08)}#stSet button.danger{color:#f87171}
#stSet button:disabled{opacity:.5;cursor:default}
#stSet .svc>button.b{width:100%;margin-top:9px}
#stSet .hint{color:#66666e;font-size:11px;margin-top:8px}#stSet .hint a{color:#e68ef0}
#stSet .seg{display:inline-flex;gap:4px;margin-top:9px;flex-wrap:wrap}#stSet .seg button{background:transparent;color:#9b9ba4;border:1px solid rgba(255,255,255,.14);border-radius:8px;padding:6px 12px;font:inherit;cursor:pointer}
#stSet .seg button.on{background:rgba(139,123,255,.16);border-color:#8b7bff;color:#fff}
#stSet .row2{display:flex;gap:6px;margin-top:9px;flex-wrap:wrap}
@media (max-width:640px){#stSet .sdlg{grid-template-columns:1fr;grid-template-rows:auto auto 1fr}#stSet .snav{flex-direction:row;border-right:0;border-bottom:1px solid rgba(255,255,255,.08);overflow-x:auto}#stSet .snav button{white-space:nowrap;width:auto}}`;

  const html = `<div class="sdlg" role="dialog" aria-label="Cài đặt">
 <div class="shead"><b>Cài đặt</b><button type="button" class="sclose" data-x title="Đóng (Esc)">✕</button></div>
 <nav class="snav">
  <button type="button" data-sec="general"><span>⚙</span>Chung</button>
  <button type="button" data-sec="ai"><span>🧠</span>Dịch vụ AI</button>
  <button type="button" data-sec="stock"><span>🖼</span>Kho cảnh quay</button>
  <button type="button" data-sec="social"><span>📤</span>Mạng xã hội</button>
  <button type="button" data-sec="voice"><span>🎙</span>Giọng đọc</button>
  <button type="button" data-sec="storage"><span>🧹</span>Lưu trữ</button>
  <button type="button" data-sec="about"><span>⬆</span>Phiên bản</button>
 </nav>
 <div class="sbody">
  <section class="ssec" data-sec="general" hidden><h2>Chung</h2><p class="ssub">Áp dụng cho cả app.</p>
   <div class="svc"><div class="svc-top"><span class="svc-ic">🌐</span><div class="svc-name"><b>Ngôn ngữ</b><small>Ngôn ngữ giao diện</small></div></div>
    <div class="seg" id="stLang"><button type="button" data-v="vi">Tiếng Việt</button><button type="button" data-v="en">English</button></div>${U('all')}</div>
   <div class="svc"><div class="svc-top"><span class="svc-ic">🌓</span><div class="svc-name"><b>Giao diện</b><small>Tối, sáng hoặc theo Windows</small></div></div>
    <div class="seg" id="stTheme"><button type="button" data-v="dark">Tối</button><button type="button" data-v="light">Sáng</button><button type="button" data-v="system">Theo Windows</button></div>${U('all')}</div>
  </section>
  <section class="ssec" data-sec="ai" hidden><h2>Dịch vụ AI</h2><p class="ssub">Model AI chạy bằng gói Claude / ChatGPT đang đăng nhập trên máy.</p>
   <div class="svc"><div class="svc-top"><span class="svc-ic">🧠</span><div class="svc-name"><b>Claude CLI</b><small id="stClSub"></small></div><span class="pill" id="stClPill"></span></div>
    <button type="button" class="b" id="stClBtn"></button>${U('ai')}</div>
   <div class="svc"><div class="svc-top"><span class="svc-ic">🤖</span><div class="svc-name"><b>ChatGPT Codex CLI</b><small id="stCxSub"></small></div><span class="pill" id="stCxPill"></span></div>
    <button type="button" class="b" id="stCxBtn"></button>${U('ai')}</div>
  </section>
  <section class="ssec" data-sec="stock" hidden><h2>Kho cảnh quay</h2><p class="ssub">Nguồn video miễn phí bản quyền.</p>
   <div class="svc"><div class="svc-top"><span class="svc-ic">🖼</span><div class="svc-name"><b>Pixabay</b><small id="stPixSub"></small></div><span class="pill" id="stPixPill"></span></div>
    <div class="inline" id="stPixForm"><input id="stPix" placeholder="Dán API key…"><button type="button" class="b" id="stPixSave">Kết nối</button></div>
    <div class="hint" id="stPixHint">Key miễn phí: pixabay.com/api/docs</div>
    <button type="button" class="b ghost danger" id="stPixOff">Huỷ kết nối</button>${U('pixabay')}</div>
  </section>
  <section class="ssec" data-sec="social" hidden><h2>Mạng xã hội</h2><p class="ssub">Kết nối tài khoản để đăng video thẳng từ app.</p>
   <div class="svc"><div class="svc-top"><span class="svc-ic" id="stTtIc">🎬</span><div class="svc-name"><b>TikTok</b><small id="stTtSub"></small></div><span class="pill" id="stTtPill"></span></div>
    <div id="stTtSecret"><input id="stTtKey" placeholder="Client Key" autocomplete="off" style="margin-top:9px">
     <div class="inline"><input id="stTtSec" type="password" placeholder="Client Secret" autocomplete="off"><button type="button" class="b" id="stTtSaveSec">Lưu</button></div>
     <div class="hint">Chưa có key? <a href="https://bentarofficial.github.io/bigspy-ai-video-music-tool/tiktok-guide.html" target="_blank" rel="noopener">Xem hướng dẫn lấy key TikTok</a></div></div>
    <button type="button" class="b" id="stTtConnect">Kết nối TikTok</button>
    <div id="stTtTagsRow"><div class="hint">Hashtag luôn thêm vào cuối caption. TikTok chỉ cho tối đa 5 hashtag — để 2–3 tag cố định thì AI còn chỗ chọn thêm tag hợp bài:</div>
     <div class="inline"><input id="stTtTags" placeholder="Hashtag luôn thêm, vd: #bentarmusic"><button type="button" class="b ghost" id="stTtSaveTags">Lưu</button></div></div>
    <button type="button" class="b ghost danger" id="stTtOff">Huỷ kết nối</button>
    <button type="button" class="b ghost" id="stTtReset">Đổi Client Key / Secret</button>${U('tiktok')}</div>
  </section>
  <section class="ssec" data-sec="voice" hidden><h2>Giọng đọc</h2><p class="ssub">Thiết lập của engine giọng đọc chạy trên máy.</p>
   <div class="svc"><div class="svc-top"><span class="svc-ic">💾</span><div class="svc-name"><b>Định dạng mặc định khi tải về</b><small>Có thể đổi nhanh ở cột phải của Studio</small></div></div>
    <div class="seg" id="stFmt"><button type="button" data-v="mp3">MP3</button><button type="button" data-v="wav">WAV</button></div>${U('voice')}</div>
   <div class="svc"><div class="svc-top"><span class="svc-ic">⚡</span><div class="svc-name"><b>Bộ nhớ đệm giọng đọc</b><small id="stVCache">…</small></div></div>
    <button type="button" class="b ghost" id="stVClear">Dọn ngay</button>
    <div class="hint">Giúp nghe lại và đổi tốc độ tức thì; tự dọn file cũ hơn 30 ngày hoặc khi quá 2 GB.</div>${U('voice')}</div>
   <div class="svc"><div class="svc-top"><span class="svc-ic">📁</span><div class="svc-name"><b>Thư mục dữ liệu &amp; nhật ký lỗi</b><small id="stVDir"></small></div></div>
    <div class="row2"><button type="button" class="b ghost" data-open="outputs">File đã tạo</button><button type="button" class="b ghost" data-open="data">Dữ liệu</button><button type="button" class="b ghost" data-open="logs">Thư mục log</button></div>${U('voice')}</div>
  </section>
  <section class="ssec" data-sec="storage" hidden><h2>Lưu trữ</h2><p class="ssub">Dung lượng app dùng trên máy bạn.</p>
   <div class="svc"><div class="svc-top"><span class="svc-ic">🧹</span><div class="svc-name"><b>Clip đã tải</b><small id="stClips">…</small></div></div>
    <button type="button" class="b ghost" id="stClipClean">Dọn dẹp</button>
    <div class="hint">Xoá các clip Pixabay đã tải về để giải phóng ổ đĩa. Video đã làm không bị ảnh hưởng; mở lại dự án trong Editor thì app tự tải lại clip cần dùng.</div>${U('pixabay')}</div>
  </section>
  <section class="ssec" data-sec="about" hidden><h2>Phiên bản</h2><p class="ssub">Cập nhật app lên bản mới nhất.</p>
   <div class="svc"><div class="svc-top"><span class="svc-ic">⬆</span><div class="svc-name"><b>Bigspy AI Studio</b><small id="stVer"></small></div><span class="pill" id="stUpdPill"></span></div>
    <button type="button" class="b ghost" id="stUpdCheck">Kiểm tra cập nhật</button>
    <button type="button" class="b" id="stUpdBtn" hidden>Cập nhật ngay</button>${U('all')}</div>
  </section>
 </div>
</div>`;

  const st = document.createElement('style'); st.textContent = css; document.head.appendChild(st);
  const pop = document.createElement('div'); pop.id = 'stSet'; pop.hidden = true; pop.innerHTML = html;
  document.body.appendChild(pop);
  const $ = (s) => pop.querySelector(s);
  pop.querySelectorAll('[data-uses]').forEach(el => el.textContent = usesText(el.dataset.uses));

  // ---------- mở / đóng ----------
  const LOADERS = {ai: loadKeys, stock: loadKeys, social: loadTikTok, voice: loadVoice, storage: loadClips, general: loadGeneral};
  function showSec(k) {
    if (!$(`.ssec[data-sec="${k}"]`)) k = 'general';
    pop.querySelectorAll('.ssec').forEach(x => x.hidden = x.dataset.sec !== k);
    pop.querySelectorAll('.snav button').forEach(b => b.classList.toggle('on', b.dataset.sec === k));
    try { localStorage.setItem('setSec', k); } catch {}
    (LOADERS[k] || (() => {}))();
  }
  pop.querySelectorAll('.snav button').forEach(b => b.onclick = () => showSec(b.dataset.sec));
  const close = () => { pop.hidden = true; if (location.hash === '#settings') history.replaceState(null, '', location.pathname + location.search); };
  $('[data-x]').onclick = close;
  pop.addEventListener('mousedown', e => { if (e.target === pop) close(); });
  document.addEventListener('keydown', e => { if (e.key === 'Escape' && !pop.hidden) close(); });
  window.openStudioSettings = (sec) => {
    let k = sec; if (!k) { try { k = localStorage.getItem('setSec'); } catch {} }
    pop.hidden = false; showSec(k || 'general');
  };

  // ---------- Chung: ngôn ngữ & giao diện (lưu ở prefs của app, còn sau khi khởi động lại) ----------
  let prefs = {};
  async function loadGeneral() {
    try { prefs = await api('/api/prefs'); } catch {}
    const lang = prefs.appLang || 'vi', theme = prefs.appTheme || 'dark';
    $('#stLang').querySelectorAll('button').forEach(b => b.classList.toggle('on', b.dataset.v === lang));
    $('#stTheme').querySelectorAll('button').forEach(b => b.classList.toggle('on', b.dataset.v === theme));
  }
  async function savePref(k, v) {
    try { prefs = await api('/api/prefs'); } catch {}
    prefs[k] = v;
    await api('/api/prefs', {method: 'POST', headers: {'content-type': 'application/json'}, body: JSON.stringify(prefs)});
    try { localStorage.setItem(k, v); } catch {}
  }
  const VOICE_KEY = {appLang: 'lang', appTheme: 'theme'};
  async function setGeneral(k, v) {
    try { await savePref(k, v); } catch (e) { return alert(e.message); }
    try { await vcall('save_settings', {[VOICE_KEY[k]]: v}); } catch {}  // Voice Studio đọc từ settings riêng của nó
    loadGeneral(); changed(k);
    if (location.pathname.startsWith('/voice')) location.reload();  // trang đang mở áp dụng ngay
    else applyTheme();
  }
  $('#stLang').onclick = e => { const b = e.target.closest('button'); if (b) setGeneral('appLang', b.dataset.v); };
  $('#stTheme').onclick = e => { const b = e.target.closest('button'); if (b) setGeneral('appTheme', b.dataset.v); };
  function applyTheme() {
    let t; try { t = localStorage.getItem('appTheme'); } catch {}
    t = t || 'dark';
    const dark = t === 'dark' || (t === 'system' && !matchMedia('(prefers-color-scheme: light)').matches);
    document.documentElement.dataset.appTheme = dark ? 'dark' : 'light';
  }
  applyTheme();

  // ---------- AI & Pixabay ----------
  let keys = {};
  async function loadKeys() {
    try { keys = await api('/api/settings'); } catch { return; }
    const pixOn = !!keys.PIXABAY_API_KEY;
    $('#stPixPill').textContent = pixOn ? 'Đã kết nối' : 'Chưa kết nối'; $('#stPixPill').className = 'pill' + (pixOn ? ' on' : '');
    $('#stPixSub').textContent = pixOn ? 'Key ' + keys.PIXABAY_API_KEY : 'Cần key để tải clip';
    $('#stPixForm').hidden = pixOn; $('#stPixHint').hidden = pixOn; $('#stPixOff').hidden = !pixOn;
    const cl = keys.claudeCli && keys.claudeEnabled, cx = keys.codexCli && keys.codexEnabled;
    const set = (p, on, has, sub, btn, okTxt) => {
      $(p + 'Pill').textContent = !has ? 'Không thấy' : on ? 'Đã kết nối' : 'Đã ngắt';
      $(p + 'Pill').className = 'pill' + (on ? ' on' : !has ? ' warn' : '');
      $(p + 'Sub').textContent = sub;
      $(btn).hidden = !has; $(btn).textContent = on ? 'Huỷ kết nối' : 'Kết nối';
      $(btn).className = on ? 'b ghost danger' : 'b';
    };
    set('#stCl', cl, keys.claudeCli, !keys.claudeCli ? 'Chưa cài lệnh claude' : cl ? 'Sẵn sàng' : 'Đã ngắt', '#stClBtn');
    set('#stCx', cx, keys.codexCli, !keys.codexCli ? 'Chưa cài lệnh codex' : cx ? (cl ? 'Dự phòng khi Claude lỗi' : 'Đang thay Claude') : 'Đã ngắt', '#stCxBtn');
    dot();
  }
  const toggle = (name, on) => api(`/api/settings/${name}/${on ? 'disconnect' : 'connect'}`, {method: 'POST'}).catch(e => alert(e.message)).then(() => { loadKeys(); changed('ai'); });
  $('#stClBtn').onclick = () => toggle('claude', keys.claudeCli && keys.claudeEnabled);
  $('#stCxBtn').onclick = () => toggle('codex', keys.codexCli && keys.codexEnabled);
  $('#stPixSave').onclick = async () => {
    if (!$('#stPix').value.trim()) return $('#stPix').focus();
    const fd = new FormData(); fd.set('PIXABAY_API_KEY', $('#stPix').value);
    try { await api('/api/settings', {method: 'POST', body: fd}); $('#stPix').value = ''; } catch (e) { alert(e.message); }
    loadKeys(); changed('pixabay');
  };
  $('#stPix').onkeydown = e => { if (e.key === 'Enter') { e.preventDefault(); $('#stPixSave').click(); } };
  $('#stPixOff').onclick = async () => {
    if (!confirm('Huỷ kết nối Pixabay? Key sẽ bị xoá khỏi file .env.')) return;
    try { await api('/api/settings/pixabay/disconnect', {method: 'POST'}); } catch (e) { alert(e.message); }
    loadKeys(); changed('pixabay');
  };

  // ---------- TikTok ----------
  let tt = {};
  async function loadTikTok() {
    try { tt = await api('/api/tiktok/settings'); } catch { return; }
    const on = tt.connected;
    $('#stTtPill').textContent = on ? 'Đã kết nối' : 'Chưa kết nối'; $('#stTtPill').className = 'pill' + (on ? ' on' : '');
    $('#stTtSub').textContent = on ? (tt.name || 'Tài khoản đã kết nối') : !tt.hasSecret ? 'Cần Client Key + Secret' : 'Gửi video vào hộp nháp TikTok';
    $('#stTtIc').innerHTML = on && tt.avatar ? `<img src="${tt.avatar}" alt="">` : '🎬';
    $('#stTtSecret').hidden = on || tt.hasSecret;
    if (document.activeElement !== $('#stTtKey') && !$('#stTtKey').value) $('#stTtKey').value = tt.hasSecret ? tt.clientKey : '';
    $('#stTtConnect').hidden = on || !tt.hasSecret;
    $('#stTtTagsRow').hidden = !on; $('#stTtOff').hidden = !on; $('#stTtReset').hidden = on || !tt.hasSecret;
    if (document.activeElement !== $('#stTtTags')) $('#stTtTags').value = tt.hashtags || '';
  }
  const ttPost = (body) => api('/api/tiktok/settings', {method: 'POST', headers: {'content-type': 'application/json'}, body: JSON.stringify(body)});
  const ttDone = () => { loadTikTok(); changed('tiktok'); };
  $('#stTtSaveSec').onclick = async () => {
    const k = $('#stTtKey').value.trim(), v = $('#stTtSec').value.trim();
    if (!k) return $('#stTtKey').focus(); if (!v) return $('#stTtSec').focus();
    try { await ttPost({clientKey: k, clientSecret: v}); $('#stTtSec').value = ''; } catch (e) { alert(e.message); }
    ttDone();
  };
  $('#stTtSec').onkeydown = e => { if (e.key === 'Enter') { e.preventDefault(); $('#stTtSaveSec').click(); } };
  $('#stTtSaveTags').onclick = async () => { try { await ttPost({hashtags: $('#stTtTags').value}); } catch (e) { alert(e.message); } ttDone(); };
  $('#stTtConnect').onclick = async () => {
    try { const r = await api('/api/tiktok/auth-url'); window.open(r.url, '_blank'); } catch (e) { alert(e.message); return; }
    let n = 0; const iv = setInterval(async () => { await loadTikTok(); if (tt.connected || ++n > 100) { clearInterval(iv); changed('tiktok'); } }, 3000);
  };
  $('#stTtReset').onclick = async () => { try { await ttPost({clientSecret: ''}); } catch (e) { alert(e.message); } ttDone(); };
  window.addEventListener('message', e => { if (e.data === 'tiktok-connected') ttDone(); });
  $('#stTtOff').onclick = async () => {
    if (!confirm('Huỷ kết nối TikTok? Công cụ sẽ không gửi được video nữa cho tới khi kết nối lại.')) return;
    try { await api('/api/tiktok/disconnect', {method: 'POST'}); } catch (e) { alert(e.message); }
    ttDone();
  };

  // ---------- Giọng đọc (Voice Studio) ----------
  async function loadVoice() {
    try {
      const info = await vcall('app_info');
      $('#stVDir').textContent = info.data_dir || '';
      const f = (info.settings || {}).format || 'mp3';
      $('#stFmt').querySelectorAll('button').forEach(b => b.classList.toggle('on', b.dataset.v === f));
      const c = await vcall('cache_info');
      $('#stVCache').textContent = `Đang dùng ${fmtBytes(c.bytes)} (${c.files} file)`;
    } catch { $('#stVCache').textContent = 'Chưa mở được Voice Studio'; }
  }
  $('#stFmt').onclick = async e => {
    const b = e.target.closest('button'); if (!b) return;
    try { await vcall('save_settings', {format: b.dataset.v}); } catch (err) { alert(err.message); }
    loadVoice(); changed('voice');
  };
  $('#stVClear').onclick = async () => {
    if (!confirm('Dọn bộ nhớ đệm giọng đọc?\nFile bạn đã tải về và Lịch sử không bị ảnh hưởng; lần tới các đoạn sẽ phải tạo lại.')) return;
    try { await vcall('clear_cache'); } catch (e) { alert(e.message); }
    loadVoice(); changed('voice');
  };
  pop.querySelectorAll('[data-open]').forEach(b => b.onclick = () => vcall('open_path', b.dataset.open).catch(e => alert(e.message)));

  // ---------- Lưu trữ ----------
  async function loadClips() {
    try {
      const r = await api('/api/clips');
      $('#stClips').textContent = r.count ? `${r.count} clip · ${fmtBytes(r.bytes)}` : 'Trống';
      $('#stClipClean').disabled = !r.count || r.running;
      $('#stClipClean').title = r.running ? 'Đang có video được tạo — đợi xong rồi dọn' : '';
    } catch { $('#stClips').textContent = ''; }
  }
  $('#stClipClean').onclick = async () => {
    if (!confirm(`Xoá toàn bộ clip đã tải (${$('#stClips').textContent})?\nVideo đã làm không bị ảnh hưởng. Mở lại dự án cũ trong Editor thì app sẽ tự tải lại clip cần dùng.`)) return;
    $('#stClipClean').disabled = true;
    try { const r = await api('/api/clips/cleanup', {method: 'POST'}); alert(`Đã dọn ${r.count} clip, giải phóng ${fmtBytes(r.freed)}.`); }
    catch (e) { alert(e.message); }
    loadClips();
  };

  // ---------- Phiên bản ----------
  let upd = {};
  async function getUpdate() {
    let err;
    for (let i = 0; i < 3; i++) {  // server có thể đang khởi động lại -> thử lại vài lần
      try { const r = await fetch('/api/update', {cache: 'no-store'}); if (r.ok) return await r.json(); err = 'server trả lỗi ' + r.status; }
      catch { err = 'không gọi được server'; }
      await new Promise(r => setTimeout(r, 1500));
    }
    throw new Error(err);
  }
  async function check(manual) {
    const b = $('#stUpdCheck'); b.disabled = true; b.textContent = 'Đang kiểm tra…';
    try {
      const u = upd = await getUpdate();
      $('#stVer').textContent = 'v' + u.current + (u.available ? ' → v' + u.latest : '');
      $('#stUpdPill').textContent = u.available ? 'Có bản mới' : u.latest ? 'Mới nhất' : 'Chưa rõ';
      $('#stUpdPill').className = 'pill' + (u.available ? ' warn' : u.latest ? ' on' : '');
      $('#stUpdBtn').hidden = !u.available; $('#stUpdBtn').title = u.notes || '';
      b.textContent = u.available ? 'Kiểm tra lại' : u.latest ? 'Đã là bản mới nhất · kiểm tra lại' : 'Không kết nối được GitHub · thử lại';
      b.title = u.latest ? '' : (u.error || '');
      if (manual && !u.latest) alert('Không kết nối được GitHub: ' + (u.error || ''));
    } catch (e) {
      $('#stUpdPill').textContent = 'Chưa rõ'; $('#stUpdPill').className = 'pill';
      b.textContent = 'Lỗi kiểm tra · thử lại'; b.title = e.message;
      if (manual) alert('Kiểm tra cập nhật lỗi: ' + e.message);
    }
    b.disabled = false; dot();
  }
  $('#stUpdCheck').onclick = () => check(true);
  $('#stUpdBtn').onclick = async () => {
    if (!confirm('Tải và cài bản mới? Tool sẽ tự khởi động lại.')) return;
    const b = $('#stUpdBtn'); b.disabled = true; b.textContent = 'Đang tải…';
    let r, j;
    try { r = await fetch('/api/update', {method: 'POST'}); j = await r.json().catch(() => ({detail: 'Lỗi máy chủ (' + r.status + '), xem logs\\server.err.log'})); }
    catch (e) { r = {ok: false}; j = {detail: e.message}; }
    if (!r.ok) { alert('Cập nhật lỗi: ' + (j.detail || '')); b.disabled = false; b.textContent = 'Cập nhật ngay'; return; }
    b.textContent = j.message;
    if (j.ok) { const wait = async () => { try { await fetch('/api/health'); location.reload(); } catch { setTimeout(wait, 2000); } }; setTimeout(wait, 6000); }
  };

  // chấm cam trên nút ⚙ khi cần chú ý: có bản cập nhật hoặc chưa kết nối dịch vụ AI nào
  function dot() {
    const d = document.getElementById('stSetDot'); if (!d) return;
    const noAi = keys.claudeCli !== undefined && !(keys.claudeCli && keys.claudeEnabled) && !(keys.codexCli && keys.codexEnabled);
    d.hidden = !(upd.available || noAi);
  }
  check(false); loadKeys();
  if (location.hash === '#settings') window.openStudioSettings();
})();
