/* Fetches the editor (241 KB) the first time a page has a field for it.
   base.html calls MorphRichText.scan() after every in-app navigation; until the bundle
   is here that is this function, and the bundle replaces it with its own and scans the
   page itself when it loads. */
(function () {
  var bundle = document.currentScript.dataset.bundle;
  function scan() {
    if (!bundle || !document.querySelector('[data-richtext]')) return;
    var script = document.createElement('script');
    script.src = bundle;
    bundle = '';
    document.head.appendChild(script);
  }
  window.MorphRichText = { scan: scan };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', scan);
  else scan();
})();
