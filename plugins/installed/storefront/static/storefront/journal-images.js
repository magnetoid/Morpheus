/* A journal article's images open full size on a click (v0.203.1).
   The layout rules are in storefront/blocks/journal_images.html, in <head>. */
(function () {
  'use strict';
  var script = document.currentScript;
  var enlarge = (script && script.dataset.enlarge) || 'Enlarge image';
  var closeLabel = (script && script.dataset.close) || 'Close';
  var dialog = null;
  var big = null;

  // The largest file the image names in its srcset, else the one it shows.
  function largest(img) {
    var best = img.currentSrc || img.src;
    var bestWidth = 0;
    (img.getAttribute('srcset') || '').split(',').forEach(function (part) {
      var bits = part.trim().split(/\s+/);
      var width = parseInt((bits[1] || '').replace(/w$/, ''), 10);
      if (bits[0] && width > bestWidth) {
        bestWidth = width;
        best = bits[0];
      }
    });
    return best;
  }

  function lightbox() {
    if (dialog) return dialog;
    dialog = document.createElement('dialog');
    dialog.className = 'journal-lightbox';
    var close = document.createElement('button');
    close.type = 'button';
    close.className = 'journal-lightbox__close';
    close.setAttribute('aria-label', closeLabel);
    close.textContent = '×';
    big = document.createElement('img');
    dialog.appendChild(close);
    dialog.appendChild(big);
    // Any click closes it: the picture, the button or the dark backdrop.
    dialog.addEventListener('click', function () {
      dialog.close();
    });
    document.body.appendChild(dialog);
    return dialog;
  }

  function open(img) {
    var source = largest(img);
    var box = lightbox();
    if (typeof box.showModal !== 'function') {
      window.open(source, '_blank', 'noopener');
      return;
    }
    big.src = source;
    big.alt = img.alt || '';
    box.showModal();
  }

  document.querySelectorAll('article [itemprop="articleBody"] img').forEach(function (img) {
    if (img.closest('a')) return; // an image that is a link keeps its link
    img.classList.add('journal-zoomable');
    img.setAttribute('tabindex', '0');
    img.setAttribute('role', 'button');
    img.setAttribute('aria-label', img.alt ? enlarge + ': ' + img.alt : enlarge);
    img.addEventListener('click', function () {
      open(img);
    });
    img.addEventListener('keydown', function (event) {
      if (event.key === 'Enter' || event.key === ' ') {
        event.preventDefault();
        open(img);
      }
    });
  });
})();
