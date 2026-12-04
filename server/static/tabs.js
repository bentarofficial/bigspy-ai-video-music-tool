// Thanh tab dùng chung cho mọi công cụ. Thêm công cụ mới: thêm 1 dòng vào TABS.
// `uses` = các mục trong Cài đặt chung mà công cụ dùng (ai, pixabay, tiktok, voice). Dòng "Dùng cho: …"
// trong Cài đặt tự tạo từ đây, nên công cụ dùng thêm kết nối nào thì chỉ cần thêm khoá vào `uses`.
(() => {
  const TABS = [
    {name: 'Reup Douyin', icon: '🎬', href: '/reup/', uses: ['ai']},
    {name: 'Music Video', icon: '🎵', href: '/music', uses: ['ai', 'pixabay', 'tiktok']},
    {name: 'Voice Studio', icon: '🎙️', href: '/voice/', uses: ['voice']},
    {name: 'Tạo video Karaoke', icon: '🎤', href: '/karaoke', uses: ['pexels']},
  ];
  window.STUDIO = {tabs: TABS};
  const here = location.pathname;
  const cur = here === '/' ? null : here.startsWith('/editor') ? TABS[1]
    : TABS.reduce((b, t) => (here.startsWith(t.href) && (!b || t.href.length > b.href.length) ? t : b), null);
  // bộ thiết kế chung (studio.css) – mỗi công cụ được đánh dấu để CSS chung ánh xạ đúng biến màu riêng của nó
  document.documentElement.dataset.tool = here === '/' ? 'home' : here.startsWith('/reup') ? 'reup' : here.startsWith('/voice') ? 'voice' : 'mv';
  if (!document.getElementById('studioCss')) {
    const l = document.createElement('link'); l.id = 'studioCss'; l.rel = 'stylesheet'; l.href = '/studio.css?v=1';
    document.head.appendChild(l);
  }
  const bar = document.createElement('nav');
  bar.id = 'appTabs';
  bar.innerHTML = `<a href="/" class="brand${here === '/' ? ' on' : ''}" title="Tổng quan – dự án gần đây"><img src="/favicon.png" alt=""><b>Bigspy AI Studio</b></a>`
    + TABS.map((t) => `<a href="${t.href}" class="${t === cur ? 'on' : ''}">${t.icon} ${t.name}</a>`).join('')
    + `<button type="button" id="stSetBtn" title="Cài đặt chung: ngôn ngữ, giao diện, kết nối, cập nhật">⚙ Cài đặt<i id="stSetDot" hidden></i></button>`;
  if (!document.querySelector('link[rel=icon]')) {
    const fi = document.createElement('link'); fi.rel = 'icon'; fi.type = 'image/png'; fi.href = '/favicon.png'; document.head.appendChild(fi);
  }
  const st = document.createElement('style');
  st.textContent = `#appTabs{position:fixed;top:0;left:0;right:0;width:auto;height:34px;margin:0;box-sizing:border-box;z-index:99999;display:flex;flex-direction:row;gap:2px;padding:0 8px;overflow-x:auto;white-space:nowrap;align-items:flex-end;background:#0c0c0f;border-bottom:1px solid #2a2a30;font:13px system-ui,sans-serif}
#appTabs .brand{display:flex;align-items:center;gap:8px;margin-right:10px;padding:5px 14px 5px 8px!important;color:#e6e6e9!important;white-space:nowrap}
#appTabs .brand img{width:24px;height:24px;border-radius:50%;background:#fff;box-shadow:0 0 0 1px rgba(255,255,255,.12)}
#appTabs .brand b{font-size:13px;font-weight:600}
@media(max-width:640px){#appTabs .brand b{display:none}}
#appTabs a{padding:7px 16px;color:#9a9aa5;text-decoration:none;border-radius:8px 8px 0 0}
#appTabs a:hover{color:#fff;background:#1a1a1f}
#appTabs a.on{color:#fff;background:#1f1f25;font-weight:600}
#stSetBtn{margin-left:auto;align-self:center;position:relative;background:none;border:0;color:#9a9aa5;font:inherit;padding:5px 12px;border-radius:8px;cursor:pointer}
#stSetBtn:hover{color:#fff;background:#1a1a1f}
#stSetDot{position:absolute;top:3px;right:5px;width:7px;height:7px;border-radius:50%;background:#f59e0b}
html{scroll-padding-top:34px}body{margin-top:34px!important}`;
  document.head.appendChild(st);
  document.body.prepend(bar);
  const sj = document.createElement('script'); sj.src = '/settings.js?v=1'; document.body.appendChild(sj);
  bar.querySelector('#stSetBtn').onclick = () => window.openStudioSettings && window.openStudioSettings();
})();
