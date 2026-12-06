// Reading edition: contents panel, reading modes, footnote pop-ups, scan panel, page jump.
// BOOK (from book.js) = {title, toc:[[id,level,caption,pages,href,approx]], pages:{n:href}, scans:{n:[img,pdf]}}
(function () {
  const $ = (s, el = document) => el.querySelector(s);
  const $$ = (s, el = document) => [...el.querySelectorAll(s)];
  const store = {
    get: (k, d) => { try { return localStorage.getItem('ep.' + k) ?? d } catch (e) { return d } },
    set: (k, v) => { try { localStorage.setItem('ep.' + k, v) } catch (e) {} },
  };
  const here = location.pathname.split('/').pop() || 'index.html';
  const esc = s => s.replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));

  // ---------------------------------------------------------------- contents
  function caption(cap) {
    const m = cap.match(/^([IVXL]+\.|\d+[א-ת]?\.|[א-ת]{1,2}[.)]|[a-e]\))\s+(.*)$/);
    return m ? `<bdi class="num">${esc(m[1])}</bdi> <span class="t">${esc(m[2])}</span>` : `<span class="t">${esc(cap)}</span>`;
  }
  function buildToc() {
    const nav = $('nav.toc');
    if (!nav || !window.BOOK) return;
    const root = document.createElement('ul');
    const stack = [[0, root]];
    let chapter = null, current = null;
    for (const [id, level, cap, pages, href, approx] of BOOK.toc) {
      while (stack.length > 1 && stack[stack.length - 1][0] >= level) stack.pop();
      const li = document.createElement('li');
      li.className = 'lvl' + level;
      const file = href.split('#')[0];
      const a = `<a href="${href}" class="${approx ? 'approx' : ''}" data-file="${file}">${caption(cap)}<bdi class="pp" dir="ltr">${esc(pages)}</bdi></a>`;
      if (level === 1) {
        li.innerHTML = `<details><summary>${a}</summary><ul></ul></details>`;
        chapter = li;
        stack.push([level, li.querySelector('ul')]);
      } else {
        li.innerHTML = a + '<ul></ul>';
        stack.push([level, li.querySelector('ul')]);
      }
      stack[stack.length - 2][1].appendChild(li);
      if (file === here) {
        if (chapter) chapter.querySelector('details').open = true;
        // The entry the hash names, else the file's first entry.
        if (!current || (location.hash && href.endsWith(location.hash))) current = li.querySelector('a');
      }
    }
    // Headings of this page that the printed contents does not list, under the current entry.
    if (current) {
      const known = new Set(BOOK.toc.map(r => r[0]));
      // Not the "מסופקים:" labels: there are dozens on a page and they all read alike.
      const items = $$('main h2[id], main h3[id], main h4[id]').filter(h => !known.has(h.id) && !h.classList.contains('label'));
      if (items.length) {
        const ul = current.parentElement.querySelector(':scope > ul') || current.parentElement.appendChild(document.createElement('ul'));
        ul.classList.add('inpage');
        for (const h of items) {
          const li = document.createElement('li');
          li.className = 'sub ' + h.tagName.toLowerCase();
          const c = h.cloneNode(true);
          c.querySelectorAll('sup.fn, a.pg, small').forEach(x => x.remove());   // note numbers out of the title
          li.innerHTML = `<a href="#${h.id}">${esc(c.textContent.trim().slice(0, 70))}</a>`;
          ul.appendChild(li);
        }
      }
    }
    $$('ul:empty', root).forEach(u => u.remove());
    nav.appendChild(root);
    if (current) { current.classList.add('here'); current.scrollIntoView({ block: 'center' }) }
    // Mark the heading being read.
    const heads = $$('main h1[id], main h2[id], main h3[id], main h4[id]');
    // Contents entries of this file ("053.html#t087") as well as its in-page headings ("#h1234").
    const links = new Map($$('a[href]', nav).filter(a => a.hash && a.pathname === location.pathname)
      .map(a => [a.hash.slice(1), a]));
    let lit = null;
    const spy = () => {
      let cur = null;
      for (const h of heads) { if (h.getBoundingClientRect().top > 120) break; cur = h }
      const a = cur && links.get(cur.id);
      if (a && a !== lit) { lit?.classList.remove('reading'); a?.classList.add('reading'); lit = a; a?.scrollIntoView({ block: 'nearest' }) }
    };
    addEventListener('scroll', spy, { passive: true });
    spy();
    // Clicking a chapter title navigates; the triangle-free summary would otherwise only toggle.
    $$('summary > a', nav).forEach(a => a.addEventListener('click', e => e.stopPropagation()));
  }

  // ---------------------------------------------------------------- modes
  function setMode(mode) {
    document.body.classList.toggle('mode-arg', mode === 'arg');
    $$('details.ex').forEach(d => d.open = mode !== 'arg');
    $$('[data-mode]').forEach(b => b.setAttribute('aria-pressed', b.dataset.mode === mode));
    store.set('mode', mode);
  }
  function setScan(on, remember = true) {
    document.body.classList.toggle('scan-on', on);
    $$('.toggle-scan').forEach(b => b.setAttribute('aria-pressed', on));
    if (remember) store.set('scan', on ? '1' : '0');   // only a reader's choice, not the default
    if (on) syncScan(true);
  }

  // ---------------------------------------------------------------- footnotes
  let pop;
  function closePop() { if (pop) { pop.remove(); pop = null } }
  function openPop(a) {
    closePop();
    const li = document.getElementById(a.hash.slice(1));
    if (!li) return;
    pop = document.createElement('div');
    pop.className = 'pop';
    const body = li.cloneNode(true);
    body.querySelector('.nb')?.remove();
    pop.innerHTML = body.innerHTML + `<div class="go"><a href="${a.hash}">ברשימת ההערות</a></div>`;
    document.body.appendChild(pop);
    const r = a.getBoundingClientRect();
    const w = pop.offsetWidth;
    let left = Math.min(Math.max(8, r.left + r.width / 2 - w / 2), innerWidth - w - 8);
    pop.style.left = left + scrollX + 'px';
    pop.style.top = r.bottom + scrollY + 6 + 'px';
  }

  // ---------------------------------------------------------------- scan panel
  let shown = null, pinned = false;
  function pageInView() {
    const line = innerHeight * 0.3;
    let page = document.body.dataset.first || null, el = null;
    for (const a of $$('main a.pg')) {
      if (a.getBoundingClientRect().top > line) break;
      page = a.dataset.p; el = a;
    }
    return [page, el];
  }
  function showScan(page) {
    const view = $('.scanview'), label = $('.scanbar b'), pdf = $('.scanbar .pdf');
    if (!view || page === shown) return;
    shown = page;
    label.textContent = page ?? '—';
    const s = page && BOOK.scans[page];
    if (s) {
      view.innerHTML = `<img alt="עמוד ${page} בדפוס" src="${s[0]}">`;
      pdf.href = s[1];
      pdf.hidden = false;
    } else {
      view.innerHTML = '<div class="none">אין סריקה לעמוד זה</div>';
      pdf.hidden = true;
    }
    $$('main a.pg.cur').forEach(a => a.classList.remove('cur'));
    $$(`main a.pg[data-p="${page}"]`).forEach(a => a.classList.add('cur'));
  }
  function syncScan(force) {
    if (!document.body.classList.contains('scan-on') || (pinned && !force)) return;
    showScan(pageInView()[0]);
  }
  function step(d) {
    const keys = Object.keys(BOOK.scans).map(Number).sort((a, b) => a - b);
    const i = keys.indexOf(Number(shown));
    const next = keys[Math.min(Math.max(i + d, 0), keys.length - 1)];
    if (next === undefined) return;
    pinned = true;
    showScan(String(next));
  }

  // ---------------------------------------------------------------- page jump
  function jump(n) {
    const href = BOOK.pages[n];
    if (!href) return false;
    const [file, hash] = href.split('#');
    if (file === here) { location.hash = hash; document.getElementById(hash)?.scrollIntoView() }
    else location.href = href;
    return true;
  }

  // ---------------------------------------------------------------- search
  // Quotation marks, geresh and maqaf vary in the OCR and in how people type.
  const norm = s => s.normalize('NFC').replace(/[֑-ׇ]/g, '').replace(/[״"”“׳'`’]/g, '"')
    .replace(/[־–—-]/g, ' ').replace(/\s+/g, ' ');
  let index = null, panel = null;
  async function loadIndex() {
    if (!index) {
      const data = await (await fetch('search.json')).json();
      index = data.rows.map(([f, id, page, text]) => ({ href: data.files[f] + '#' + id, page, text, n: norm(text) }));
    }
    return index;
  }
  function snippet(text, q) {
    const n = norm(text), i = n.indexOf(q);
    // norm() keeps string length except for collapsed spaces; locate on the normalized text.
    const a = Math.max(0, i - 60), b = Math.min(n.length, i + q.length + 80);
    return (a ? '…' : '') + esc(n.slice(a, i)) + '<mark>' + esc(n.slice(i, i + q.length)) + '</mark>' + esc(n.slice(i + q.length, b)) + (b < n.length ? '…' : '');
  }
  async function runSearch(qraw) {
    const out = $('.search-results', panel);
    const q = norm(qraw.trim());
    if (q.length < 2) { out.innerHTML = ''; return }
    out.innerHTML = '<p class="hint">טוען…</p>';
    const rows = await loadIndex();
    const hits = rows.filter(r => r.n.includes(q));
    const shown = hits.slice(0, 300);
    out.innerHTML = `<p class="hint">${hits.length} תוצאות${hits.length > shown.length ? ' (מוצגות 300 הראשונות)' : ''}</p>` +
      shown.map(r => `<a href="${r.href.replace('#', '?hl=' + encodeURIComponent(qraw.trim()) + '#')}"><b>${r.page ? 'עמ׳ ' + r.page : ''}</b> ${snippet(r.text, q)}</a>`).join('');
  }
  function openSearch() {
    if (!panel) {
      panel = document.createElement('div');
      panel.className = 'search';
      panel.innerHTML = '<div class="search-box"><input type="search" placeholder="חיפוש בכל הספר (לפחות שתי אותיות)" aria-label="חיפוש"><button class="close-search" title="סגירה">✕</button></div><div class="search-results"></div>';
      document.body.appendChild(panel);
      let t;
      $('input', panel).addEventListener('input', e => { clearTimeout(t); t = setTimeout(() => runSearch(e.target.value), 250) });
      $('.close-search', panel).addEventListener('click', () => panel.hidden = true);
    }
    panel.hidden = false;
    $('input', panel).focus();
  }
  function highlight() {
    const q = new URLSearchParams(location.search).get('hl');
    const target = location.hash && document.getElementById(location.hash.slice(1));
    if (!q || !target) return;
    const nq = norm(q);
    // Same replacements as norm(), one character for one, so offsets stay valid.
    const keep = s => s.replace(/[֑-ׇ]/g, '​').replace(/[״"”“׳'`’]/g, '"').replace(/[־–—-]/g, ' ').replace(/\s/g, ' ');
    const walker = document.createTreeWalker(target, NodeFilter.SHOW_TEXT);
    const nodes = [];
    while (walker.nextNode()) nodes.push(walker.currentNode);
    for (const node of nodes) {
      const i = keep(node.data).indexOf(nq);
      if (i < 0) continue;
      const range = document.createRange();
      range.setStart(node, i); range.setEnd(node, i + nq.length);
      range.surroundContents(document.createElement('mark'));
    }
  }

  // ---------------------------------------------------------------- wire up
  document.addEventListener('DOMContentLoaded', () => {
    buildToc();
    if ($('details.ex')) setMode(store.get('mode', 'full'));
    else $$('[data-mode]').forEach(b => b.closest('.seg')?.remove());
    if ($('aside.scan')) setScan(store.get('scan', innerWidth > 1300 ? '1' : '0') === '1', false);
    // Anchors land below the sticky bar, whose height changes with the width (three rows on a phone).
    const bar = $('.bar');
    const pad = () => { if (bar) document.documentElement.style.scrollPaddingTop = bar.offsetHeight + 12 + 'px' };
    pad(); if (bar && window.ResizeObserver) new ResizeObserver(pad).observe(bar);
    if (location.hash) $(location.hash.replace(/[^\w#-]/g, ''))?.scrollIntoView();
    else $$('.toggle-scan').forEach(b => b.remove());
    if (store.get('toc', '1') === '0') document.body.classList.add('toc-off');

    $$('[data-mode]').forEach(b => b.addEventListener('click', () => setMode(b.dataset.mode)));
    $$('.open-search').forEach(b => b.addEventListener('click', openSearch));
    document.addEventListener('keydown', e => {
      if (e.key === '/' && !e.target.closest('input')) { e.preventDefault(); openSearch() }
      if (e.key === 'Escape' && panel) panel.hidden = true;
    });
    $$('.toggle-scan').forEach(b => b.addEventListener('click', () => setScan(!document.body.classList.contains('scan-on'))));
    $$('.toggle-toc').forEach(b => b.addEventListener('click', () => {
      if (innerWidth <= 820) { document.body.classList.toggle('toc-open'); return }
      const off = document.body.classList.toggle('toc-off');
      store.set('toc', off ? '0' : '1');
    }));
    $$('form.jump').forEach(f => f.addEventListener('submit', e => {
      e.preventDefault();
      const n = f.n.value.trim();
      f.querySelector('output').textContent = jump(n) ? '' : 'אין עמוד ' + n;
    }));

    document.addEventListener('click', e => {
      const fn = e.target.closest('sup.fn a');
      if (fn) { e.preventDefault(); openPop(fn); return }
      if (pop && (!e.target.closest('.pop') || e.target.closest('.pop a'))) closePop();
      const pg = e.target.closest('a.pg');
      if (pg && document.body.classList.contains('scan-on')) { pinned = true; showScan(pg.dataset.p) }
    });
    document.addEventListener('keydown', e => { if (e.key === 'Escape') { closePop(); document.body.classList.remove('toc-open') } });

    $('.scanbar .prev')?.addEventListener('click', () => step(-1));
    $('.scanbar .next')?.addEventListener('click', () => step(1));
    $('.scanbar .sync')?.addEventListener('click', () => { pinned = false; shown = null; syncScan(true) });
    $('.scanbar .close')?.addEventListener('click', () => setScan(false));
    $('.scanview')?.addEventListener('click', e => { if (e.target.tagName === 'IMG') e.currentTarget.classList.toggle('zoom') });
    let ticking = false;
    addEventListener('scroll', () => {
      if (ticking) return;
      ticking = true;
      requestAnimationFrame(() => { ticking = false; pinned = false; syncScan() });
    }, { passive: true });

    // An address like …#page-54 from another page, or ?p=54.
    const q = new URLSearchParams(location.search).get('p');
    if (q) jump(q);
    if (location.hash) {
      const t = document.getElementById(location.hash.slice(1));
      t?.closest('details')?.setAttribute('open', '');
      highlight();
      t?.scrollIntoView({ block: 'center' });
    }
  });
})();
