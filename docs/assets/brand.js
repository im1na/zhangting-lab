(() => {
  const menu = document.querySelector('.menuToggle');
  const nav = document.querySelector('#mainNav');
  if (!menu || !nav) return;
  const closeMenu = () => menu.setAttribute('aria-expanded', 'false');
  menu.addEventListener('click', () => menu.setAttribute('aria-expanded', String(menu.getAttribute('aria-expanded') !== 'true')));
  nav.addEventListener('click', closeMenu);
  document.addEventListener('click', event => { if (!event.target.closest('header')) closeMenu(); });
  document.addEventListener('keydown', event => {
    if (event.key === 'Escape' && menu.getAttribute('aria-expanded') === 'true') { closeMenu(); menu.focus(); }
  });
})();

(() => {
  const btn = document.getElementById('backToTop');
  if (!btn) return;
  const toggle = () => {
    btn.hidden = window.scrollY <= 260;
  };
  window.addEventListener('scroll', toggle, { passive: true });
  toggle();
  btn.addEventListener('click', () => {
    const reduce = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    window.scrollTo({ top: 0, behavior: reduce ? 'auto' : 'smooth' });
  });
})();
