/* ✨ AI Agent trong Studio: chạy luồng Music Video / Reup Douyin trên file đã có trong Media (hoặc file từ máy).
   Tùy chọn Music Video dùng chung bộ lựa chọn đã lưu của tab Music Video (/api/prefs) -> sửa ở đâu cũng đồng bộ. */
(() => {
  const AUDIO = /\.(mp3|wav|m4a|flac|ogg|aac)$/i, VIDEO = /\.(mp4|mov|webm|mkv|m4v)$/i;
  const RATIO_OF = () => (TL.width === TL.height ? 'square' : TL.width > TL.height ? 'landscape' : 'portrait');
  const SUBMODES = [['karaoke', 'Karaoke – tô màu khi hát'], ['glow', 'Sáng dần (chill)'], ['mist', 'Sương mờ (chill)'], ['p0', 'Chữ chảy (chill)'], ['preview', 'Hiện trước 1–2 chữ'], ['full', 'Cả câu + câu sau']];
  const LANGS = [['vi', 'Tiếng Việt'], ['', 'Tự nhận'], ['en', 'English'], ['ko', '한국어'], ['ja', '日本語'], ['zh', '中文']];
  let st = {flow: '', out: 'new', mode: 'zh-vi'};
  try { Object.assign(st, JSON.parse(localStorage.getItem('ed.agent') || '{}')); } catch {}
  const saveSt = () => { try { localStorage.setItem('ed.agent', JSON.stringify(st)); } catch {} };
  let prefs = {}, modes = [], pick = null, local = null, lyrics = '', title = '';
  let jobs = [];
  try { jobs = JSON.parse(localStorage.getItem('ed.agent.jobs') || '[]'); } catch {}
  const saveJobs = () => { try { localStorage.setItem('ed.agent.jobs', JSON.stringify(jobs)); } catch {} };

  const files = () => TL.media.filter((m) => AUDIO.test(m.src) || VIDEO.test(m.src));
  const kindOf = (name) => (AUDIO.test(name) ? 'audio' : VIDEO.test(name) ? 'video' : '');
  const curName = () => (local ? local.name : pick ? (TL.media.find((m) => m.src === pick)?.name || pick.split('/').pop()) : '');
  const flowFor = (n) => (kindOf(n) === 'video' ? 'reup' : 'mv');
  const opt = (arr, v) => arr.map(([k, n]) => `<option value="${esc(k)}" ${String(k) === String(v) ? 'selected' : ''}>${esc(n)}</option>`).join('');

  async function load() {
    try { prefs = await (await fetch('/api/prefs')).json(); } catch {}
    try { modes = await (await fetch('/reup/api/modes')).json(); } catch {}
  }
  function savePref(k, v) {
    prefs[k] = v;
    fetch('/api/prefs', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(prefs)}).catch(() => {});
  }

  function render() {
    const box = $('.rbody[data-rbody="agent"]'); if (!box) return;
    if (box.contains(document.activeElement) && /INPUT|TEXTAREA|SELECT/.test(document.activeElement.tagName)) return drawJobs();
    const fs = files();
    if (!pick && !local && fs.length) pick = (fs.find((m) => AUDIO.test(m.src)) || fs[0]).src;
    const name = curName(), kind = kindOf(name);
    const flow = st.flow || (name ? flowFor(name) : 'mv');
    const wrong = name && ((flow === 'mv' && kind !== 'audio') || (flow === 'reup' && kind !== 'video'));
    const subs = prefs.with_subs !== false;
    let h = `<h3>✨ Tạo video bằng AI</h3>
      <div class="ag-flows">
        <button data-ag-flow="mv" class="${flow === 'mv' ? 'on' : ''}"><b>🎵 Music Video</b><small>File nhạc → video có phụ đề, cảnh quay</small></button>
        <button data-ag-flow="reup" class="${flow === 'reup' ? 'on' : ''}"><b>🎬 Reup Douyin</b><small>Video nước ngoài → Vietsub + giọng Việt</small></button>
      </div>
      <h4>File</h4>
      <div class="row"><select data-ag="file">${fs.map((m) => `<option value="${esc(m.src)}" ${!local && m.src === pick ? 'selected' : ''}>${kindOf(m.src) === 'audio' ? '🎵' : '🎬'} ${esc(m.name)}</option>`).join('')}
        ${local ? `<option value="" selected>💻 ${esc(local.name)}</option>` : ''}${!fs.length && !local ? '<option value="">Chưa có file nhạc / video trong Media</option>' : ''}</select></div>
      <div class="btnrow"><label class="ghost ag-pick">💻 Chọn file từ máy<input type="file" accept="audio/*,video/*" data-ag="local" hidden></label></div>
      ${wrong ? `<p class="hint ag-warn">${flow === 'mv' ? 'Music Video cần file nhạc (mp3, wav, m4a…).' : 'Reup Douyin cần file video (mp4, mov…).'}</p>` : ''}`;
    if (flow === 'mv') {
      h += `<h4>Cơ bản</h4>
        <div class="row"><label>Tên bài</label><input data-ag="title" value="${esc(title)}" placeholder="Để trống = theo tên file"></div>
        <div class="row"><label>Khung hình</label><select data-agp="orientation">${opt([['portrait', '9:16 dọc'], ['landscape', '16:9 ngang'], ['square', '1:1 vuông']], prefs.orientation || RATIO_OF())}</select></div>
        <div class="row"><label>Có phụ đề</label><input type="checkbox" data-agp="with_subs" ${subs ? 'checked' : ''}></div>
        ${subs ? `<div class="row"><label>Kiểu phụ đề</label><select data-agp="subtitle_mode">${opt(SUBMODES, prefs.subtitle_mode || 'karaoke')}</select></div>
        <div class="row"><label>Ngôn ngữ</label><select data-agp="lang">${opt(LANGS, prefs.lang ?? 'vi')}</select></div>
        <div class="row ag-col"><label>Lời bài hát</label><textarea data-ag="lyrics" rows="5" placeholder="Dán lời bài hát – chỉ dùng để sửa chữ, thời gian lấy từ giọng hát">${esc(lyrics)}</textarea></div>` : ''}
        <p class="hint">Màu, phông, bố cục, logo… dùng chung lựa chọn đã lưu ở tab <a href="/music" target="_blank">Music Video</a>.</p>
        <h4>Kết quả</h4>
        <div class="ag-out"><label><input type="radio" name="agout" value="new" ${st.out !== 'insert' ? 'checked' : ''}> Dự án mới</label>
          <label><input type="radio" name="agout" value="insert" ${st.out === 'insert' ? 'checked' : ''}> Chèn vào timeline này</label></div>`;
    } else {
      h += `<h4>Cơ bản</h4>
        <div class="row"><label>Chế độ dịch</label><select data-ag="mode">${opt(modes.map((m) => [m.id, m.label]), st.mode)}</select></div>
        <p class="hint">Phụ đề đã dịch, giọng đọc từng câu và lớp che phụ đề gốc được đưa thẳng vào Studio.</p>
        <h4>Kết quả</h4>
        <div class="ag-out"><label><input type="radio" name="agout" value="new" ${st.out !== 'insert' ? 'checked' : ''}> Dự án mới</label>
          <label><input type="radio" name="agout" value="insert" ${st.out === 'insert' ? 'checked' : ''}> Chèn vào timeline này</label></div>`;
    }
    h += `<div class="btnrow" style="margin-top:12px"><button data-ag-go ${!name || wrong ? 'disabled' : ''}>✨ Tạo video</button></div><div id="agJobs"></div>`;
    box.innerHTML = h;
    drawJobs();
  }

  function drawJobs() {
    const el = document.getElementById('agJobs');
    const html = jobs.length ? '<h4>Đang chạy / vừa xong</h4>' + jobs.map((j) => `<div class="ag-job ${j.state}">
      <span>${j.flow === 'mv' ? '🎵' : '🎬'} ${esc(j.name)}</span>
      <small>${j.state === 'run' ? (j.stage ? esc(j.stage) : 'Đang xử lý…') : j.state === 'err' ? 'Lỗi – mở để xem' : j.inserted ? 'Đã chèn vào timeline' : 'Xong'}</small>
      <span class="ag-act">${j.state === 'done' && !j.inserted && j.out === 'insert' ? `<button class="ghost" data-ag-ins="${j.id}">Chèn</button>` : ''}<a href="${j.open}" target="_blank">Mở</a><button class="ghost" data-ag-x="${j.id}" title="Bỏ khỏi danh sách">✕</button></span></div>`).join('') : '';
    if (el) el.innerHTML = html;
    const bar = document.getElementById('agBar'), run = jobs.filter((j) => j.state === 'run');
    bar.hidden = !run.length;
    if (run.length) bar.innerHTML = `<span class="spin"></span> AI đang tạo ${run.length > 1 ? run.length + ' video' : esc(run[0].name)}${run[0].stage ? ' · ' + esc(run[0].stage) : ''}`;
  }

  async function fileBlob() {
    if (local) return local;
    const r = await fetch('/media/' + pick.split('/').map(encodeURIComponent).join('/'));
    if (!r.ok) throw new Error('Không đọc được file trong Media');
    return new File([await r.blob()], curName().match(/\.\w+$/) ? curName() : pick.split('/').pop());
  }

  async function go(btn) {
    const name = curName(), flow = st.flow || flowFor(name);
    if (flow === 'mv' && prefs.with_subs !== false && !lyrics.trim()) { toast('Dán lời bài hát (hoặc tắt "Có phụ đề")'); return $('[data-ag="lyrics"]')?.focus(); }
    btn.disabled = true; btn.textContent = 'Đang gửi file…';
    try {
      const f = await fileBlob();
      if (flow === 'mv') {
        const fd = new FormData();
        for (const [k, v] of Object.entries(prefs)) if (k !== 'with_subs') fd.set(k, String(v));
        fd.set('orientation', st.out === 'insert' ? RATIO_OF() : prefs.orientation || RATIO_OF());   // chèn vào dự án này -> đúng khung dự án
        const subs = prefs.with_subs !== false;
        fd.set('no_lyrics', subs ? 'false' : 'true'); fd.set('lyrics', subs ? lyrics : '');
        fd.set('title', title); fd.set('audio', f, f.name);
        const r = await apiCall('/api/jobs', {method: 'POST', body: fd});
        jobs.unshift({id: r.id, flow, name: title || name, state: 'run', out: st.out, open: `/editor?id=${r.id}`});
      } else {
        const fd = new FormData(); fd.set('file', f, f.name); fd.set('mode', st.mode);
        const r = await apiCall('/reup/api/projects', {method: 'POST', body: fd});
        jobs.unshift({id: r.id, flow, name, state: 'run', out: st.out, open: `/reup/?p=${r.id}`});
      }
      saveJobs(); toast('Đã bắt đầu – bạn cứ tiếp tục chỉnh sửa, xong sẽ báo'); poll();
    } catch (e) { toast('Lỗi: ' + e.message, 5000); }
    render();
  }

  async function insert(j) {   // chép cảnh, nhạc, phụ đề của dự án AI vào timeline đang mở (track mới, không đè lên clip cũ)
    try {
      const tl = await apiCall(`/api/jobs/${await studioId(j)}/timeline`);
      if (!tl?.clips?.length) throw new Error('Dự án chưa có timeline');
      const at = q(T), map = {};
      for (const t of tl.tracks) {
        if (!tl.clips.some((c) => c.track === t.id)) continue;
        const nt = {id: 'k' + uid(), kind: 'mixed', name: '✨ ' + t.name};
        if (t.kind === 'main' && !TL.clips.some((c) => track(c.track)?.kind === 'main')) { map[t.id] = TL.tracks.find((x) => x.kind === 'main').id; continue; }
        TL.tracks.splice(t.kind === 'mixed' && /Nhạc|Track 2|Giọng|Âm thanh/.test(t.name) ? TL.tracks.length : 0, 0, nt); map[t.id] = nt.id;
      }
      const ids = Object.fromEntries(tl.clips.map((c) => [c.id, uid()]));   // giữ liên kết chữ <-> giọng đọc
      for (const c of tl.clips) {
        const x = {...c, id: ids[c.id], track: map[c.track], start: q(c.start + at)};
        if (c.ttsId) x.ttsId = ids[c.ttsId];
        if (c.tts?.of) x.tts = {...c.tts, of: ids[c.tts.of]};
        TL.clips.push(x);
      }
      for (const m of tl.media || []) if (!TL.media.some((x) => x.src === m.src)) TL.media.push({...m, id: uid()});
      if (tl.filter && !TL.filter) TL.filter = tl.filter;
      j.inserted = true; saveJobs(); gcTracks(); commit(); renderMedia?.(); setTimeout(zoomFit, 50);
      toast('Đã chèn kết quả AI vào timeline');
    } catch (e) { toast('Chèn lỗi: ' + e.message, 5000); }
    render();
  }

  async function studioId(j) {   // Reup Douyin: chuyển sang dự án Studio (1 lần) rồi dùng timeline của nó
    if (j.flow !== 'reup') return j.id;
    if (!j.sid) { const r = await apiCall(`/api/reup/${j.id}/studio`, {method: 'POST', headers: {'Content-Type': 'application/json'}, body: '{}'}); j.sid = r.id; j.open = `/editor?id=${r.id}`; saveJobs(); }
    return j.sid;
  }

  let pollT;
  async function poll() {
    clearTimeout(pollT);
    let changed = false;
    for (const j of jobs.filter((x) => x.state === 'run')) {
      try {
        if (j.flow === 'mv') {
          const r = await (await fetch(`/api/jobs/${j.id}`)).json();
          const line = (r.log || '').trim().split('\n').pop() || '';
          j.stage = line.replace(/^[\s=]+|[\s=]+$/g, '').slice(0, 60);
          if (r.status !== 'running') { j.state = r.status === 'done' || r.hasProps ? 'done' : 'err'; changed = true; }
        } else {
          const r = await (await fetch(`/reup/api/projects/${j.id}`)).json();
          j.stage = r.job?.stage || r.job?.msg || '';
          if (r.status !== 'processing') { j.state = r.status === 'error' ? 'err' : 'done'; changed = true; }
        }
        if (j.state === 'done') {
          if (j.out === 'insert') await insert(j);
          else { if (j.flow === 'reup') await studioId(j).catch(() => {}); toast(`✨ Đã tạo xong "${j.name}" – bấm Mở trong tab AI Agent`, 6000); }
        } else if (j.state === 'err') toast(`Tạo "${j.name}" bị lỗi`, 6000);
      } catch { /* mạng chập chờn: thử lại lần sau */ }
    }
    if (changed) saveJobs();
    drawJobs();
    if (jobs.some((x) => x.state === 'run')) pollT = setTimeout(poll, 3000);
  }

  function bind() {
    const box = $('.rbody[data-rbody="agent"]');
    box.addEventListener('click', (e) => {
      const f = e.target.closest('[data-ag-flow]');
      if (f) { st.flow = f.dataset.agFlow; saveSt(); return render(); }
      if (e.target.closest('[data-ag-go]')) return go(e.target.closest('[data-ag-go]'));
      const ins = e.target.closest('[data-ag-ins]'); if (ins) return insert(jobs.find((j) => j.id === ins.dataset.agIns));
      const x = e.target.closest('[data-ag-x]'); if (x) { jobs = jobs.filter((j) => j.id !== x.dataset.agX); saveJobs(); drawJobs(); }
    });
    box.addEventListener('input', (e) => {
      const k = e.target.dataset.ag;
      if (k === 'lyrics') lyrics = e.target.value; else if (k === 'title') title = e.target.value;
    });
    box.addEventListener('change', (e) => {
      const t = e.target, k = t.dataset.ag, p = t.dataset.agp;
      if (t.name === 'agout') { st.out = t.value; saveSt(); return; }
      if (k === 'file') { if (!t.value) return; pick = t.value; local = null; if (!st.flowLocked) st.flow = flowFor(t.value); saveSt(); return render(); }
      if (k === 'local') { local = t.files[0] || null; if (local) st.flow = flowFor(local.name); saveSt(); return render(); }
      if (k === 'mode') { st.mode = t.value; saveSt(); return; }
      if (p) { savePref(p, t.type === 'checkbox' ? t.checked : t.value); if (p === 'with_subs') render(); }
    });
    document.getElementById('agBar').onclick = () => showRTab('agent');
  }

  window.renderAgent = render;
  load().then(() => { bind(); if (rtab === 'agent') render(); poll(); });
})();
