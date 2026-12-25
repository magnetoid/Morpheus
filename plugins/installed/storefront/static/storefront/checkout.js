/* The one-page checkout's script, shared by every theme.

   1. When the address or the delivery choice changes, it asks the same page
      what that costs (a POST marked `quote`, which places no order) and swaps
      in the page's own delivery choices and totals, so the price a shopper
      pays stands above the button before they press it.
   2. It marks the fields an order cannot go without, and puts the cursor in
      the first one, before the form is sent and after the server refused it.

   Without this script the page works as before: the server shows a new price
   once and asks for the order again. */
(function () {
  'use strict';

  var form = document.querySelector('form[data-checkout-form]');
  if (!form) return;

  var PRICED_BY = ['country', 'postal_code', 'state', 'city', 'address_line1'];
  var timer = null;
  /* One quote at a time, and never beside the order itself: each of them saves
     the shopper's session, and the one that finishes last would overwrite what
     the other wrote (the order's payment details, if a quote came in last). */
  var running = false;
  var again = null;
  var sendWhenDone = false;

  function regions(root) {
    var found = {};
    root.querySelectorAll('[data-checkout-region]').forEach(function (el) {
      found[el.getAttribute('data-checkout-region')] = el;
    });
    return found;
  }

  function swap(html, keepRates) {
    var fresh = regions(new DOMParser().parseFromString(html, 'text/html'));
    var here = regions(document);
    /* A keyboard user is on a control inside a part that is about to be
       replaced: find the same control again afterwards. */
    var active = document.activeElement;
    var focused = active && active.name ? { name: active.name, value: active.value } : null;
    Object.keys(here).forEach(function (name) {
      if (!fresh[name] || (keepRates && name === 'rates')) return;
      var held = focused && here[name].contains(active);
      here[name].innerHTML = fresh[name].innerHTML;
      if (!held) return;
      var same = Array.prototype.filter.call(
        here[name].querySelectorAll('[name="' + focused.name + '"]'),
        function (el) {
          return el.value === focused.value;
        }
      )[0];
      if (same) same.focus();
    });
  }

  function finished() {
    running = false;
    form.removeAttribute('aria-busy');
    if (again) {
      var next = again;
      again = null;
      refresh(next.keepRates);
    } else if (sendWhenDone) {
      sendWhenDone = false;
      if (form.requestSubmit) form.requestSubmit();
      else form.submit();
    }
  }

  /* keepRates: the shopper only picked another delivery choice, so the list
     itself stays as it is and just the totals are replaced. */
  function refresh(keepRates) {
    clearTimeout(timer);
    timer = null;
    if (running) {
      again = { keepRates: keepRates === true && (!again || again.keepRates) };
      return;
    }
    running = true;
    var body = new FormData(form);
    body.append('quote', '1');
    form.setAttribute('aria-busy', 'true');
    fetch(window.location.pathname, {
      method: 'POST',
      body: body,
      credentials: 'same-origin',
      headers: { 'X-Requested-With': 'XMLHttpRequest' },
    })
      .then(function (response) {
        return response.ok ? response.text() : null;
      })
      .then(function (html) {
        if (html) swap(html, keepRates === true);
      })
      .catch(function () {
        /* The server prices the order again when it is placed. */
      })
      .then(finished);
  }

  function soon() {
    clearTimeout(timer);
    timer = setTimeout(refresh, 400);
  }

  form.addEventListener('change', function (event) {
    var name = event.target && event.target.name;
    if (PRICED_BY.indexOf(name) !== -1) soon();
    else if (name === 'shipping_rate_id') refresh(true);
  });

  /* ---- marking fields ---------------------------------------------- */

  function mark(field, wrong) {
    if (wrong) {
      field.setAttribute('aria-invalid', 'true');
      field.style.outline = '2px solid currentColor';
      field.style.outlineOffset = '1px';
    } else {
      field.removeAttribute('aria-invalid');
      field.style.outline = '';
      field.style.outlineOffset = '';
    }
  }

  function empty(field) {
    if (field.type === 'checkbox') return !field.checked;
    if (!field.value.trim()) return true;
    return field.type === 'email' && field.value.indexOf('@') < 1;
  }

  function show(fields) {
    fields.forEach(function (field) {
      mark(field, true);
    });
    if (fields.length) {
      fields[0].focus();
      if (fields[0].scrollIntoView) fields[0].scrollIntoView({ block: 'center' });
    }
  }

  form.addEventListener('input', function (event) {
    var field = event.target;
    if (field.getAttribute && field.getAttribute('aria-invalid') && !empty(field)) {
      mark(field, false);
    }
  });

  form.addEventListener('submit', function (event) {
    var wrong = [];
    form.querySelectorAll('[required]').forEach(function (field) {
      if (empty(field)) wrong.push(field);
    });
    if (wrong.length) {
      event.preventDefault();
      show(wrong);
      return;
    }
    /* A price still being asked for, or about to be: let it land first, then
       send the order, so the two never run side by side. */
    if (timer) refresh();
    if (running) {
      event.preventDefault();
      sendWhenDone = true;
      /* The order is on its way: say so until the page changes. */
      form.setAttribute('data-sending', 'true');
    }
  });

  /* What the server refused, named on the form it sent back. */
  var refused = (form.getAttribute('data-error-fields') || '').split(' ').filter(Boolean);
  show(
    refused
      .map(function (name) {
        return form.querySelector('[name="' + name + '"]');
      })
      .filter(Boolean)
  );
})();
