// Init script for the demo recording. Draws the caption bar, a pointer that follows the mouse
// (headless Chromium paints none) and a ripple on every click. It also hides Next's development
// badge, and keeps the answer page, which is as tall as the window, above the caption bar.
(() => {
  if (window.__showcase) return;
  const BAR = 52; // px on the 1280-wide viewport
  const css = `
    html { height: calc(100% - ${BAR}px) !important; }
    nextjs-portal { display: none !important; }
    main[class*="h-[calc(100dvh-4rem)]"] { height: calc(100dvh - 4rem - ${BAR}px) !important; }
    #__sc-bar { position: fixed; left: 0; right: 0; bottom: 0; height: ${BAR}px; z-index: 2147483647;
      display: flex; align-items: center; padding: 0 28px; box-sizing: border-box;
      background: #0d1526; color: #fff; pointer-events: none;
      font: 500 18px/1.3 Inter, "Segoe UI", system-ui, sans-serif; letter-spacing: 0; }
    #__sc-pointer { position: fixed; left: 0; top: 0; width: 22px; height: 22px; z-index: 2147483647;
      pointer-events: none; transform: translate(-100px, -100px); }
    .__sc-ripple { position: fixed; width: 40px; height: 40px; margin: -20px 0 0 -20px; border-radius: 50%;
      border: 3px solid #2350e0; background: rgba(35, 80, 224, 0.18); z-index: 2147483646;
      pointer-events: none; animation: __sc-ripple 600ms ease-out forwards; }
    @keyframes __sc-ripple { from { transform: scale(0.4); opacity: 1; } to { transform: scale(1.7); opacity: 0; } }`;
  const POINTER = '<svg viewBox="0 0 22 22" width="22" height="22"><path d="M3 2l15 9-6.5 1.5L9 19z" '
    + 'fill="#0d1526" stroke="#fff" stroke-width="1.5" stroke-linejoin="round"/></svg>';

  let text = '';
  const root = () => document.body || document.documentElement;
  function mount() {
    if (!root()) return null;
    if (!document.getElementById('__sc-style')) {
      const style = document.createElement('style');
      style.id = '__sc-style';
      style.textContent = css;
      (document.head || root()).appendChild(style);
    }
    let bar = document.getElementById('__sc-bar');
    if (!bar) {
      bar = document.createElement('div');
      bar.id = '__sc-bar';
      root().appendChild(bar);
      const pointer = document.createElement('div');
      pointer.id = '__sc-pointer';
      pointer.innerHTML = POINTER;
      root().appendChild(pointer);
    }
    return bar;
  }

  window.__showcase = {
    caption(next) {
      text = next;
      const bar = mount();
      if (bar) bar.textContent = text;
    },
    ripple(x, y) {
      if (!mount()) return;
      const ring = document.createElement('div');
      ring.className = '__sc-ripple';
      ring.style.left = `${x}px`;
      ring.style.top = `${y}px`;
      root().appendChild(ring);
      setTimeout(() => ring.remove(), 700);
    },
  };

  document.addEventListener('DOMContentLoaded', () => window.__showcase.caption(text));
  document.addEventListener('mousemove', (e) => {
    const pointer = document.getElementById('__sc-pointer');
    if (pointer) pointer.style.transform = `translate(${e.clientX - 3}px, ${e.clientY - 2}px)`;
  }, true);
  document.addEventListener('mousedown', (e) => window.__showcase.ripple(e.clientX, e.clientY), true);
})();
