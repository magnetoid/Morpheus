/* Moved out of admin_dashboard/base.html so browsers cache it instead of
   downloading it with every page (v0.231.1). Loaded at the same spot, not deferred. */
  lucide.createIcons();
  (() => {
    // (Mobile drawer open/close is wired ONCE, in the drawer block near the
    // end of <body> — this block used to double-wire the same buttons with
    // competing classes, which killed the backdrop fade.)
    // Desktop (>=1024px) collapse toggle — slides the in-flow sidebar away and
    // the content reclaims the space. Persisted; restored before paint by the
    // inline script at the top of <body>.
    const tgl = document.getElementById('sidebar-toggle');
    tgl?.addEventListener('click', () => {
      const collapsed = document.body.classList.toggle('sidebar-collapsed');
      try { localStorage.setItem('morph:sidebar-collapsed', collapsed ? '1' : '0'); } catch (_) {}
    });
    document.addEventListener('keydown', (e) => {
      if ((e.metaKey || e.ctrlKey) && e.key === '\\') { e.preventDefault(); tgl?.click(); }
    });
    // Collapsed, the sidebar is icons only: hovering or focusing one shows its
    // name beside it. One label for the page, placed in the window, because the
    // nav scrolls and would clip anything drawn inside it.
    const sidebarEl = document.getElementById('sidebar');
    const tip = document.createElement('div');
    tip.id = 'nav-tip';
    tip.hidden = true;
    tip.setAttribute('aria-hidden', 'true');
    document.body.appendChild(tip);
    const hideTip = () => { tip.hidden = true; };
    const showTip = (link) => {
      if (!document.body.classList.contains('sidebar-collapsed') || window.innerWidth < 1024) return hideTip();
      const label = (link.querySelector('span')?.textContent || '').trim();
      if (!label) return hideTip();
      tip.textContent = label;
      tip.hidden = false;
      const r = link.getBoundingClientRect();
      tip.style.left = Math.round(r.right + 8) + 'px';
      tip.style.top = Math.round(r.top + r.height / 2 - tip.offsetHeight / 2) + 'px';
    };
    sidebarEl?.addEventListener('mouseover', (e) => { const a = e.target.closest('.nav-link'); if (a) showTip(a); else hideTip(); });
    sidebarEl?.addEventListener('mouseleave', hideTip);
    sidebarEl?.addEventListener('focusin', (e) => { const a = e.target.closest('.nav-link'); if (a) showTip(a); });
    sidebarEl?.addEventListener('focusout', hideTip);
    sidebarEl?.addEventListener('scroll', hideTip, { capture: true, passive: true });
    tgl?.addEventListener('click', hideTip);
    // Menus (the account menu, the bell, row and page actions, the date range,
    // Columns) are opened by one piece of code, Morph.menus in dashboard.js.


    // Sidebar mode (sections vs settings categories) and its active entry come
    // from the server: #main-content carries data-nav-mode / -section /
    // -category (admin_dashboard/navigation.py). The sidebar DOM persists
    // across htmx-boosted navigation, so after a swap they are re-read from
    // the new #main-content — never guessed from the URL in a second place.
    const navMain = document.getElementById('nav-main');
    const navSettings = document.getElementById('nav-settings');
    const settingsBackRow = document.getElementById('settings-back-row');
    function markActive(links, attr, value, on) {
      links.forEach(a => {
        const hit = on && a.dataset[attr] === value;
        a.classList.toggle('active', hit);
        if (hit) a.setAttribute('aria-current', 'page'); else a.removeAttribute('aria-current');
      });
    }
    // A section folds open to its pages: the section you are in opens, and the
    // others keep the state you left them in, across htmx-boosted navigation.
    const OPEN_KEY = 'morph:nav-open';
    function openGroups() {
      try { return new Set(JSON.parse(localStorage.getItem(OPEN_KEY) || '[]')); } catch (_) { return new Set(); }
    }
    function applyGroups(current) {
      const open = openGroups();
      navMain?.querySelectorAll('.nav-group.has-children').forEach(g => {
        const on = g.dataset.group === current || open.has(g.dataset.group);
        g.classList.toggle('is-open', on);
        g.querySelector('[data-nav-toggle]')?.setAttribute('aria-expanded', String(on));
      });
    }
    navMain?.addEventListener('click', e => {
      const btn = e.target.closest('[data-nav-toggle]');
      if (!btn) return;
      e.preventDefault();
      const group = btn.closest('.nav-group');
      const on = !group.classList.contains('is-open');
      group.classList.add('is-moving');  // motion.css folds it only on a click
      group.classList.toggle('is-open', on);
      btn.setAttribute('aria-expanded', String(on));
      const open = openGroups();
      if (on) open.add(group.dataset.group); else open.delete(group.dataset.group);
      try { localStorage.setItem(OPEN_KEY, JSON.stringify([...open])); } catch (_) {}
    });
    window.Morph = window.Morph || {};
    window.Morph.syncSidebarMode = function () {
      const main = document.getElementById('main-content');
      if (!main) return;
      // The top bar's Help names this page's app: read from #main-content too.
      const help = document.getElementById('page-help-link');
      if (help) {
        const url = main.dataset.helpUrl || '';
        help.hidden = !url;
        if (url) {
          help.setAttribute('href', url);
          help.title = main.dataset.helpTitle || 'Help';
          help.setAttribute('aria-label', help.title);
        } else {
          help.removeAttribute('href');
        }
      }
      if (!navMain || !navSettings) return;
      const inSettings = main.dataset.navMode === 'settings';
      // Clear any lingering exit-animation class — under boosted nav the
      // sidebar DOM persists, so a stale slide-out-left would blank the menu.
      navMain.classList.remove('slide-out-left');
      navMain.style.display = inSettings ? 'none' : 'block';
      navSettings.style.display = inSettings ? 'block' : 'none';
      if (settingsBackRow) settingsBackRow.style.display = inSettings ? 'block' : 'none';
      const section = main.dataset.navSection || '';
      markActive(navMain.querySelectorAll('.nav-link[data-section]'), 'section', section, !inSettings && section !== '');
      markActive(navMain.querySelectorAll('.nav-sublink[data-tab]'), 'tab', main.dataset.navTab || '', !inSettings);
      applyGroups(inSettings ? '' : section);
      markActive(navSettings.querySelectorAll('.nav-link[data-category]'), 'category', main.dataset.navCategory || '', inSettings);
      // The current page's entry can sit below the fold of a long menu: scroll the
      // menu (never the page) until it shows.
      const menu = inSettings ? navSettings : navMain;
      const here = [...menu.querySelectorAll('.nav-link.active, .nav-sublink.active')].pop()?.getBoundingClientRect();
      const box = menu.getBoundingClientRect();
      if (here?.height && (here.top < box.top || here.bottom > box.bottom)) {
        menu.scrollTop += here.top - box.top - (box.height - here.height) / 2;
      }
      // On a narrow screen the section tabs scroll sideways; bring the active
      // one into view without moving the page.
      main.querySelectorAll('.hub-tabs__row, .hub-subtabs').forEach(row => {
        const on = row.querySelector('.is-active');
        if (on && row.scrollWidth > row.clientWidth) row.scrollLeft = Math.max(0, on.offsetLeft - row.offsetLeft - 16);
      });
    };
    window.Morph.syncSidebarMode();

    // Animate the swap when clicking the Settings link without a full page nav.
    document.getElementById('settings-link')?.addEventListener('click', e => {
      navMain?.classList.add('slide-out-left');
      // Let CSS transition play, then navigate.
      setTimeout(() => { /* default link nav happens */ }, 180);
    });
  })();
