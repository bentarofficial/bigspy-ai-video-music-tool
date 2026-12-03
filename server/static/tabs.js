// Thanh tab dùng chung cho mọi công cụ. Thêm công cụ mới: thêm 1 dòng vào TABS.
(() => {
  const TABS = [
    {name: 'Reup Douyin', icon: '🎬', href: '/reup/'},
    {name: 'Music Video', icon: '🎵', href: '/'},
    {name: 'Voice Studio', icon: '🎙️', href: '/voice/'},
  ];
  const here = location.pathname;
  const cur = TABS.reduce((b, t) => (here.startsWith(t.href) && (!b || t.href.length > b.href.length) ? t : b), null);
  // bộ thiết kế chung (studio.css) – mỗi công cụ được đánh dấu để CSS chung ánh xạ đúng biến màu riêng của nó
  document.documentElement.dataset.tool = here.startsWith('/reup') ? 'reup' : here.startsWith('/voice') ? 'voice' : 'mv';
  if (!document.getElementById('studioCss')) {
    const l = document.createElement('link'); l.id = 'studioCss'; l.rel = 'stylesheet'; l.href = '/studio.css?v=1';
    document.head.appendChild(l);
  }
  const bar = document.createElement('nav');
  bar.id = 'appTabs';
  bar.innerHTML = '<span class="brand" title="Bigspy AI Studio"><img src="/favicon.png" alt=""><b>Bigspy AI Studio</b></span>'
    + TABS.map((t) => `<a href="${t.href}" class="${t === cur ? 'on' : ''}">${t.icon} ${t.name}</a>`).join('');
  if (!document.querySelector('link[rel=icon]')) {
    const fi = document.createElement('link'); fi.rel = 'icon'; fi.type = 'image/png'; fi.href = '/favicon.png'; document.head.appendChild(fi);
  }
  const st = document.createElement('style');
  st.textContent = `#appTabs{position:fixed;top:0;left:0;right:0;width:auto;height:34px;margin:0;box-sizing:border-box;z-index:99999;display:flex;flex-direction:row;gap:2px;padding:0 8px;align-items:flex-end;background:#0c0c0f;border-bottom:1px solid #2a2a30;font:13px system-ui,sans-serif}
#appTabs .brand{display:flex;align-items:center;gap:8px;align-self:center;margin:0 14px 0 2px;color:#e6e6e9;white-space:nowrap}
#appTabs .brand img{width:24px;height:24px;border-radius:50%;background:#fff;box-shadow:0 0 0 1px rgba(255,255,255,.12)}
#appTabs .brand b{font-size:13px;font-weight:600}
@media(max-width:640px){#appTabs .brand b{display:none}}
#appTabs a{padding:7px 16px;color:#9a9aa5;text-decoration:none;border-radius:8px 8px 0 0}
#appTabs a:hover{color:#fff;background:#1a1a1f}
#appTabs a.on{color:#fff;background:#1f1f25;font-weight:600}
html{scroll-padding-top:34px}body{margin-top:34px!important}`;
  document.head.appendChild(st);
  document.body.prepend(bar);
})();
