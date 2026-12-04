(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  const form = $('karaoke-form'), status = $('status'), button = $('build');
  const key = 'bigspy-karaoke-last-job';
  const setStatus = (message, error = false) => {
    $('result').hidden = false;
    status.dataset.error = error;
    status.textContent = message;
  };
  async function api(url, options) {
    const res = await fetch(url, options);
    if (!res.ok) {
      let err;
      try { err = await res.json(); } catch (_) {}
      throw new Error(typeof err?.detail === 'string' ? err.detail : 'Studio chưa xử lý được yêu cầu.');
    }
    return res.json();
  }
  $('background').addEventListener('change', () => $('theme').disabled = $('background').value !== 'pexels');
  api('/api/karaoke/config').then(x => {
    $('pexels-hint').textContent = x.pexelsConfigured
      ? 'Đã cấu hình API Pexels.'
      : 'Chưa có key: thêm PEXELS_API_KEY vào .env rồi mở lại Studio.';
    if (!x.pexelsConfigured) {
      $('background').value = 'solid';
      $('theme').disabled = true;
    }
  }).catch(err => { $('pexels-hint').textContent = err.message; });
  function showCredits(url) {
    const list = $('credit-list');
    list.replaceChildren();
    list.hidden = true;
    api(url).then(credits => {
      for (const credit of credits) {
        let u;
        try { u = new URL(credit.url); } catch (_) { continue; }
        if (u.origin !== 'https://www.pexels.com' || !u.pathname.startsWith('/video/')) continue;
        const li = document.createElement('li'), a = document.createElement('a');
        a.href = u.href;
        a.target = '_blank';
        a.rel = 'noopener noreferrer';
        a.textContent = 'Pexels · ' + (credit.creator || ('cảnh ' + credit.id));
        li.append(a);
        list.append(li);
      }
      list.hidden = !list.childElementCount;
    }).catch(() => {});
  }
  async function watch(id) {
    let failures = 0;
    while (true) {
      let s;
      try { s = await api('/api/karaoke/jobs/' + encodeURIComponent(id)); }
      catch (err) {
        if (++failures >= 3) throw err;
        await new Promise(resolve => setTimeout(resolve, 1800));
        continue;
      }
      failures = 0;
      setStatus(s.message, s.status === 'error');
      if (s.status === 'done') {
        $('preview').src = s.video;
        $('preview').hidden = false;
        $('download').href = s.video + '?download=true';
        $('credits').href = s.credits;
        $('links').hidden = false;
        showCredits(s.credits);
      }
      if (s.status !== 'running') return;
      await new Promise(resolve => setTimeout(resolve, 1800));
    }
  }
  form.addEventListener('submit', async e => {
    e.preventDefault();
    button.disabled = true;
    $('preview').hidden = $('links').hidden = $('credit-list').hidden = true;
    $('preview').removeAttribute('src');
    $('preview').load();
    setStatus('Đang gửi hai file nhạc cho Studio…');
    try {
      const {id} = await api('/api/karaoke/jobs', {method:'POST', body:new FormData(form)});
      try { localStorage.setItem(key,id); } catch (_) {}
      await watch(id);
    } catch (err) { setStatus(err.message,true); }
    finally { button.disabled = false; }
  });
  try {
    const prev = localStorage.getItem(key);
    if (prev && /^[a-f0-9]{24}$/.test(prev)) {
      button.disabled = true;
      watch(prev).catch(err => setStatus(err.message,true)).finally(() => { button.disabled = false; });
    }
  } catch (_) {}
})();
