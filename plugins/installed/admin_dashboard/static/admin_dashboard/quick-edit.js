/*
 * A number changed where it is read (v0.250.0): a price or the units on hand on a row of
 * the Products list, without opening the product.
 *
 *   <button type="button" class="quick" data-quick="/…/price/" data-quick-value="12.00"
 *           data-quick-column="price" data-quick-name="Price of Mug">€12.00</button>
 *
 * A click turns the number into a box with it selected. Enter or the tick saves, Escape
 * puts it back, and the down and up arrows save and go on to the same column of the next
 * or the previous row. Leaving the box unchanged closes it; a changed one stays open, so a
 * price is never saved by a stray click. A saved number offers Undo for a few seconds.
 *
 * The view answers {ok, value, text, said} or {ok: false, error, value?, text?}: it was
 * sent `was`, and with 409 says the number moved meanwhile and what it is now.
 * Bound once on the document, so rows that arrive by htmx need nothing.
 */
(function () {
  'use strict';
  const Morph = window.Morph || (window.Morph = {});
  if (Morph.quick) return;

  const CHECK = '<svg class="morph-check" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m5 12 5 5L20 7"/></svg>';
  const UNDO_MS = 8000;
  let undo = null;

  // In the page before it has anything to say: a screen reader misses the first words of
  // a region that arrives with them.
  const live = document.createElement('div');
  live.className = 'sr-only';
  live.setAttribute('role', 'status');
  if (document.body) document.body.appendChild(live);
  else document.addEventListener('DOMContentLoaded', function () { document.body.appendChild(live); });

  function say(text) { live.textContent = text; }

  function dropUndo() {
    if (!undo) return;
    clearTimeout(undo.timer);
    undo.node.remove();
    undo = null;
  }

  function send(btn, value, was) {
    return fetch(btn.dataset.quick, {
      method: 'POST',
      credentials: 'same-origin',
      headers: {
        'X-CSRFToken': Morph.csrf ? Morph.csrf() : '',
        'X-Requested-With': 'XMLHttpRequest',
        Accept: 'application/json',
      },
      body: new URLSearchParams({ value: value, was: was }),
    }).then(function (r) {
      const json = (r.headers.get('content-type') || '').indexOf('application/json') !== -1;
      if (!json) throw new Error(r.status === 403 ? 'Your role does not change this.' : 'That did not save. Reload the page and try again.');
      return r.json();
    }, function () {
      throw new Error('No connection. Your number is still here; try again.');
    });
  }

  // The number the row shows from now on, rolled from the one before.
  function show(btn, answer) {
    if (btn._morphRoll) btn._morphRoll();
    const before = btn.textContent;
    btn.dataset.quickValue = answer.value;
    btn.textContent = answer.text;
    delete btn.dataset.tone;
    if (Morph.roll) Morph.roll(btn, before);
    const row = btn.closest('tr');
    if (!row) return;
    row.classList.remove('is-saved');
    void row.offsetWidth;  // saved twice in a row: show it twice
    row.classList.add('is-saved');
  }

  function offerUndo(btn, was) {
    dropUndo();
    const node = document.createElement('span');
    node.className = 'quick-saved';
    node.innerHTML = CHECK;
    const back = document.createElement('button');
    back.type = 'button';
    back.textContent = 'Undo';
    node.appendChild(back);
    // "Add" before a first count: there is no number to go back to.
    if (was === '') back.remove();
    btn.insertAdjacentElement('beforebegin', node);
    undo = { node: node, timer: setTimeout(dropUndo, UNDO_MS) };
    back.addEventListener('click', function () {
      back.disabled = true;
      send(btn, was, btn.dataset.quickValue).then(function (answer) {
        dropUndo();
        if (!answer.ok) return Morph.toast(answer.error, 'error');
        show(btn, answer);
        say(answer.said);
        btn.focus();
      }, function (e) { back.disabled = false; Morph.toast(e.message, 'error'); });
    });
  }

  function neighbour(btn, step) {
    const all = Array.prototype.slice.call(
      (btn.closest('table') || document).querySelectorAll('[data-quick-column="' + btn.dataset.quickColumn + '"]'));
    return all[all.indexOf(btn) + step];
  }

  function open(btn) {
    if (btn._morphQuick) {
      btn._morphQuick.input.focus();
      btn._morphQuick.input.select();
      return;
    }
    dropUndo();
    const box = document.createElement('span');
    box.className = 'quick-box';
    const input = document.createElement('input');
    input.className = 'input input-sm';
    input.value = btn.dataset.quickValue;
    input.inputMode = btn.dataset.quickColumn === 'stock' ? 'numeric' : 'decimal';
    input.autocomplete = 'off';
    input.setAttribute('aria-label', btn.dataset.quickName);
    input.size = Math.max(5, input.value.length + 1);
    const ok = document.createElement('button');
    ok.type = 'button';
    ok.className = 'btn btn-primary btn-sm';
    ok.setAttribute('aria-label', 'Save');
    ok.innerHTML = CHECK;
    box.appendChild(input);
    box.appendChild(ok);
    btn.hidden = true;
    btn.insertAdjacentElement('afterend', box);
    const state = (btn._morphQuick = { box: box, input: input, busy: false });

    function close(focus) {
      // Taking the box away blurs its field, which asks to close it once more.
      if (btn._morphQuick !== state) return;
      btn._morphQuick = null;
      box.remove();
      btn.hidden = false;
      if (focus) btn.focus();
    }
    state.close = close;

    // An answer may arrive while another row is being typed in: it leaves the focus there.
    function here() {
      return box.contains(document.activeElement) || document.activeElement === document.body;
    }

    function refuse(message) {
      box.querySelectorAll('.field-refusal').forEach(function (n) { n.remove(); });
      const note = document.createElement('span');
      note.className = 'field-refusal';
      note.id = 'morph-quick-refusal';
      note.setAttribute('role', 'alert');
      note.textContent = message;
      box.appendChild(note);
      input.setAttribute('aria-invalid', 'true');
      input.setAttribute('aria-errormessage', note.id);
      input.classList.remove('is-refused');
      void input.offsetWidth; // the nudge again for a second refusal
      input.classList.add('is-refused');
      if (here()) input.focus();
    }

    function save(step) {
      if (state.busy) return;
      const value = input.value.trim();
      const was = btn.dataset.quickValue;
      const next = step && neighbour(btn, step);
      if (value === was) {
        close(!next);
        if (next) open(next);
        return;
      }
      state.busy = ok.disabled = input.readOnly = true;
      send(btn, value, was).then(function (answer) {
        if (!answer.ok) {
          if ('value' in answer) {
            btn.dataset.quickValue = answer.value;
            btn.textContent = answer.text;
          }
          state.busy = ok.disabled = input.readOnly = false;
          return refuse(answer.error);
        }
        const mine = here();
        close(mine && !next);
        show(btn, answer);
        say(answer.said);
        offerUndo(btn, was);
        if (next && mine) {
          const kept = undo;
          undo = null; // opening the next row must not take this row's Undo away
          open(next);
          undo = kept;
        }
      }).catch(function (e) {
        state.busy = ok.disabled = input.readOnly = false;
        refuse(e.message);
      });
    }

    ok.addEventListener('click', function () { save(0); });
    input.addEventListener('keydown', function (e) {
      if (e.isComposing) return;
      if (e.key === 'Enter') { e.preventDefault(); save(0); }
      else if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); close(true); }
      else if (e.key === 'ArrowDown') { e.preventDefault(); save(1); }
      else if (e.key === 'ArrowUp') { e.preventDefault(); save(-1); }
    });
    box.addEventListener('focusout', function (e) {
      if (box.contains(e.relatedTarget) || state.busy) return;
      if (btn._morphQuick && input.value.trim() === btn.dataset.quickValue) close(false);
    });
    input.focus();
    input.select();
  }

  document.addEventListener('click', function (e) {
    const btn = e.target.closest && e.target.closest('[data-quick]');
    if (!btn) return;
    e.preventDefault();
    open(btn);
  });
  // htmx keeps the page's markup for the Back button: a box kept there would be dead.
  document.addEventListener('htmx:beforeHistorySave', function () {
    dropUndo();
    document.querySelectorAll('[data-quick]').forEach(function (btn) {
      if (btn._morphQuick) btn._morphQuick.close(false);
    });
  });

  // A number typed and not saved, on any row: leaving the page asks first (dashboard.js).
  function unsaved() {
    return Array.prototype.some.call(document.querySelectorAll('[data-quick]'), function (btn) {
      const q = btn._morphQuick;
      return !!q && q.input.value.trim() !== btn.dataset.quickValue;
    });
  }
  window.addEventListener('beforeunload', function (e) {
    if (unsaved()) { e.preventDefault(); e.returnValue = ''; }
  });

  Morph.quick = { open: open, unsaved: unsaved };
})();
