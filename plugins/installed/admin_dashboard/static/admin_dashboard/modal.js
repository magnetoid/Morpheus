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
 */
(function () {
  'use strict';
  const Morph = window.Morph || (window.Morph = {});
  let dlg = null;      // the open dialog
  let opener = null;   // the link that opened it
  let selector = '';   // the part of the page it shows
  let snap = '';       // what the forms held when shown; null = always unsaved
  let busy = false;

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
      s.textContent = old.textContent;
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
    if (head) drop(head);
    // A form whose Save sits in the page's heading has it at the foot here.
    root.querySelectorAll('[data-modal-foot]').forEach(function (el) {
      el.classList.add('morph-modal__foot');
      root.append(el);
    });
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
    slot.replaceChildren.apply(slot, Array.from(root.childNodes));
    uniqueIds(slot);
    runScripts(slot);
    if (window.htmx) window.htmx.process(slot);
    // What every widget (rich text, uploader, icons) already binds new content on.
    slot.dispatchEvent(new CustomEvent('htmx:afterSwap', { bubbles: true, detail: { target: slot, elt: slot } }));
    const first = slot.querySelector('[autofocus], input:not([type=hidden]):not([type=file]), select, textarea');
    if (first) first.focus({ preventScroll: true });
    slot.scrollTop = 0;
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
    d.innerHTML = '<div class="morph-modal__head"><h2 id="morph-modal-title" data-modal-title class="text-base font-semibold"></h2>'
      + '<button type="button" class="btn btn-ghost p-1.5 text-lg" data-modal-close aria-label="Close">&times;</button></div>'
      + '<div class="morph-modal__body morph-modal__slot" data-modal-slot></div>';
    d.addEventListener('click', onClick);
    d.addEventListener('submit', onSubmit);
    d.addEventListener('cancel', function (e) { if (e.target === d) e.preventDefault(); });
    d.addEventListener('mousedown', function (e) { d._downOutside = e.target === d; });
    d.addEventListener('keydown', function (e) {
      if (e.key !== 'Escape' || e.target.closest('dialog') !== d) return;
      e.preventDefault();
      const ask = document.getElementById('morph-confirm-modal');
      if (ask && !ask.hidden) return;  // the question's own Escape
      e.stopPropagation();
      tryClose();
    });
    document.body.appendChild(d);
    return d;
  }

  function close() {
    if (!dlg) return;
    const d = dlg, back = opener;
    dlg = null;
    opener = null;
    const ask = document.getElementById('morph-confirm-modal');
    if (ask && d.contains(ask)) {
      if (!ask.hidden) ask.querySelector('[data-mc-cancel]').click();
      document.body.appendChild(ask);
    }
    if (d.open) d.close();
    d.remove();
    if (back && back.isConnected) back.focus({ preventScroll: true });
  }

  function tryClose() {
    if (busy) return;
    if (!dirty()) { close(); return; }
    Morph.confirm({
      title: 'Close without saving?',
      message: 'What you entered here will be lost.',
      cta: 'Close',
      danger: true,
    }).then(function (ok) { if (ok) close(); });
  }

  function onClick(e) {
    if (e.target.closest('[data-modal-close]')) { tryClose(); return; }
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
        return r.text().then(function (text) { left = answer(r, parse(text)); });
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
  function answer(r, doc) {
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
    close();
    told.forEach(function (m) { Morph.toast(m.message, m.level); });
    // Read the page behind again, where it is scrolled to.
    window.htmx.ajax('GET', location.pathname + location.search, {
      source: document.body, target: '#main-content', select: '#main-content', swap: 'outerHTML',
    });
    return false;
  }

  Morph.modal = {
    open: function (link) {
      if (busy) return;
      busy = true;
      link.classList.add('is-working');
      const wanted = link.getAttribute('data-modal');
      fetch(link.href, { credentials: 'same-origin' })
        .then(function (r) { return r.text().then(function (t) { return [r, parse(t)]; }); })
        .then(function (got) {
          selector = wanted || '';
          const source = got[0].ok && part(got[1]);
          if (!source || !got[1].querySelector('#main-content')) { location.href = link.href; return; }
          Morph.modal.dismiss();
          opener = link;
          dlg = build();
          // Everything outside an open dialog is out of reach, the question too.
          const ask = document.getElementById('morph-confirm-modal');
          if (ask) dlg.appendChild(ask);
          dlg.showModal();
          show(source, got[0].url, link.getAttribute('data-modal-title'));
          flashes(got[1]).forEach(function (m) { Morph.toast(m.message, m.level); });
          snap = state();
          // An editor may rewrite its field as it mounts; that is not an edit.
          const shown = dlg;
          setTimeout(function () { if (dlg === shown && !shown._touched) snap = state(); }, 400);
          ['input', 'change'].forEach(function (n) {
            shown.addEventListener(n, function () { shown._touched = true; });
          });
        })
        .catch(function () { location.href = link.href; })
        .then(function () { busy = false; link.classList.remove('is-working'); });
    },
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
