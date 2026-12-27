/* The installments message beside a price: Stripe's Payment Method Messaging Element.
 * Stripe decides whether to show it and writes every figure in it. A product sold in
 * several forms follows the picker: the page's price changes, and the amount with it.
 */
(function () {
  'use strict';

  var SRC = 'https://js.stripe.com/v3/';
  var box = document.querySelector('[data-pay-over-time]');
  var configEl = document.getElementById('pay-over-time-config');
  if (!box || !configEl) return;

  var cfg;
  try {
    cfg = JSON.parse(configEl.textContent);
  } catch (e) {
    return;
  }

  function gone() {
    box.style.display = 'none';
  }

  function amountNow() {
    var input = document.querySelector('[data-pdp-variant-input]');
    if (input && Object.prototype.hasOwnProperty.call(cfg.variants, input.value)) {
      return cfg.variants[input.value]; // 0 for a free edition
    }
    return cfg.amount;
  }

  function start() {
    var mount = box.querySelector('[data-pay-over-time-mount]');
    var stripe, message, amount;

    function show() {
      var next = amountNow();
      if (next === amount) return;
      amount = next;
      try {
        if (message) message.destroy();
        message = null;
        box.style.display = amount > 0 ? '' : 'none';
        if (!(amount > 0)) return;
        message = stripe.elements().create('paymentMethodMessaging', {
          amount: amount,
          currency: cfg.currency,
        });
        message.mount(mount);
      } catch (e) {
        gone(); // Stripe refused it: the page keeps its price alone
      }
    }

    try {
      stripe = window.Stripe(cfg.key);
    } catch (e) {
      gone();
      return;
    }
    show();
    var price = document.querySelector('[data-pdp-price]');
    if (price && window.MutationObserver) {
      new MutationObserver(show).observe(price, {
        childList: true, characterData: true, subtree: true,
      });
    }
  }

  if (window.Stripe) {
    start();
    return;
  }
  // The cart's wallet buttons load the same script; it must be on a page only once.
  var script = document.querySelector('script[src^="' + SRC + '"]');
  if (!script) {
    script = document.createElement('script');
    script.src = SRC;
    script.async = true;
    document.head.appendChild(script);
  }
  script.addEventListener('load', start);
  script.addEventListener('error', gone);
})();
