(() => {
  const menu = document.querySelector('.menuToggle');
  const nav = document.querySelector('#mainNav');
  const closeMenu = () => menu.setAttribute('aria-expanded','false');
  menu.addEventListener('click', () => menu.setAttribute('aria-expanded', String(menu.getAttribute('aria-expanded') !== 'true')));
  nav.addEventListener('click', closeMenu);
  document.addEventListener('click', event => { if (!event.target.closest('header')) closeMenu(); });
  document.addEventListener('keydown', event => {
    if (event.key === 'Escape' && menu.getAttribute('aria-expanded') === 'true') { closeMenu(); menu.focus(); }
  });
  function addFilters(id, section, options, matches) {
    const controls = document.getElementById(id);
    if (!controls || !section) return;
    const cards = Array.from(section.querySelectorAll('.briefCard'));
    controls.className = 'viewControls';
    controls.setAttribute('role','group');
    controls.setAttribute('aria-label', section.querySelector('h2').textContent + '篩選');
    const status = document.createElement('span');
    status.className = 'viewCount';
    status.setAttribute('aria-live','polite');
    function apply(label) {
      cards.forEach(card => { card.hidden = label !== '全部' && !matches(card,label); });
      controls.querySelectorAll('button').forEach(button => button.setAttribute('aria-pressed', String(button.textContent === label)));
      section.querySelectorAll('.briefGrid').forEach(grid => {
        grid.hidden = !grid.querySelector('.briefCard:not([hidden])');
        if (grid.previousElementSibling?.tagName === 'H3') grid.previousElementSibling.hidden = grid.hidden;
      });
      status.textContent = cards.filter(card => !card.hidden).length + (id === 'oddsControls' ? ' 項押注' : ' 組觀點');
    }
    for (const label of options) {
      const button = document.createElement('button');
      button.type = 'button'; button.textContent = label;
      button.addEventListener('click', () => apply(label)); controls.append(button);
    }
    controls.append(status); apply('全部');
  }
  addFilters('oddsControls', document.querySelector('#odds'), ['全部','輝達／黃仁勳','川普／政策','股市'], (card,label) => {
    const title = card.querySelector('h3').textContent;
    if (label === '股市') return /標普|市值/.test(title);
    if (label === '川普／政策') return /川普|聯準會|停擺/.test(title);
    return /輝達|黃仁勳/.test(title);
  });
  addFilters('stanceControls', document.querySelector('#yearend'), ['全部','偏多','偏空'], (card,label) => label.endsWith(card.querySelector('.inkStamp').textContent));
})();

(() => {
  const btn = document.getElementById('backToTop');
  if (!btn) return;
  const toggle = () => {
    const show = window.scrollY > 260;
    btn.hidden = !show;
  };
  window.addEventListener('scroll', toggle, { passive: true });
  toggle();
  btn.addEventListener('click', () => {
    const reduce = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    window.scrollTo({ top: 0, behavior: reduce ? 'auto' : 'smooth' });
  });
})();

(() => {
  const ns = 'http://www.w3.org/2000/svg';
  function icon(name) {
    const svg = document.createElementNS(ns, 'svg');
    svg.setAttribute('class','labGlyph');
    svg.setAttribute('aria-hidden','true');
    svg.setAttribute('viewBox','0 0 24 24');
    const use = document.createElementNS(ns,'use');
    use.setAttribute('href','#glyph-' + name);
    svg.append(use);
    return svg;
  }
  for (const section of document.querySelectorAll('#next-week, #calendar')) {
    if (!section.querySelector('.days')) continue;
    const dates = document.createElement('div');
    dates.className = 'dateJumps';
    section.querySelector('.days').before(dates);
    for (const day of section.querySelectorAll('.day')) {
      const heading = day.querySelector('h3');
      const label = heading.textContent;
      const date = label.match(/(\d+)\/(\d+).*?([一二三四五六日])/);
      if (date) {
      day.id = 'date-' + section.id + '-' + date[2];
      const jump = document.createElement('a');
      jump.href = '#' + day.id;
      jump.textContent = date[1] + '/' + date[2] + ' 週' + date[3];
      dates.append(jump);
      const calendar = document.createElement('span');
      calendar.className = 'dateTile';
      const month = document.createElement('small');
      month.textContent = date[1] + ' 月';
      const numeral = document.createElement('strong');
      numeral.textContent = date[2];
      calendar.append(month,numeral);
      heading.replaceChildren(calendar,document.createTextNode('星期'+date[3]));
      } else {
        heading.prepend(icon('chip'));
      }
      for (const row of day.querySelectorAll('.event')) {
        const time = row.querySelector('time');
        const headingText = row.querySelector('b').textContent;
        const group = /央行|利率|日銀/.test(headingText) ? 'bank' : /美光|晶片|輝達/.test(headingText) ? 'chip' : /指數|結算|期貨|台指/.test(headingText) ? 'chart' : /峰會|國際/.test(headingText) ? 'world' : 'news';
        time.prepend(icon(group));
        if (!/\d:\d/.test(time.textContent)) time.classList.add('period');
        const details = document.createElement('details');
        const summary = document.createElement('summary');
        summary.textContent = '影響與來源';
        const content = row.querySelector('div');
        details.append(summary,...Array.from(content.children).filter(el => el.tagName !== 'B'));
        content.append(details);
      }
    }
  }
})();
