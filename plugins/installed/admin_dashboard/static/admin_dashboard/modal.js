/**
 * Morph.modal — a form page opened over the page it was reached from.
 *
 *   <a href="/dashboard/…/new/" data-modal>Add</a>
 *   <a href="?add=1#rate-form" data-modal="#rate-form">Add a rate</a>
 *
 * A click fetches the link's page and shows its #main-content (or the element
 * the attribute names) in one dialog. The form posts where its own page would
 * post it, so a view needs no change: a redirect is a save (the dialog closes and
 * the page behind it is read again), anything else is the form again, with its
 * errors. Ctrl, Cmd or middle click, and a browser without this script, open the
 * page itself. `data-modal-follow` goes to the saved record instead of staying.
 *
 * The dialog is as large as its form needs, up to most of the window (v0.209.0). Its head steps through the list the link came
 * from and opens the form on its own page; its foot
 * holds the form's own Save and what to do after it; a long form gets a list of its
 * parts. `data-modal-once` is an action that is not repeated (a refund, an import).
 */
(function () {
  'use strict';
  const Morph = window.Morph || (window.Morph = {});
  let dlg = null;      // the open dialog
  let opener = null;   // the link that opened it
  let selector = '';   // the part of the page it shows
  let snap = '';       // what the forms held when shown; null = always unsaved
  let busy = false;

  let saver = null;    // the form's own Save, held in the dialog's foot
  let stale = false;   // saved, but the page behind still shows what it did before

  const $ = (name) => dlg.querySelector('[data-modal-' + name + ']');
  const body = () => dlg.querySelector('[data-modal-slot]');

  function parse(text) { return new DOMParser().parseFromString(text, 'text/html'); }

  // The part of a fetched page the dialog shows, or null when it has none (a
  // sign-in page, an error page).
  function part(doc) { return doc.querySelector(selector || '#main-content'); }

  function flashes(doc) {
    return Array.from(doc.querySelectorAll('template[data-flash]')).map(function (t) {
      return { level: t.dataset.level, message: t.content.textContent.trim() };
    });
  }

  function state() {
    return Array.from(dlg.querySelectorAll('form')).map(function (f) {
      return Array.from(new FormData(f)).map(function (p) {
        return p[0] + '=' + (p[1] instanceof File ? p[1].name + p[1].size : p[1]);
      }).join('&');
    }).join('\n');
  }

  function dirty() { return !!dlg && (snap === null || state() !== snap); }

  // Two elements with one id: a label, or a button's form="…", would reach the
  // one on the page behind.
  function uniqueIds(root) {
    root.querySelectorAll('[id]').forEach(function (el) {
      const id = el.id;
      if (document.getElementById(id) === el) return;
      const fresh = 'm-' + id;
      ['for', 'form', 'aria-labelledby', 'aria-describedby', 'list'].forEach(function (a) {
        root.querySelectorAll('[' + a + '="' + CSS.escape(id) + '"]').forEach(function (n) { n.setAttribute(a, fresh); });
      });
      el.id = fresh;
    });
  }

  function runScripts(root) {
    root.querySelectorAll('script').forEach(function (old) {
      const s = document.createElement('script');
      Array.from(old.attributes).forEach(function (a) { s.setAttribute(a.name, a.value); });
      // In a block: shown twice, a form's top-level `const` would be declared twice.
      const plain = !old.src && /^(|text\/javascript)$/.test(old.type);
      s.textContent = plain ? '{\n' + old.textContent + '\n}' : old.textContent;
      old.replaceWith(s);
    });
  }

  // Takes an element out, and the rows it leaves empty with it.
  function drop(el) {
    const up = el.parentElement;
    el.remove();
    if (up && up.parentElement && !up.children.length && !up.textContent.trim()) drop(up);
  }

  function show(source, url, title) {
    const root = document.importNode(source, true);
    root.querySelectorAll('[data-flash], [data-modal-skip], .hub-tabs, nav[aria-label="Breadcrumb"]').forEach(drop);
    root.querySelectorAll('a').forEach(function (a) { if (/^←/.test(a.textContent.trim())) drop(a); });
    const head = root.querySelector(selector ? 'h1, h2, h3' : 'h1');
    const text = title || (head && head.textContent.trim()) || '';
    const actions = $('actions');
    actions.replaceChildren();
    if (head) {
      // Links beside the page's heading ("View on storefront") go in the head.
      const row = head.parentElement;
      const links = Array.from(row.children).filter(function (n) { return n !== head; });
      if (row !== root && links.length && links.every(function (n) { return n.matches('a.btn'); })) {
        links.forEach(function (n) {
          n.setAttribute('href', new URL(n.getAttribute('href'), url).href);
          actions.append(n);
        });
      }
      drop(head);
    }
    // Addresses in the page are relative to it, not to the page behind.
    root.querySelectorAll('form').forEach(function (f) {
      f.setAttribute('action', new URL(f.getAttribute('action') || '', url).href);
      f.removeAttribute('data-ajax');
      f.removeAttribute('data-morph-dirty');
    });
    root.querySelectorAll('a[href]').forEach(function (a) {
      a.setAttribute('href', new URL(a.getAttribute('href'), url).href);
    });
    dlg.querySelector('[data-modal-title]').textContent = text;
    const slot = body();
    const page = document.createElement('div');
    page.className = 'morph-modal__page' + (root.querySelector('.card') ? '' : ' card card-padded');
    page.append.apply(page, Array.from(root.childNodes));
    $('foot-bar').replaceChildren();
    slot.replaceChildren(page);
    uniqueIds(slot);
    dlg.dataset.size = 'large';  // the parts are measured at the largest
    twoColumns(page);
    foot(page);
    runScripts(slot);
    if (window.htmx) window.htmx.process(slot);
    // What every widget (rich text, uploader, icons) already binds new content on.
    slot.dispatchEvent(new CustomEvent('htmx:afterSwap', { bubbles: true, detail: { target: slot, elt: slot } }));
    outline(page);
    dlg.dataset.size = sizeFor(page);
    position();
    const first = slot.querySelector('[autofocus]')
      || slot.querySelector('input:not([type=hidden]):not([type=file]), select, textarea');
    if (first) first.focus({ preventScroll: true });
    slot.scrollTop = 0;
  }

  // ── Filling the room ───────────────────────────────────────────────────
  // A form's cards side by side, in their order, split where the columns come
  // out most alike.
  function twoColumns(page) {
    if (page.clientWidth < 1000) return;
    page.querySelectorAll('form').forEach(function (form) {
      const cards = Array.from(form.children).filter(function (n) { return n.matches('.card'); });
      if (cards.length < 2 || getComputedStyle(form).display === 'grid') return;
      const tall = cards.map(function (c) { return c.offsetHeight; });
      const sum = function (list) { return list.reduce(function (a, n) { return a + n; }, 0); };
      if (sum(tall) < window.innerHeight * 0.6) return;  // short enough as it is
      let at = 1, best = Infinity;
      for (let i = 1; i < cards.length; i += 1) {
        const height = Math.max(sum(tall.slice(0, i)), sum(tall.slice(i)));
        if (height < best) { best = height; at = i; }
      }
      const grid = document.createElement('div');
      grid.className = 'morph-modal__cols';
      cards[0].before(grid);
      [cards.slice(0, at), cards.slice(at)].forEach(function (list) {
        const col = document.createElement('div');
        col.className = 'space-y-4';
        col.append.apply(col, list);
        grid.append(col);
      });
    });
  }

  // As wide as what it holds: a few fields, an ordinary form, or a long one.
  function sizeFor(page) {
    if (!$('outline').hidden || page.querySelector('.morph-modal__cols, table')) return 'large';
    const fields = Array.from(page.querySelectorAll('input, select, textarea')).filter(function (f) {
      return f.type !== 'hidden' && f.offsetParent;
    });
    const writing = page.querySelector('[data-richtext]') || fields.some(function (f) { return f.rows >= 8; });
    return writing || fields.length > 5 ? 'medium' : 'small';
  }

  // A long form's parts, listed beside it.
  function outline(page) {
    const rail = $('outline');
    rail.replaceChildren();
    const heads = Array.from(page.querySelectorAll('h2, h3')).filter(function (h) {
      return h.offsetParent && h.textContent.trim();
    });
    rail.hidden = heads.length < 3;
    if (rail.hidden) return;
    heads.forEach(function (h) {
      const b = document.createElement('button');
      b.type = 'button';
      b.textContent = h.textContent.trim().replace(/\s+/g, ' ');
      const part = h.closest('.card') || h.parentElement;
      if (part.querySelector('.field-error, .errorlist')) b.classList.add('has-error');
      b.addEventListener('click', function () { h.scrollIntoView({ block: 'start' }); });
      rail.append(b);
    });
  }

  // ── The foot: Save, and what comes after it ────────────────────────────
  function foot(page) {
    const bar = $('foot-bar');
    saver = null;
    const note = document.createElement('span');
    note.className = 'morph-modal__note';
    note.setAttribute('data-modal-note', '');
    note.setAttribute('role', 'status');
    bar.append(note);

    // A page whose buttons sit in its heading.
    page.querySelectorAll('[data-modal-foot]').forEach(function (el) {
      Array.from(el.children).forEach(function (n) { bar.append(n); });
      drop(el);
    });
    const cancels = Array.from(dlg.querySelectorAll('[data-modal-slot] a, [data-modal-foot-bar] a'));
    cancels.forEach(function (a) { if (/^cancel$/i.test(a.textContent.trim())) drop(a); });

    const saves = Array.from(dlg.querySelectorAll('form button.btn-primary:not([type=button]), button.btn-primary[form]'))
      .filter(function (b) { return b.form && (b.form.getAttribute('method') || '').toLowerCase() === 'post'; });
    const cancel = document.createElement('button');
    cancel.type = 'button';
    cancel.className = 'btn';
    cancel.setAttribute('data-modal-close', '');
    cancel.textContent = saves.length === 1 ? 'Cancel' : 'Close';
    // Several Saves: each stays with its own form.
    if (saves.length === 1) {
      saver = saves[0];
      const form = saver.form;
      if (!form.id) form.id = 'morph-modal-form';
      const up = saver.parentElement;
      saver.setAttribute('form', form.id);
      bar.append(saver);
      if (up !== bar && !up.children.length && !up.textContent.trim()) drop(up);
    }
    const choices = saver ? nextSteps() : [];
    if (choices.length > 1) bar.append(afterSelect(choices));
    bar.append(cancel);
    if (saver) bar.append(saver);
  }

  // The rows the opener's list has, and where the opener is among them.
  function rows() {
    const row = opener && opener.closest('tr');
    if (!row || opener.hasAttribute('data-modal-once')) return { list: [], at: -1 };
    const of = function (tr) { return tr.querySelector('a[data-modal]'); };
    const list = Array.from(row.parentElement.children).filter(of);
    return { list: list.map(of), at: list.indexOf(row) };
  }

  function nextSteps() {
    if (opener.hasAttribute('data-modal-once') || opener.hasAttribute('data-modal-follow')) return [];
    const r = rows();
    if (r.at >= 0) {
      const steps = [['close', 'close'], ['stay', 'keep it open']];
      if (r.list.length > 1) steps.push(['next', 'go to the next one']);
      return steps;
    }
    if (/[?&]add=|\/(new|create)\/?$/.test(opener.getAttribute('href'))) {
      return [['close', 'close'], ['again', 'add another']];
    }
    return [];
  }

  // What was chosen last, kept apart for adding and for editing.
  function recall(key) { try { return localStorage.getItem('morph:modal:' + key) || ''; } catch (_) { return ''; } }
  function keep(key, value) { try { localStorage.setItem('morph:modal:' + key, value); } catch (_) { /* private mode */ } }

  function afterSelect(choices) {
    const kind = choices[1][0] === 'again' ? 'after-add' : 'after-edit';
    const label = document.createElement('label');
    label.className = 'morph-modal__after';
    label.append('After saving ');
    const select = document.createElement('select');
    select.className = 'input';
    select.setAttribute('data-modal-after', '');
    choices.forEach(function (c) { select.add(new Option(c[1], c[0])); });
    const last = recall(kind);
    if (choices.some(function (c) { return c[0] === last; })) select.value = last;
    select.addEventListener('change', function () { keep(kind, select.value); });
    label.append(select);
    return label;
  }

  function note() {
    if (!dlg || !$('note')) return;
    const unsaved = dirty();
    $('note').textContent = unsaved ? 'Unsaved changes' : '';
  }

  // ── Stepping through the list ──────────────────────────────────────────
  function position() {
    const r = rows();
    const some = r.at >= 0 && r.list.length > 1;
    $('pager').hidden = !some;
    const place = some ? (r.at + 1) + ' of ' + r.list.length : '';
    $('place').textContent = place;
    $('prev').disabled = !some || r.at === 0;
    $('next').disabled = !some || r.at === r.list.length - 1;
    $('page').href = opener.href;
  }

  function leave() {
    if (!dirty()) return Promise.resolve(true);
    return Morph.confirm({
      title: 'Leave without saving?',
      message: 'What you entered here will be lost.',
      cta: 'Leave',
      danger: true,
    });
  }

  function step(by) {
    if (busy) return;
    const r = rows();
    const link = r.list[r.at + by];
    if (r.at < 0 || !link) return;
    leave().then(function (ok) { if (ok) load(link); });
  }

  // Why a save was refused, above the form.
  function refuse(messages) {
    const slot = body();
    slot.querySelectorAll('[data-modal-error]').forEach(function (el) { el.remove(); });
    messages.slice().reverse().forEach(function (m) {
      const p = document.createElement('p');
      p.className = 'callout callout-error mb-4';
      p.setAttribute('data-modal-error', '');
      p.setAttribute('role', 'alert');
      p.textContent = m;
      slot.prepend(p);
    });
    slot.scrollTop = 0;
  }

  function build() {
    const d = document.createElement('dialog');
    d.className = 'morph-modal morph-modal--form';
    d.setAttribute('data-morph-modal', '');
    d.setAttribute('hx-boost', 'false');
    d.setAttribute('aria-labelledby', 'morph-modal-title');
    const icon = function (name) { return '<i data-lucide="' + name + '" class="h-4 w-4"></i>'; };
    const tool = function (attr, name, label) {
      return '<button type="button" class="btn btn-ghost p-1.5" data-modal-' + attr + ' title="' + label
        + '" aria-label="' + label + '">' + icon(name) + '</button>';
    };
    d.innerHTML = '<div class="morph-modal__head"><h2 id="morph-modal-title" data-modal-title class="text-base font-semibold"></h2>'
      + '<div class="morph-modal__tools"><span data-modal-actions class="morph-modal__tools"></span>'
      + '<span data-modal-pager class="morph-modal__tools" hidden>'
      + tool('prev', 'chevron-left', 'Previous (Alt+Up)') + '<span data-modal-place class="morph-modal__place"></span>'
      + tool('next', 'chevron-right', 'Next (Alt+Down)') + '</span>'
      + '<a data-modal-page target="_blank" rel="noopener" class="btn btn-ghost p-1.5" title="Open in a new tab" aria-label="Open in a new tab">'
      + icon('external-link') + '</a>'
      + '<button type="button" class="btn btn-ghost p-1.5 text-lg" data-modal-close title="Close (Esc)" aria-label="Close">&times;</button></div></div>'
      + '<div class="morph-modal__main"><nav data-modal-outline class="morph-modal__outline" aria-label="In this form" hidden></nav>'
      + '<div class="morph-modal__slot" data-modal-slot></div></div>'
      + '<div class="morph-modal__foot" data-modal-foot-bar></div>';
    d.addEventListener('click', onClick);
    d.addEventListener('submit', onSubmit);
    d.addEventListener('cancel', function (e) { if (e.target === d) e.preventDefault(); });
    d.addEventListener('mousedown', function (e) { d._downOutside = e.target === d; });
    d.addEventListener('keydown', function (e) {
      const asking = document.getElementById('morph-confirm-modal');
      if (!asking || asking.hidden) {
        if ((e.metaKey || e.ctrlKey) && (e.key === 'Enter' || e.key.toLowerCase() === 's')) {
          e.preventDefault();
          if (saver && !busy) saver.click();
          return;
        }
        if (e.altKey && /^Arrow(Up|Down)$/.test(e.key)
            && !e.target.closest('textarea, select, [contenteditable=true]')) {
          e.preventDefault();
          step(e.key === 'ArrowUp' ? -1 : 1);
          return;
        }
      }
      if (e.key !== 'Escape' || e.target.closest('dialog') !== d) return;
      e.preventDefault();
      const ask = document.getElementById('morph-confirm-modal');
      if (ask && !ask.hidden) return;  // the question's own Escape
      e.stopPropagation();
      tryClose();
    });
    ['input', 'change'].forEach(function (n) {
      d.addEventListener(n, function () { d._touched = true; note(); });
    });
    document.body.appendChild(d);
    return d;
  }

  function close() {
    if (!dlg) return;
    const d = dlg, back = opener;
    dlg = null;
    opener = null;
    saver = null;
    const ask = document.getElementById('morph-confirm-modal');
    if (ask && d.contains(ask)) {
      if (!ask.hidden) ask.querySelector('[data-mc-cancel]').click();
      document.body.appendChild(ask);
    }
    const toasts = document.getElementById('morph-toast-container');
    if (toasts && d.contains(toasts)) document.body.appendChild(toasts);
    if (d.open) d.close();
    // Closed already; its picture fades for a moment (motion.css). Its ids go now, or a
    // form opened meanwhile, and its scripts, would find this one's fields.
    d.inert = true;
    d.querySelectorAll('[id]').forEach(function (el) { el.removeAttribute('id'); });
    setTimeout(function () { d.remove(); }, 200);
    if (back && back.isConnected) back.focus({ preventScroll: true });
  }

  // Read the page behind again, where it is scrolled to.
  function refresh() {
    stale = false;
    window.htmx.ajax('GET', location.pathname + location.search, {
      source: document.body, target: '#main-content', select: '#main-content', swap: 'outerHTML',
    });
  }

  function tryClose() {
    if (busy) return;
    leave().then(function (ok) {
      if (!ok) return;
      close();
      if (stale) refresh();
    });
  }

  function onClick(e) {
    if (e.target.closest('[data-modal-close]')) { tryClose(); return; }
    if (e.target.closest('[data-modal-prev]')) { step(-1); return; }
    if (e.target.closest('[data-modal-next]')) { step(1); return; }
    if (e.target === dlg) { if (dlg._downOutside) tryClose(); return; }
    const a = e.target.closest('a[href]');
    if (!a || e.metaKey || e.ctrlKey || e.shiftKey || a.target === '_blank') return;
    const to = new URL(a.href);
    const here = to.origin === location.origin && to.pathname === location.pathname;
    if (here || /^cancel$/i.test(a.textContent.trim())) {
      e.preventDefault();
      tryClose();
    }
  }

  function onSubmit(e) {
    const form = e.target;
    if (e.defaultPrevented || (form.getAttribute('method') || '').toLowerCase() !== 'post') return;
    e.preventDefault();
    delete form.dataset.morphConfirmed;
    if (busy) return;
    const btn = e.submitter;
    const url = (btn && btn.getAttribute('formaction')) || form.getAttribute('action');
    const data = new FormData(form);
    if (btn && btn.name) data.append(btn.name, btn.value);
    busy = true;
    if (btn) btn.classList.add('is-working');
    let left = false;
    fetch(url, { method: 'POST', body: data, credentials: 'same-origin' })
      .then(function (r) {
        return r.text().then(function (text) { left = answer(r, parse(text), btn); });
      })
      .catch(function () {
        if (dlg) refuse(['This could not be sent. Check your connection and try again.']);
      })
      .then(function () {
        busy = left;
        if (btn && !left) btn.classList.remove('is-working');
      });
  }

  // What the store answered a save with. True when the browser is leaving.
  function answer(r, doc, btn) {
    if (!dlg) return false;
    if (r.status >= 500 || r.status === 403) {
      refuse(['This was not saved: the store answered with an error. Try again, or open the form on its own page.']);
      return false;
    }
    const fresh = part(doc);
    const told = flashes(doc);
    const errors = told.filter(function (m) { return m.level === 'error'; });
    if (!r.redirected) {
      if (!fresh) { location.href = r.url; return true; }
      show(fresh, r.url, dlg.querySelector('[data-modal-title]').textContent);
      if (errors.length) refuse(errors.map(function (m) { return m.message; }));
      snap = null;
      note();
      return false;
    }
    if (!doc.querySelector('#main-content')) { location.href = r.url; return true; }
    if (errors.length) { refuse(errors.map(function (m) { return m.message; })); return false; }
    const follow = opener && opener.hasAttribute('data-modal-follow');
    if (follow) {
      // The answer already used up the messages the next page would show.
      try { sessionStorage.setItem('morph:flash', JSON.stringify(told)); } catch (_) { /* private mode */ }
      location.href = r.url;
      return true;
    }
    told.forEach(function (m) { Morph.toast(m.message, m.level); });
    const after = btn && btn === saver && $('after') ? $('after').value : 'close';
    const r2 = rows();
    const to = after === 'next' ? r2.list[r2.at + 1] : opener;
    // A smaller form on the same page (a menu's item) comes back to it.
    if (btn && btn !== saver && !selector && new URL(r.url).pathname === new URL(opener.href).pathname) {
      stale = true;
      load(opener);
      return true;
    }
    if (after !== 'close' && to) {
      stale = true;
      load(to);
      return true;  // load() says when it is done
    }
    close();
    refresh();
    return false;
  }

  // Shows a link's page in the dialog, opening it when it is not open.
  function load(link) {
    busy = true;
    const at = dlg;
    if (at) at.classList.add('is-loading'); else link.classList.add('is-working');
    const wanted = link.getAttribute('data-modal');
    return fetch(link.href, { credentials: 'same-origin' })
      .then(function (r) { return r.text().then(function (t) { return [r, parse(t)]; }); })
      .then(function (got) {
        if (at && dlg !== at) return;  // closed meanwhile
        selector = wanted || '';
        const source = got[0].ok && part(got[1]);
        if (!source || !got[1].querySelector('#main-content')) { close(); location.href = link.href; return; }
        opener = link;
        if (!dlg) {
          dlg = build();
          stale = false;
          // Everything outside an open dialog is out of reach: the question, the messages.
          ['morph-confirm-modal', 'morph-toast-container'].forEach(function (id) {
            const el = document.getElementById(id);
            if (el) dlg.appendChild(el);
          });
          dlg.showModal();
        }
        show(source, got[0].url, link.getAttribute('data-modal-title'));
        flashes(got[1]).forEach(function (m) { Morph.toast(m.message, m.level); });
        snap = state();
        dlg._touched = false;
        note();
        // An editor may rewrite its field as it mounts; that is not an edit.
        const shown = dlg;
        setTimeout(function () {
          if (dlg === shown && opener === link && !shown._touched) { snap = state(); note(); }
        }, 400);
      })
      .catch(function () {
        if (at && dlg === at) refuse(['This could not be opened. Check your connection and try again.']);
        else location.href = link.href;
      })
      .then(function () {
        busy = false;
        if (at) at.classList.remove('is-loading');
        if (saver) saver.classList.remove('is-working');
        link.classList.remove('is-working');
      });
  }

  Morph.modal = {
    open: function (link) { if (!busy) load(link); },
    dismiss: close,
    isOpen: function () { return !!dlg; },
  };

  document.addEventListener('click', function (e) {
    const link = e.target.closest && e.target.closest('a[data-modal]');
    if (!link || dlg || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
    // Unsaved edits on the page behind would go when it is read again, so this
    // is an ordinary link there, with its "Leave with unsaved changes?".
    if (Morph.dirty && Morph.dirty._activeForm) return;
    if (!window.htmx || !window.HTMLDialogElement) return;
    e.preventDefault();
    e.stopPropagation();  // htmx's boost listens on the link itself
    Morph.modal.open(link);
  }, true);

  document.addEventListener('DOMContentLoaded', function () {
    try {
      const told = JSON.parse(sessionStorage.getItem('morph:flash') || '[]');
      sessionStorage.removeItem('morph:flash');
      told.forEach(function (m) { Morph.toast(m.message, m.level); });
    } catch (_) { /* private mode */ }
  });

  // htmx keeps the page's markup for the Back button; the dialog is not part of it.
  document.addEventListener('htmx:beforeHistorySave', close);
  window.addEventListener('popstate', close);
  window.addEventListener('beforeunload', function (e) {
    if (dirty() && !busy) { e.preventDefault(); e.returnValue = ''; }
  });
})();
