/**
 * Morpheus dashboard — shared client utilities.
 *
 * Exposes a single `window.Morph` namespace so templates can opt into
 * richer behaviours without importing anything. Three things live here
 * for now:
 *
 *   Morph.confirm(opts) → Promise<bool>
 *     In-page confirmation modal that replaces window.confirm(). Reads
 *     `data-confirm`, `data-confirm-title`, `data-confirm-cta`,
 *     `data-confirm-danger` from the element that triggered it.
 *
 *   Morph.bulk.init(rootEl)
 *     Wires bulk selection on a list page: a "select all" checkbox in
 *     the table head, row checkboxes (with `form="bulk-form"`), and a
 *     sticky "N selected" action bar that hides when nothing is
 *     selected.
 *
 *   Morph.toast(message, level='info')
 *     Stub here — pushed into a queue that commit 2 drains into a real
 *     fixed-position toast container. Keeps API stable so callers don't
 *     change.
 */
(function () {
  'use strict';
  const Morph = window.Morph || (window.Morph = {});

  // ── Confirm modal ─────────────────────────────────────────────────────
  Morph.confirm = function (opts) {
    opts = opts || {};
    return new Promise(function (resolve) {
      const root = document.getElementById('morph-confirm-modal');
      if (!root) {
        // Modal not rendered yet → fall back to native so the action
        // is never silently lost.
        resolve(window.confirm(opts.message || 'Are you sure?'));
        return;
      }
      root.querySelector('[data-mc-title]').textContent = opts.title || 'Are you sure?';
      root.querySelector('[data-mc-message]').textContent = opts.message || '';
      const okBtn = root.querySelector('[data-mc-confirm]');
      okBtn.textContent = opts.cta || 'Confirm';
      okBtn.classList.toggle('btn-danger', !!opts.danger);
      okBtn.classList.toggle('btn-primary', !opts.danger);

      function close(answer) {
        root.hidden = true;
        document.body.style.overflow = '';
        okBtn.removeEventListener('click', onOk);
        cancelBtn.removeEventListener('click', onCancel);
        backdrop.removeEventListener('click', onCancel);
        document.removeEventListener('keydown', onKey);
        resolve(answer);
      }
      const cancelBtn = root.querySelector('[data-mc-cancel]');
      const backdrop = root.querySelector('[data-mc-backdrop]');
      function onOk() { close(true); }
      function onCancel() { close(false); }
      function onKey(e) { if (e.key === 'Escape') close(false); }
      okBtn.addEventListener('click', onOk);
      cancelBtn.addEventListener('click', onCancel);
      backdrop.addEventListener('click', onCancel);
      document.addEventListener('keydown', onKey);

      root.hidden = false;
      document.body.style.overflow = 'hidden';
      okBtn.focus();
    });
  };

  // Intercept any form / button with `data-confirm="…"` and route through
  // the modal instead of letting window.confirm fire. The attribute may sit
  // on the <form> or on the submit button that was clicked ("Update now",
  // "Purge everything"); until 2026-10-11 only the form was read, so those
  // buttons acted at once.
  function attachConfirmDelegation() {
    document.body.addEventListener('submit', function (e) {
      const form = e.target;
      if (!(form instanceof HTMLFormElement)) return;
      const btn = e.submitter && e.submitter.hasAttribute && e.submitter.hasAttribute('data-confirm')
        ? e.submitter : null;
      const src = btn || (form.hasAttribute('data-confirm') ? form : null);
      if (!src) return;
      if (form.dataset.morphConfirmed === '1') return;  // already approved → let it submit
      e.preventDefault();
      // The body is hx-boost: htmx's own submit listener on the form ignores a
      // cancelled event and sends the request anyway, so a "Delete this
      // product?" popup opened while the product was already being deleted
      // (owner's report, 2026-10-11). Stop the event here, in the capture
      // phase, so nothing below sees it; an approved form then submits as a
      // normal page request.
      e.stopPropagation();
      Morph.confirm({
        title: src.dataset.confirmTitle || undefined,
        message: src.getAttribute('data-confirm'),
        cta: src.dataset.confirmCta || 'Confirm',
        danger: src.hasAttribute('data-confirm-danger'),
      }).then(function (ok) {
        if (!ok) return;
        form.dataset.morphConfirmed = '1';
        // In the modal the form is sent by Morph.modal, which needs the event.
        if (form.closest('[data-morph-modal]')) { form.requestSubmit(btn || undefined); return; }
        if (btn && btn.name) {
          // form.submit() sends no submitter, so carry the clicked button's value.
          const carry = document.createElement('input');
          carry.type = 'hidden';
          carry.name = btn.name;
          carry.value = btn.value;
          form.appendChild(carry);
        }
        form.submit();
      });
    }, true);
  }

  // ── Bulk-select action bar ────────────────────────────────────────────
  Morph.bulk = {
    init: function (root) {
      root = root || document;
      const bar = root.querySelector('[data-bulk-bar]');
      // Bound once; the mark is a property, so a page the Back button puts
      // back (a copy of its markup, without listeners) is bound again.
      if (!bar || bar._morphBulk) return;
      bar._morphBulk = true;
      const all = root.querySelector('[data-bulk-all]');
      const rows = Array.from(root.querySelectorAll('[data-bulk-row]'));
      const counter = bar.querySelector('[data-bulk-count]');
      const actionButtons = Array.from(bar.querySelectorAll('button[data-bulk-action]'));
      const entitySingular = bar.dataset.bulkEntity || 'item';
      const entityPlural = bar.dataset.bulkEntityPlural || (entitySingular + 's');
      const formId = bar.dataset.bulkFormId || 'bulk-form';
      const form = document.getElementById(formId);

      function update() {
        const selected = rows.filter(function (r) { return r.checked; }).length;
        bar.hidden = selected === 0;
        if (counter) {
          // Only the number turns; the words beside it stay still.
          const number = document.createElement('span');
          const before = parseInt(counter.textContent, 10) || 0;
          number.textContent = String(selected);
          counter.replaceChildren(number, ' ' + (selected === 1 ? entitySingular : entityPlural) + ' selected');
          if (selected && before) Morph.roll(number, String(before));
        }
        actionButtons.forEach(function (b) { b.disabled = selected === 0; });
        if (all) {
          all.checked = selected > 0 && selected === rows.length;
          all.indeterminate = selected > 0 && selected < rows.length;
        }
      }
      rows.forEach(function (r) { r.addEventListener('change', update); });
      // Shift-click ticks (or unticks) every row since the last one clicked.
      let last = null;
      rows.forEach(function (r, i) {
        r.addEventListener('click', function (e) {
          if (e.shiftKey && last !== null && last !== i) {
            rows.slice(Math.min(last, i), Math.max(last, i) + 1).forEach(function (x) { x.checked = r.checked; });
            update();
          }
          last = i;
        });
      });
      if (all) {
        all.addEventListener('change', function () {
          rows.forEach(function (r) { r.checked = all.checked; });
          update();
        });
      }
      // Post the ticked rows, then put the form back: a print or a file leaves
      // this page where it was, for the next button.
      function send(action, url, target) {
        const hidden = document.createElement('input');
        hidden.type = 'hidden';
        hidden.name = 'action';
        hidden.value = action;
        form.appendChild(hidden);
        const was = form.getAttribute('action');
        if (url) form.setAttribute('action', url);
        if (target) form.target = target;
        form.submit();
        hidden.remove();
        form.setAttribute('action', was);
        form.removeAttribute('target');
      }
      actionButtons.forEach(function (btn) {
        btn.addEventListener('click', function (e) {
          e.preventDefault();
          if (!form) return;
          const action = btn.dataset.bulkAction;
          const danger = btn.hasAttribute('data-bulk-danger');
          const verb = btn.textContent.trim().toLowerCase();
          const selected = rows.filter(function (r) { return r.checked; });
          // data-bulk-url: a page of its own that shows what it will do, and
          // data-bulk-now: nothing to undo (a print, a file). Neither asks first.
          if (btn.dataset.bulkUrl || btn.hasAttribute('data-bulk-now')) {
            send(action, btn.dataset.bulkUrl, btn.dataset.bulkTarget);
            return;
          }
          Morph.confirm({
            title: btn.dataset.bulkConfirmTitle || ('Apply to ' + selected.length + ' ' + (selected.length === 1 ? entitySingular : entityPlural) + '?'),
            message: btn.dataset.bulkConfirmMessage || ('You\'re about to ' + verb + ' ' + selected.length + ' ' + (selected.length === 1 ? entitySingular : entityPlural) + '.'),
            cta: btn.dataset.bulkConfirmCta || (danger ? verb : 'Apply'),
            danger: danger,
          }).then(function (ok) {
            if (ok) send(action);
          });
        });
      });
      update();
    },
  };

  // ── Dirty-form detection + sticky save/discard bar ────────────────────
  // Snapshots form state on attach; on every input/change, compares the
  // current FormData serialization to the snapshot and toggles the
  // [data-save-bar] partial included in base.html. Discard reverts via
  // form.reset() + restoring snapshot values for any inputs whose
  // defaults don't match the snapshot (e.g. selects that were edited
  // server-side after page load). beforeunload guards tab close.
  //
  // Auto-attaches to `<form data-morph-dirty>` on DOMContentLoaded;
  // explicit `Morph.dirty.attach(formEl, opts)` is also exposed.
  Morph.dirty = {
    _activeForm: null,
    _snapshot: null,
    _bar: null,
    attach: function (form, opts) {
      if (!form || form._morphDirty) return;
      form._morphDirty = true;
      opts = opts || {};
      const self = this;
      // The bar in the page now: the Back button puts back a new copy of the
      // whole page, and the one kept from before has left it.
      const bar = self._bar = (self._bar && self._bar.isConnected)
        ? self._bar : document.querySelector('[data-save-bar]');
      if (!bar) return;

      function snapshot() {
        try { return new URLSearchParams(new FormData(form)).toString(); }
        catch (_) { return ''; }
      }

      let snap = snapshot();

      function check() {
        const dirty = snapshot() !== snap;
        if (dirty) {
          self._activeForm = form;
          self._snapshot = snap;
          bar.hidden = false;
          document.body.classList.add('has-save-bar');
        } else if (self._activeForm === form) {
          bar.hidden = true;
          self._activeForm = null;
          document.body.classList.remove('has-save-bar');
        }
      }

      form.addEventListener('input', check);
      form.addEventListener('change', check);
      // After a successful submit the page reloads; the new snapshot
      // matches the server's authoritative state on the next attach.
      let before = snap;
      form.addEventListener('submit', () => { before = snap; snap = snapshot(); check(); });
      // A save that was refused saved nothing, so the edits are still unsaved:
      // the bar used to go and leaving the page lost them without a word.
      form.addEventListener('morph:save-failed', () => { snap = before; check(); });

      window.addEventListener('beforeunload', function (e) {
        if (self._activeForm !== form) return;
        // Save button clicks submit the form; the submit handler above
        // resets the snapshot so we don't trip our own warning.
        if (snapshot() === snap) return;
        e.preventDefault();
        e.returnValue = '';
      });
    },
    // Discard: revert to the snapshot the form had on attach. Calling
    // form.reset() goes back to HTML defaults, which may differ from
    // what the server rendered. Decode the snapshot string back into
    // field values so the page lands exactly where it loaded.
    discardActive: function () {
      const form = this._activeForm;
      if (!form) return;
      const params = new URLSearchParams(this._snapshot || '');
      // Clear textareas / inputs / selects that aren't named in the
      // snapshot (e.g. unchecked checkboxes — FormData omits those).
      Array.from(form.elements).forEach(function (el) {
        if (!el.name) return;
        if (el.type === 'checkbox' || el.type === 'radio') {
          el.checked = params.getAll(el.name).includes(el.value);
        } else if (el.tagName === 'SELECT' && el.multiple) {
          const wanted = params.getAll(el.name);
          Array.from(el.options).forEach(o => { o.selected = wanted.includes(o.value); });
        } else if (el.type !== 'file') {
          // Use the LAST occurrence so multi-input fields snap back to
          // the same final value the snapshot saw.
          const vals = params.getAll(el.name);
          el.value = vals.length ? vals[vals.length - 1] : '';
        }
        el.dispatchEvent(new Event('input', { bubbles: true }));
      });
      this.reset();
    },
    // Clear save-bar state without touching form values (used after a
    // successful save/leave, or when the active form is swapped away).
    reset: function () {
      if (this._bar) this._bar.hidden = true;
      this._activeForm = null;
      this._snapshot = null;
      document.body.classList.remove('has-save-bar');
    },
    saveActive: function () {
      const form = this._activeForm;
      if (!form) return;
      // requestSubmit() (not native submit()) fires the submit event, so a
      // `data-ajax` form still goes through the XHR/JSON+toast path instead
      // of doing a full native POST. Fall back to clicking the submit button.
      if (typeof form.requestSubmit === 'function') {
        form.requestSubmit();
      } else {
        const btn = form.querySelector('[type=submit]')
          || document.querySelector('[type=submit][form="' + form.id + '"]');
        if (btn) btn.click(); else form.submit();
      }
    },
  };

  function attachSaveBarHandlers() {
    const bar = document.querySelector('[data-save-bar]');
    // A property, so the copy the Back button puts back is bound again.
    if (!bar || bar._morphSaveBar) return;
    bar._morphSaveBar = true;
    bar.querySelector('[data-save-bar-discard]').addEventListener('click', function () {
      Morph.confirm({
        title: 'Discard changes?',
        message: 'You\'ll lose any edits you made on this page.',
        cta: 'Discard',
        danger: true,
      }).then(function (ok) {
        if (ok) Morph.dirty.discardActive();
      });
    });
    bar.querySelector('[data-save-bar-save]').addEventListener('click', function () {
      Morph.dirty.saveActive();
    });
  }

  // ── Toasts ────────────────────────────────────────────────────────────
  const CHECK = '<svg class="morph-check" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor"'
    + ' stroke-width="3" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 12.5l5 5L20 6.5"/></svg>';
  Morph._toastQueue = Morph._toastQueue || [];
  Morph.toast = function (message, level) {
    const entry = { message: String(message || ''), level: level || 'info' };
    const container = document.getElementById('morph-toast-container');
    if (!container) {
      // Container not in DOM yet — buffer until `_renderQueued` drains.
      Morph._toastQueue.push(entry);
      return;
    }
    const el = document.createElement('div');
    el.className = 'morph-toast morph-toast-' + entry.level;
    const text = document.createElement('div');
    text.style.flex = '1';
    text.textContent = entry.message;
    const close = document.createElement('button');
    close.type = 'button';
    close.className = 'morph-toast-close';
    close.setAttribute('aria-label', 'Dismiss');
    close.innerHTML = '&times;';
    if (entry.level === 'success') el.insertAdjacentHTML('beforeend', CHECK);
    el.appendChild(text);
    el.appendChild(close);
    container.appendChild(el);
    // Force reflow so the transition fires.
    void el.offsetWidth;
    el.classList.add('is-shown');
    function dismiss() {
      el.style.marginBottom = -(el.offsetHeight + (parseFloat(getComputedStyle(container).rowGap) || 0)) + 'px';
      el.classList.remove('is-shown');
      setTimeout(function () { el.remove(); }, 220);
    }
    close.addEventListener('click', dismiss);
    // An error stays long enough to read; pointing at a toast keeps it.
    const wait = entry.level === 'error' ? 10000 : 4200;
    let timer = setTimeout(dismiss, wait);
    el.addEventListener('mouseenter', function () { clearTimeout(timer); });
    el.addEventListener('mouseleave', function () { timer = setTimeout(dismiss, 1500); });
  };

  // Drain any messages buffered before the renderer was ready.
  function drainToasts() {
    if (!document.getElementById('morph-toast-container')) return;
    const buffered = Morph._toastQueue.splice(0);
    buffered.forEach(function (m) { Morph.toast(m.message, m.level); });
  }

  // ── Cmd+K command palette ─────────────────────────────────────────────
  Morph.palette = {
    open: function () {
      const root = document.getElementById('morph-palette');
      if (!root) return;
      root.hidden = false;
      document.body.style.overflow = 'hidden';
      const input = root.querySelector('#mp-input');
      input.value = '';
      this._render([]);
      this._fetch('');
      input.focus();
    },
    close: function () {
      const root = document.getElementById('morph-palette');
      if (!root) return;
      root.hidden = true;
      document.body.style.overflow = '';
    },
    toggle: function () {
      const root = document.getElementById('morph-palette');
      if (!root) return;
      if (root.hidden) this.open(); else this.close();
    },
    _activeIdx: 0,
    _hits: [],
    _debounce: null,
    _asked: 0,
    // `section` asks for everything in one section ("More in Orders").
    _fetch: function (q, section) {
      clearTimeout(this._debounce);
      const self = this;
      const asked = ++this._asked;  // a slow answer to an earlier word is dropped
      this._debounce = setTimeout(function () {
        fetch('/dashboard/palette/search/?q=' + encodeURIComponent(q) + (section ? '&section=' + encodeURIComponent(section) : ''), {
          credentials: 'same-origin',
          headers: { 'X-Requested-With': 'XMLHttpRequest' },
        })
          .then(function (r) { return r.json(); })
          .then(function (data) { if (asked === self._asked) self._render(data.hits || []); })
          .catch(function () { if (asked === self._asked) self._render([]); });
      }, section ? 0 : 120);
    },
    _render: function (hits) {
      const root = document.getElementById('morph-palette');
      if (!root) return;
      this._hits = hits;
      this._activeIdx = 0;
      const out = root.querySelector('#mp-results');
      if (hits.length === 0) {
        out.innerHTML = '<div class="mp-empty">No matches.</div>';
        return;
      }
      // Group by the backend-supplied `section` label, preserving the order
      // sections first appear in the response. The backend owns grouping +
      // order, so new result kinds render with no JS change.
      const order = [];
      const groups = {};
      hits.forEach(function (h) {
        const s = h.section || h.kind || 'Results';
        if (!groups[s]) { groups[s] = []; order.push(s); }
        groups[s].push(h);
      });
      let html = '';
      let flatIdx = 0;
      order.forEach(function (k) {
        if (!groups[k]) return;
        html += '<div class="mp-section-title">' + escapeHtml(k) + '</div>';
        groups[k].forEach(function (h) {
          html += (
            '<div class="mp-row" data-kind="' + escapeHtml(h.kind || '') + '" data-idx="' + flatIdx + '" data-url="' + escapeHtml(h.url) + '">'
            + '<span class="mp-icon-wrap"><i data-lucide="' + escapeHtml(h.icon || 'circle') + '" class="h-3.5 w-3.5"></i></span>'
            + '<div style="flex:1; min-width:0;">'
            + '<div class="mp-label">' + escapeHtml(h.label) + '</div>'
            + (h.hint ? '<div class="mp-hint">' + escapeHtml(h.hint) + '</div>' : '')
            + '</div></div>'
          );
          flatIdx++;
        });
      });
      out.innerHTML = html;
      if (window.lucide && window.lucide.createIcons) window.lucide.createIcons();
      this._highlight(0);
      const self = this;
      out.querySelectorAll('.mp-row').forEach(function (row) {
        row.addEventListener('mouseenter', function () { self._highlight(parseInt(row.dataset.idx)); });
        row.addEventListener('click', function () { self._go(row); });
      });
    },
    _highlight: function (idx) {
      const root = document.getElementById('morph-palette');
      if (!root) return;
      this._activeIdx = idx;
      const rows = root.querySelectorAll('.mp-row');
      rows.forEach(function (r, i) { r.classList.toggle('is-active', i === idx); });
      const active = rows[idx];
      if (active) active.scrollIntoView({ block: 'nearest' });
    },
    _step: function (delta) {
      if (!this._hits.length) return;
      let next = this._activeIdx + delta;
      if (next < 0) next = this._hits.length - 1;
      if (next >= this._hits.length) next = 0;
      this._highlight(next);
    },
    _activate: function () {
      const root = document.getElementById('morph-palette');
      if (!root) return;
      const rows = root.querySelectorAll('.mp-row');
      const active = rows[this._activeIdx];
      if (active) this._go(active);
    },
    _go: function (row) {
      const hit = this._hits[parseInt(row.dataset.idx)];
      if (hit && hit.kind === 'more') {
        const input = document.querySelector('#mp-input');
        input.focus();
        this._fetch(input.value, hit.section);
        return;
      }
      window.location.href = row.dataset.url;
    },
  };

  function escapeHtml(s) {
    return String(s).replace(/[<>&"]/g, function (c) {
      return { '<': '&lt;', '>': '&gt;', '&': '&amp;', '"': '&quot;' }[c];
    });
  }

  function attachPalette() {
    const root = document.getElementById('morph-palette');
    if (!root) return;
    const input = root.querySelector('#mp-input');
    input.addEventListener('input', function () {
      Morph.palette._fetch(input.value);
    });
    input.addEventListener('keydown', function (e) {
      if (e.key === 'ArrowDown') { e.preventDefault(); Morph.palette._step(1); }
      else if (e.key === 'ArrowUp') { e.preventDefault(); Morph.palette._step(-1); }
      else if (e.key === 'Enter') { e.preventDefault(); Morph.palette._activate(); }
      else if (e.key === 'Escape') { e.preventDefault(); Morph.palette.close(); }
    });
    root.querySelector('[data-mp-backdrop]').addEventListener('click', function () {
      Morph.palette.close();
    });
    document.addEventListener('keydown', function (e) {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        if (Morph.modal && Morph.modal.isOpen()) return;  // it would open out of reach
        Morph.palette.toggle();
      }
    });
    const opener = document.getElementById('palette-open');
    if (opener) opener.addEventListener('click', function () { Morph.palette.open(); });
  }

  // ── Menus ─────────────────────────────────────────────────────────────
  // Every dropdown in the dashboard is a `[data-dropdown]` holding a
  // `[data-dropdown-toggle]` button and a `.dropdown-menu` panel, and this is
  // the one piece of code that opens them (docs/plans/dashboard-menus-2026-12.md).
  // The panel becomes a browser popover: one is open at a time, an outside click
  // or Escape closes it, and it is drawn above everything (a table card's
  // overflow clipped the row menus, and Linda's button covered the rest). Five
  // menus had four handlers before, none closing the others, so they stacked.
  Morph.menus = (function () {
    var EDGE = 8;   // px kept free at the window's edges
    var GAP = 6;    // px between the button and its menu
    var supported = typeof HTMLElement !== 'undefined' &&
      Object.prototype.hasOwnProperty.call(HTMLElement.prototype, 'popover');

    function isOpen(menu) {
      if (!supported) return !menu.hidden;
      try { return menu.matches(':popover-open'); } catch (_) { return false; }
    }

    function openMenus() {
      return Array.prototype.filter.call(document.querySelectorAll('.dropdown-menu'), isOpen);
    }

    function close(menu) {
      if (!menu || !isOpen(menu)) return;
      if (supported) { try { menu.hidePopover(); } catch (_) { /* already closed */ } return; }
      menu.hidden = true;
      if (menu._morphToggle) menu._morphToggle.setAttribute('aria-expanded', 'false');
    }

    function closeAll() { openMenus().forEach(close); }

    // Below the button and right-aligned with it, as every menu was drawn
    // before; above it when there is more room there, shifted in from an edge
    // it would cross, and scrolling when it is taller than the room it has.
    function place(menu) {
      var toggle = menu._morphToggle;
      if (!toggle || !supported) return;
      var r = toggle.getBoundingClientRect();
      var vw = document.documentElement.clientWidth;
      var vh = window.innerHeight;
      menu.style.maxHeight = '';
      // A menu's own inline right/top (the bell's) would stretch it.
      menu.style.right = 'auto';
      menu.style.bottom = 'auto';
      var w = menu.offsetWidth;
      var h = menu.offsetHeight;
      var below = vh - r.bottom - GAP - EDGE;
      var above = r.top - GAP - EDGE;
      var top;
      if (h <= below || below >= above) {
        top = r.bottom + GAP;
        if (h > below) menu.style.maxHeight = Math.max(below, 120) + 'px';
      } else {
        if (h > above) { menu.style.maxHeight = above + 'px'; h = above; }
        top = r.top - GAP - h;
      }
      var left = menu.dataset.menuAlign === 'start' ? r.left : r.right - w;
      left = Math.min(Math.max(left, EDGE), vw - w - EDGE);
      menu.style.top = Math.round(Math.max(top, EDGE)) + 'px';
      menu.style.left = Math.round(Math.max(left, EDGE)) + 'px';
      menu.setAttribute('data-placed', '');
    }

    function bind(box) {
      // The bound mark is a property, never an attribute: htmx keeps the page's
      // markup for the Back button, and a restored menu carries no listeners.
      if (box._morphMenu) return;
      var toggle = box.querySelector('[data-dropdown-toggle]');
      var menu = box.querySelector('.dropdown-menu');
      if (!toggle || !menu) return;
      box._morphMenu = true;
      menu._morphToggle = toggle;
      if (supported) {
        menu.setAttribute('popover', 'auto');
        menu.hidden = false;
        // The button is the menu's invoker, so clicking it again closes the
        // menu instead of the outside-click closing and the click reopening it.
        toggle.popoverTargetElement = menu;
        menu.addEventListener('beforetoggle', function (e) {
          if (e.newState === 'closed') menu.removeAttribute('data-placed');
        });
        menu.addEventListener('toggle', function (e) {
          var open = e.newState === 'open';
          toggle.setAttribute('aria-expanded', String(open));
          if (open) place(menu);
        });
        return;
      }
      toggle.addEventListener('click', function (e) {
        e.stopPropagation();
        var wasOpen = isOpen(menu);
        closeAll();
        menu.hidden = wasOpen;
        toggle.setAttribute('aria-expanded', String(!wasOpen));
      });
    }

    function upgrade(root) {
      (root || document).querySelectorAll('[data-dropdown]').forEach(bind);
    }

    // Wired once for the page's life; the menus come and go with htmx swaps.
    function wire() {
      // Choosing something in a menu closes it: a link, a submit button or a
      // menu item. A control that only changes the menu (a checkbox, the theme
      // buttons) leaves it open.
      document.addEventListener('click', function (e) {
        var item = e.target.closest && e.target.closest(
          '.dropdown-menu a[href], .dropdown-menu button:not([type=button]), .dropdown-menu .dropdown-item');
        if (item) close(item.closest('.dropdown-menu'));
      });
      if (!supported) {
        document.addEventListener('click', function (e) {
          openMenus().forEach(function (menu) {
            var box = menu.closest('[data-dropdown]');
            if (!box || !box.contains(e.target)) close(menu);
          });
        });
        document.addEventListener('keydown', function (e) {
          if (e.key !== 'Escape') return;
          openMenus().forEach(function (menu) {
            close(menu);
            if (menu._morphToggle) menu._morphToggle.focus();
          });
        });
      }
      var replace = function () { openMenus().forEach(place); };
      window.addEventListener('resize', replace);
      window.addEventListener('scroll', replace, { capture: true, passive: true });
      // A page change takes the open menu with it, the topbar's too; a poll
      // in the page (data-poll-when-visible) leaves it alone.
      document.body.addEventListener('htmx:beforeRequest', function (e) {
        if (e.detail && e.detail.boosted) closeAll();
      });
    }

    return { upgrade: upgrade, close: close, closeAll: closeAll, isOpen: isOpen, wire: wire, supported: supported };
  })();

  // ── Section tabs that do not fit ──────────────────────────────────────
  // A section's tabs are one row (_section_tabs.html). The ones a window has no
  // room for move into the row's More menu, the page you are on never; before,
  // they were scrolled out of sight with nothing to say so.
  Morph.tabs = (function () {
    function fit(row) {
      var more = row.querySelector('.hub-tabs__more');
      var menu = more && more.querySelector('.dropdown-menu');
      if (!menu) return;
      var fits = function () { return row.scrollWidth <= row.clientWidth + 1; };
      // Nothing was moved and nothing needs to be: leave the row alone, so a
      // tab that holds the keyboard's focus keeps it.
      if (more.hidden && !menu.children.length && row.classList.contains('is-fitted') && fits()) return;
      var focused = row.contains(document.activeElement) ? document.activeElement : null;
      // Every tab in the order the server wrote it, wherever an earlier fit left
      // it (htmx keeps a fitted page's markup for the Back button).
      var tabs = Array.prototype.slice.call(row.querySelectorAll('a.hub-tab[data-i]'));
      tabs.sort(function (a, b) { return a.dataset.i - b.dataset.i; });
      Morph.menus.close(menu);
      tabs.forEach(function (tab) { row.insertBefore(tab, more); });
      more.hidden = true;
      row.classList.add('is-fitted');
      if (!fits()) {
        more.hidden = false;
        for (var i = tabs.length - 1; i >= 0 && !fits(); i--) {
          if (!tabs[i].classList.contains('is-active')) menu.insertBefore(tabs[i], menu.firstChild);
        }
      }
      // Moving an element drops its focus; hand it back where the tab stayed in the row.
      if (focused && focused.parentElement === row && document.activeElement !== focused) {
        focused.focus({ preventScroll: true });
      }
    }

    function init() {
      // Without popovers the menu has nowhere to open (an old Safari): the row
      // scrolls sideways, as it does without scripts.
      if (!Morph.menus.supported) return;
      document.querySelectorAll('.hub-tabs__row').forEach(function (row) {
        // A property, not an attribute: a restored page's rows are new elements.
        if (row._morphTabs) return;
        row._morphTabs = true;
        if (typeof ResizeObserver === 'undefined') { fit(row); return; }
        // Fires once when it starts watching, then whenever the row's width changes.
        new ResizeObserver(function () { fit(row); }).observe(row);
      });
    }

    // The tabs are measured in the dashboard's own font, which may arrive late.
    if (Morph.menus.supported && document.fonts && document.fonts.ready) {
      document.fonts.ready.then(function () {
        document.querySelectorAll('.hub-tabs__row').forEach(fit);
      });
    }

    return { init: init };
  })();

  // ── Figures that roll ─────────────────────────────────────────────────
  // A number that changed turns like an odometer, each digit from the one it was
  // (`from`, the text before; nothing means from 0). Afterwards the element holds
  // plain text again, so nothing that reads it, htmx's Back copy included, ever
  // finds the pieces.
  Morph.roll = function (el, from) {
    const text = (el.textContent || '').trim();
    if (el._morphRoll) el._morphRoll();
    if (!/\d/.test(text) || text.length > 24 || text === (from || '').trim()) return;
    if (window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;
    const before = String(from || '').replace(/\D/g, '');
    const count = text.replace(/\D/g, '').length;
    const drawn = document.createElement('span');
    drawn.setAttribute('aria-hidden', 'true');
    let nth = 0;
    Array.prototype.forEach.call(text, function (ch) {
      if (!/\d/.test(ch)) { drawn.appendChild(document.createTextNode(ch)); return; }
      // Digits line up from the right: 95 to 105 turns the 5, not the 1.
      const old = Number(before[before.length - (count - nth)] || 0);
      const now = Number(ch);
      const slot = document.createElement('span');
      const col = document.createElement('span');
      slot.className = 'roll';
      col.className = 'roll__col';
      for (let d = old; ; d += old < now ? 1 : -1) {
        const row = document.createElement('span');
        row.textContent = String(d);
        col.appendChild(row);
        if (d === now) break;
      }
      col.style.setProperty('--n', String(col.children.length - 1));
      col.style.setProperty('--i', String(nth));
      slot.appendChild(col);
      drawn.appendChild(slot);
      nth += 1;
    });
    const read = document.createElement('span');
    read.className = 'sr-only';
    read.textContent = text;
    el.textContent = '';
    el.appendChild(read);
    el.appendChild(drawn);
    const done = function () {
      clearTimeout(timer);
      el._morphRoll = null;
      el.textContent = text;
    };
    const timer = setTimeout(done, 620 + 25 * count);
    el._morphRoll = done;
  };

  // A page's own figures ([data-roll="<name>"]) turn when they differ from what this
  // visit saw last, so coming back to an unchanged page moves nothing.
  const seenFigures = {};
  function rollFigures() {
    document.querySelectorAll('[data-roll]').forEach(function (el) {
      if (el._morphRoll) return;
      const text = el.textContent.trim();
      const last = seenFigures[el.dataset.roll];
      seenFigures[el.dataset.roll] = text;
      if (last !== text) Morph.roll(el, last || '');
    });
  }
  document.addEventListener('htmx:beforeHistorySave', function () {
    document.querySelectorAll('[data-roll], [data-quick]').forEach(function (el) {
      if (el._morphRoll) el._morphRoll();
    });
    document.querySelectorAll('tr.is-saved').forEach(function (row) { row.classList.remove('is-saved'); });
  });

  // ── Bootstrap on DOMContentLoaded ─────────────────────────────────────
  function boot() {
    Morph.menus.wire();
    Morph.menus.upgrade(document);
    Morph.tabs.init();
    rollFigures();
    attachConfirmDelegation();
    Morph.bulk.init();
    drainToasts();
    attachPalette();
    attachSaveBarHandlers();
    document.querySelectorAll('form[data-morph-dirty]').forEach(function (f) {
      Morph.dirty.attach(f);
    });

    // Cmd/Ctrl+S saves the active dirty form (== the save bar's Save button).
    // Only intercepted when something is actually dirty, so the browser's
    // Save-page shortcut is left alone on non-form pages.
    document.addEventListener('keydown', function (e) {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 's'
          && Morph.dirty && Morph.dirty._activeForm) {
        e.preventDefault();
        Morph.dirty.saveActive();
      }
    });

    // Guard boosted (in-app) navigation while a form is dirty. hx-boost swaps
    // #main-content via XHR, so `beforeunload` never fires — a sidebar/link
    // click would silently discard edits. htmx:confirm fires before every
    // request; we intercept link navigations only (not the dirty form's own
    // submit, nor htmx widgets) and ask before leaving.
    document.body.addEventListener('htmx:confirm', function (e) {
      var form = Morph.dirty && Morph.dirty._activeForm;
      if (!form && !(Morph.quick && Morph.quick.unsaved())) return;
      var elt = e.detail.elt;
      if (!elt || elt.tagName !== 'A') return;  // only guard link navigations
      e.preventDefault();
      Morph.confirm({
        title: 'Leave with unsaved changes?',
        message: 'Your edits on this page will be lost.',
        cta: 'Leave',
        danger: true,
      }).then(function (ok) {
        if (ok) {
          if (form) Morph.dirty.reset();
          e.detail.issueRequest(true);  // skip re-confirmation, proceed
        }
      });
    });

    // Show which link or button is at work until its request ends.
    document.body.addEventListener('htmx:beforeSend', function (e) {
      const elt = e.detail && e.detail.elt;
      if (!elt) return;
      let mark = null;
      if (elt.tagName === 'FORM') {
        const cfg = e.detail.requestConfig;
        mark = cfg && cfg.triggeringEvent && cfg.triggeringEvent.submitter;
      } else if (elt.matches('.nav-link, .nav-sublink, button')) {
        mark = elt;
      }
      if (!mark) return;
      mark.classList.add('is-working');
      e.detail.xhr.addEventListener('loadend', function () { mark.classList.remove('is-working'); });
    });

    // htmx keeps the page's markup for the Back button; a mark kept with it would
    // leave that button dead when the page comes back.
    document.body.addEventListener('htmx:beforeHistorySave', function () {
      document.querySelectorAll('.is-working').forEach(function (el) { el.classList.remove('is-working'); });
    });

    // A poll that runs only while the tab is visible. htmx's own
    // `every 30s [condition]` filter evaluates a string, which the dashboard's
    // CSP refuses (no 'unsafe-eval'), so mark the poller instead.
    document.body.addEventListener('htmx:beforeRequest', function (e) {
      var elt = e.detail && e.detail.elt;
      if (elt && elt.hasAttribute('data-poll-when-visible') && document.visibilityState !== 'visible') {
        e.preventDefault();
      }
    });
  }
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', boot);
  } else {
    boot();
  }

  // Re-bind handlers on any DOM that was swapped in after the initial
  // boot (e.g. an htmx partial-reload of #main-content). Idempotent:
  // safe to call multiple times because each init scopes itself to a
  // root element and uses element-bound listeners.
  // The content a swap brought in, as it is in the page now. A boosted click
  // swaps #main-content outerHTML, and htmx hands its events the old element,
  // which is no longer in the page: every initialiser that searched it found
  // nothing, so a page opened from the menu had no rich text editor, bulk
  // bar, unsaved-changes bar or AJAX save until it was reloaded.
  Morph.liveRoot = function (root) {
    if (!root || root === document) return document;
    if (root.isConnected) return root;
    return (root.id && document.getElementById(root.id)) || document;
  };

  Morph.reinit = function (root) {
    var scope = Morph.liveRoot(root);
    // Drain any toasts buffered by the just-swapped fragment. Django's
    // messages framework pushes onto Morph._toastQueue from a server-rendered
    // inline <script>; htmx executes that script during swap so the queue
    // grows, but without this drain the toasts never reach the screen and
    // every form action looks like a silent no-op to the merchant.
    drainToasts();
    try { Morph.bulk.init(scope); } catch (_) { /* swallow */ }
    // Menus in the freshly-swapped content (Morph.menus). The whole document,
    // not `scope`: a boosted click swaps #main-content outerHTML, and htmx then
    // hands over the old, detached element. A bound menu is skipped.
    Morph.menus.upgrade(document);
    Morph.tabs.init();
    rollFigures();
    // A boosted navigation swaps #main-content, so any form that was dirty is
    // now gone — clear stale save-bar state, then wire the save bar to any
    // dirty-tracked form in the freshly-swapped content (otherwise the save
    // bar only ever worked on a full page load, not after in-app nav).
    if (Morph.dirty && Morph.dirty._activeForm && !document.contains(Morph.dirty._activeForm)) {
      Morph.dirty.reset();
    }
    scope.querySelectorAll('form[data-morph-dirty]').forEach(function (f) {
      try { Morph.dirty.attach(f); } catch (_) { /* swallow */ }
    });
    attachSaveBarHandlers();
    // Bind data-ajax forms in the freshly-swapped content too — otherwise an
    // AJAX save form (e.g. a settings panel) only worked on a full page load,
    // not after boosted in-app navigation. init() is idempotent (the
    // _morphAjaxBound guard), so re-running it over the whole scope is safe.
    if (Morph.ajaxForm && typeof Morph.ajaxForm.init === 'function') {
      try { Morph.ajaxForm.init(scope); } catch (_) { /* swallow */ }
    }
  };

  // ── AJAX form submission (no full-page reloads) ───────────────────────
  //
  // Opt-in via `<form data-ajax>`. The form's submit button shows a
  // spinner while the request is in flight and a brief ✓ / ✗ icon when
  // it returns. The server is expected to recognise the
  // `X-Requested-With: XMLHttpRequest` header and respond with JSON
  // instead of a 302 redirect (see plugins/installed/admin_dashboard/
  // urls.py:plugin_settings_view for the canonical pattern).
  //
  // Auto-save: any element with `[data-autosave]` inside a `[data-ajax]`
  // form triggers submission on `change`. The submit button can also be
  // hidden via `data-autosave-hide-submit` on the form.
  Morph.ajaxForm = {};

  function _csrf() {
    return document.querySelector('[name=csrfmiddlewaretoken]')?.value
        || document.cookie.match(/csrftoken=([^;]+)/)?.[1]
        || '';
  }
  // Public: the one CSRF-token accessor for dashboard JS. Plugin scripts
  // (feedback.js) call this instead of growing their own cookie parsers —
  // this copy also carries the hidden-input fallback the parsers lacked.
  Morph.csrf = _csrf;

  function _setBtnState(btn, state) {
    if (!btn) return;
    // Cache the original markup once so we can restore it.
    if (!btn.dataset._origHtml) btn.dataset._origHtml = btn.innerHTML;
    const orig = btn.dataset._origHtml;
    if (state === 'loading') {
      btn.style.minWidth = btn.offsetWidth + 'px';  // the label changes, the width does not
      btn.disabled = true;
      btn.innerHTML =
        '<svg class="morph-spin" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="9" stroke-opacity=".25"/><path d="M21 12a9 9 0 0 0-9-9"/></svg>'
        + '<span class="ml-1">Saving</span>';
    } else if (state === 'ok') {
      btn.disabled = false;
      btn.innerHTML = '<svg class="morph-check" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"><path d="m5 12 5 5L20 7"/></svg><span class="ml-1">Saved</span>';
      setTimeout(function () { btn.innerHTML = orig; }, 1500);
    } else if (state === 'fail') {
      btn.disabled = false;
      btn.innerHTML = '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"><path d="M18 6 6 18M6 6l12 12"/></svg><span class="ml-1">Failed</span>';
      setTimeout(function () { btn.innerHTML = orig; }, 2500);
    } else {
      btn.disabled = false;
      btn.innerHTML = orig;
    }
  }

  // ── A refused save: show each field it was refused for ────────────────
  function _clearRefusals(form) {
    document.querySelectorAll('.morph-toast-error').forEach(function (t) { t.remove(); });
    form.querySelectorAll('.field-refusal').forEach(function (n) { n.remove(); });
    form.querySelectorAll('.is-refused').forEach(function (el) {
      el.classList.remove('is-refused');
      el.removeAttribute('aria-invalid');
      el.removeAttribute('aria-errormessage');
    });
  }

  function _showRefusals(form, errors) {
    let first = null;
    Object.entries(errors || {}).forEach(function (pair) {
      let el = form.elements.namedItem(pair[0]);
      if (el && !el.tagName) el = el[0];  // several controls of one name
      if (!el || el.type === 'hidden' || el.closest('dialog:not([open])')) return;
      const v = Array.isArray(pair[1]) ? pair[1][0] : pair[1];
      const note = document.createElement('p');
      note.className = 'field-refusal';
      note.id = 'refused-' + pair[0];
      note.textContent = (v && v.message) || String(v || '');
      el.classList.add('is-refused');
      el.setAttribute('aria-invalid', 'true');
      el.setAttribute('aria-errormessage', note.id);
      (el.closest('label') || el).insertAdjacentElement('afterend', note);
      for (let d = el.closest('details'); d; d = d.parentElement.closest('details')) d.open = true;
      if (!first || (el.compareDocumentPosition(first) & Node.DOCUMENT_POSITION_FOLLOWING)) first = el;
    });
    if (!first) return false;
    first.scrollIntoView({ block: 'center' });
    first.focus({ preventScroll: true });
    return true;
  }

  function _onScreen(el) {
    if (!el) return false;
    const r = el.getBoundingClientRect();
    return r.width > 0 && r.top >= 0 && r.bottom <= window.innerHeight;
  }

  async function _submit(form, srcBtn) {
    const action = form.getAttribute('action') || window.location.href;
    const method = (form.getAttribute('method') || 'POST').toUpperCase();
    const fd = new FormData(form);
    // FormData omits unchecked checkboxes by default. The server side
    // (plugin_settings_view) re-coerces booleans intentionally for AJAX
    // posts; nothing else to do here.
    const btn = srcBtn || form.querySelector('button[type="submit"], button:not([type])');
    _setBtnState(btn, 'loading');
    _clearRefusals(form);
    try {
      const res = await fetch(action, {
        method,
        headers: {
          'X-Requested-With': 'XMLHttpRequest',
          'X-CSRFToken': _csrf(),
          'Accept': 'application/json',
        },
        body: fd,
        credentials: 'same-origin',
      });
      let data = null;
      try { data = await res.json(); } catch { /* non-JSON */ }
      if (res.ok && (!data || data.ok !== false)) {
        _setBtnState(btn, 'ok');
        // Saved from the bar or with Cmd+S, the button that says so is off screen.
        const said = (data && data.messages) || [];
        said.forEach(function (m) { Morph.toast(m.text, m.level); });
        if (!said.length && !_onScreen(btn) && !(data && data.redirect)) Morph.toast('Saved', 'success');
        form.dispatchEvent(new CustomEvent('morph:saved', { detail: data, bubbles: true }));
        // Create-style saves send back the record's canonical URL — follow
        // it so the merchant lands on the edit page instead of staying on
        // the still-filled New form (where a second submit would duplicate).
        if (data && data.redirect) { window.location.assign(data.redirect); }
      } else {
        _setBtnState(btn, 'fail');
        // Surface the server's validation errors so the merchant sees WHY it
        // failed (the view returns {ok:false, errors:{field:[{message}]}}).
        let msg = (data && data.error) ? String(data.error) : 'Not saved. Please try again.';
        if (data && data.errors) {
          const first = Object.entries(data.errors)[0];
          if (first) {
            const v = first[1];
            const detail = Array.isArray(v) ? (v[0] && (v[0].message || v[0])) : v;
            msg = first[0] === '__all__' ? String(detail) : `${first[0]}: ${detail}`;
          }
        }
        // Each refusal sits under its field; the toast speaks for the rest.
        if (_showRefusals(form, data && data.errors)) msg = 'Not saved. Check the fields marked in red.';
        if (window.Morph && Morph.toast) { Morph.toast(msg, 'error'); }
        form.dispatchEvent(new CustomEvent('morph:save-failed', {
          detail: { status: res.status, data }, bubbles: true,
        }));
      }
    } catch (e) {
      _setBtnState(btn, 'fail');
      Morph.toast('Not saved: the store could not be reached.', 'error');
      form.dispatchEvent(new CustomEvent('morph:save-failed', {
        detail: { error: String(e) }, bubbles: true,
      }));
    }
  }

  Morph.ajaxForm.submit = _submit;

  Morph.ajaxForm.init = function (root) {
    root = root || document;
    root.querySelectorAll('form[data-ajax]').forEach(function (form) {
      if (form._morphAjaxBound) return;
      form._morphAjaxBound = true;
      form.addEventListener('submit', function (ev) {
        ev.preventDefault();
        // The button that submitted, as the browser reports it. Focus is not a
        // stand-in: Safari never focuses a clicked button, so the focused
        // element could be any type="button" control (the category picker),
        // which then showed "Saving" and was disabled in place of Save.
        const focused = document.activeElement?.closest('button');
        const isSubmit = focused && (focused.type === 'submit') && focused.form === form;
        _submit(form, ev.submitter || (isSubmit ? focused : null));
      });
      // Auto-save on change for marked inputs (selects, checkboxes,
      // etc.). Skips native submit-button clicks; those already trigger
      // the form's submit listener.
      form.querySelectorAll('[data-autosave]').forEach(function (el) {
        el.addEventListener('change', function () { _submit(form); });
      });
      if (form.hasAttribute('data-autosave-hide-submit')) {
        form.querySelectorAll('[type="submit"]').forEach(function (b) {
          b.style.display = 'none';
        });
      }
    });
  };

  // Minimal spinner keyframes — injected once, shared by every spinner.
  (function injectSpinnerCss() {
    if (document.getElementById('morph-ajax-css')) return;
    const s = document.createElement('style');
    s.id = 'morph-ajax-css';
    s.textContent =
      '@keyframes morph-spin{to{transform:rotate(360deg)}}'
      + '.morph-spin{animation:morph-spin .8s linear infinite;display:inline-block;vertical-align:-2px}';
    document.head.appendChild(s);
  })();

  if (document.readyState !== 'loading') {
    Morph.ajaxForm.init();
  } else {
    document.addEventListener('DOMContentLoaded', function () { Morph.ajaxForm.init(); });
  }
})();
