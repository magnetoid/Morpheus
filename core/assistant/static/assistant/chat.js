/* Linda's chat, the parts the full page (assistant/page.html) and the small
   window (assistant/_floating_widget.html) share. What Linda is doing while she
   works is activity.js; this file draws what was said.

   - renderMarkdown: the Markdown Linda writes, tables included. It escapes
     first and adds markup after, so nothing she quotes can run.
   - makeTypewriter: the paced reveal of her answer.
   - follow: keeps the newest text in view only while the reader is at the
     bottom, and otherwise offers a "Latest" button.
   - decorate: a Copy button under an answer and on each code block.
   - retry: a "Try again" button under a reply that failed. */
(function (root) {
  'use strict';

  function escapeHtml(s) {
    return String(s == null ? '' : s).replace(/[<>&"]/g, function (c) {
      return { '<': '&lt;', '>': '&gt;', '&': '&amp;', '"': '&quot;' }[c];
    });
  }

  var DIVIDER = /^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$/;

  function cells(line) {
    var s = line.trim();
    if (s.charAt(0) === '|') s = s.slice(1);
    if (s.charAt(s.length - 1) === '|') s = s.slice(0, -1);
    return s.split('|').map(function (c) { return c.trim(); });
  }

  function alignments(divider) {
    return cells(divider).map(function (c) {
      var left = c.charAt(0) === ':';
      var right = c.charAt(c.length - 1) === ':';
      if (left && right) return 'center';
      if (right) return 'right';
      return '';
    });
  }

  function tableHtml(rows, align) {
    function cell(tag, text, i) {
      var a = align[i] ? ' style="text-align:' + align[i] + '"' : '';
      return '<' + tag + a + '>' + text + '</' + tag + '>';
    }
    var head = cells(rows[0]).map(function (c, i) { return cell('th', c, i); }).join('');
    var body = rows.slice(1).map(function (r) {
      var cs = cells(r);
      while (cs.length < align.length) cs.push('');
      return '<tr>' + cs.slice(0, Math.max(align.length, 1)).map(function (c, i) {
        return cell('td', c, i);
      }).join('') + '</tr>';
    }).join('');
    return '<div class="lc-table"><table><thead><tr>' + head + '</tr></thead><tbody>'
      + body + '</tbody></table></div>';
  }

  function renderMarkdown(src) {
    if (!src) return '';
    var held = [];
    function hold(html) {
      held.push(html);
      return '\n\n\u0000' + (held.length - 1) + '\u0000\n\n';
    }
    // NUL marks the blocks held aside below; text that carried its own could
    // pull one of them into a link's address. No answer needs the character.
    var out = escapeHtml(String(src).replace(/\u0000/g, '')).replace(/&quot;/g, '"');
    // Code blocks first, kept aside so nothing below reads them as a table or a list.
    out = out.replace(/```[^\n]*\n?([\s\S]*?)```/g, function (_, body) {
      return hold('<pre><code>' + body.replace(/\n$/, '') + '</code></pre>');
    });
    out = out.replace(/`([^`\n]+)`/g, '<code>$1</code>');
    out = out.replace(/\*\*([^*\n]+)\*\*/g, '<strong>$1</strong>');
    out = out.replace(/(^|[\s(|])\*([^*\n]+)\*/g, '$1<em>$2</em>');
    // Links: http(s) or a path on this site only.
    out = out.replace(
      /\[([^\]]+)\]\((https?:\/\/[^\s)"]+|\/[^\s)"]*)\)/g,
      '<a href="$2" target="_blank" rel="noopener">$1</a>'
    );
    // Tables: a row of cells, a divider (|---|:--:|), then rows until a line without a pipe.
    var lines = out.split('\n');
    var kept = [];
    for (var i = 0; i < lines.length; i++) {
      if (lines[i].indexOf('|') !== -1 && i + 1 < lines.length && DIVIDER.test(lines[i + 1])) {
        var rows = [lines[i]];
        var align = alignments(lines[i + 1]);
        i += 2;
        while (i < lines.length && lines[i].trim() && lines[i].indexOf('|') !== -1) rows.push(lines[i++]);
        i -= 1;
        kept.push(hold(tableHtml(rows, align)));
      } else {
        kept.push(lines[i]);
      }
    }
    out = kept.join('\n');
    out = out.replace(/(^|\n)&gt;\s?(.+)(?=\n|$)/g, '$1<blockquote>$2</blockquote>');
    out = out.replace(/((?:(?:^|\n)[-*]\s+.+)+)/g, function (block) {
      var items = block.trim().split(/\n[-*]\s+/).map(function (s) {
        return '<li>' + s.replace(/^[-*]\s+/, '') + '</li>';
      });
      return '\n<ul>' + items.join('') + '</ul>';
    });
    out = out.replace(/((?:(?:^|\n)\d+\.\s+.+)+)/g, function (block) {
      var items = block.trim().split(/\n\d+\.\s+/).map(function (s) {
        return '<li>' + s.replace(/^\d+\.\s+/, '') + '</li>';
      });
      return '\n<ol>' + items.join('') + '</ol>';
    });
    out = out.split(/\n{2,}/).map(function (chunk) {
      chunk = chunk.trim();
      if (!chunk) return '';
      if (/^\u0000\d+\u0000$/.test(chunk)) return chunk;
      if (/^<(ul|ol|pre|blockquote|p|h\d)/.test(chunk)) return chunk;
      return '<p>' + chunk.replace(/\n/g, ' ') + '</p>';
    }).filter(Boolean).join('\n');
    return out.replace(/\u0000(\d+)\u0000/g, function (_, n) { return held[+n]; });
  }

  /* Answer text arrives in chunks and is shown a few letters at a time,
     faster when the server is ahead. onIdle runs whenever it has caught up. */
  function makeTypewriter(bodyEl, onIdle) {
    var queue = [];
    var raw = '';
    var draining = false;
    function idle() {
      bodyEl.classList.remove('is-typing');
      if (onIdle) onIdle();
    }
    function tick() {
      if (!queue.length) { draining = false; idle(); return; }
      var delay = queue.length > 200 ? 4 : (queue.length > 60 ? 12 : 22);
      raw += queue.shift();
      bodyEl.innerHTML = renderMarkdown(raw);
      bodyEl.classList.add('is-typing');
      setTimeout(tick, delay);
    }
    return {
      enqueue: function (text) {
        for (var i = 0; i < text.length; i++) queue.push(text[i]);
        if (!draining) { draining = true; tick(); }
      },
      finalize: function (text) {
        queue.length = 0;
        raw = text || raw;
        bodyEl.innerHTML = renderMarkdown(raw);
        idle();
      },
    };
  }

  /* The chat follows new text only while the reader is at its bottom. Anything
     added to the log (a message, a word, a step) counts, so no caller scrolls. */
  function follow(log) {
    if (log._lindaFollow) return log._lindaFollow;
    var pinned = true;
    var queued = false;
    var bar = document.createElement('div');
    bar.className = 'lc-jump';
    var btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'lc-jump-btn';
    btn.textContent = '\u2193 Latest';
    btn.hidden = true;
    bar.appendChild(btn);

    function gap() { return log.scrollHeight - log.scrollTop - log.clientHeight; }
    function toBottom() {
      pinned = true;
      btn.hidden = true;
      log.scrollTo({ top: log.scrollHeight, behavior: 'instant' });
    }
    log.addEventListener('scroll', function () {
      pinned = gap() < 48;
      if (pinned) btn.hidden = true;
    }, { passive: true });
    btn.addEventListener('click', toBottom);

    new MutationObserver(function () {
      // The button stays last, so it sits at the foot of what is in view.
      if (log.lastElementChild !== bar) log.appendChild(bar);
      if (queued) return;
      queued = true;
      requestAnimationFrame(function () {
        queued = false;
        if (pinned) toBottom();
        else if (gap() > 48) btn.hidden = false;
      });
    }).observe(log, { childList: true, subtree: true, characterData: true });
    log.appendChild(bar);

    log._lindaFollow = { toBottom: toBottom };
    return log._lindaFollow;
  }

  function copy(text, btn) {
    function done(ok) {
      var label = btn.querySelector('.lc-copy-label');
      if (!label) return;
      label.textContent = ok ? 'Copied' : 'Copy failed';
      setTimeout(function () { label.textContent = 'Copy'; }, 1500);
    }
    if (navigator.clipboard && window.isSecureContext) {
      navigator.clipboard.writeText(text).then(function () { done(true); }, function () { done(false); });
      return;
    }
    var area = document.createElement('textarea');
    area.value = text;
    area.setAttribute('readonly', '');
    area.style.cssText = 'position:fixed;top:-1000px;opacity:0;';
    document.body.appendChild(area);
    area.select();
    var ok = false;
    try { ok = document.execCommand('copy'); } catch (_) {}
    area.remove();
    done(ok);
  }

  function copyButton(getText, extraClass) {
    var btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'lc-copy' + (extraClass ? ' ' + extraClass : '');
    btn.innerHTML = '<svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor"'
      + ' stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
      + '<rect x="9" y="9" width="13" height="13" rx="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/>'
      + '</svg><span class="lc-copy-label">Copy</span>';
    btn.addEventListener('click', function () { copy(getText(), btn); });
    return btn;
  }

  /* The answer as the reader sees it, without the code blocks' own Copy buttons
     (innerText leaves out what is not displayed, so they are hidden while it reads). */
  function answerText(bodyEl) {
    var controls = bodyEl.querySelectorAll('.lc-copy');
    controls.forEach(function (b) { b.style.display = 'none'; });
    var text = bodyEl.innerText.trim();
    controls.forEach(function (b) { b.style.display = ''; });
    return text;
  }

  /* A Copy button under an answer, and one on each code block in it. Safe to
     call again: an answer re-rendered by the typewriter gets its buttons back. */
  function decorate(msgEl, bodyEl) {
    if (!msgEl || !bodyEl || !bodyEl.textContent.trim()) return;
    if (!msgEl.querySelector(':scope > .lc-actions')) {
      var actions = document.createElement('div');
      actions.className = 'lc-actions';
      actions.appendChild(copyButton(function () { return answerText(bodyEl); }));
      msgEl.appendChild(actions);
    }
    bodyEl.querySelectorAll('pre').forEach(function (pre) {
      if (pre.querySelector('.lc-copy')) return;
      var code = pre.querySelector('code') || pre;
      pre.appendChild(copyButton(function () { return code.innerText; }, 'lc-copy-code'));
    });
  }

  /* Under a reply that failed: one button that sends the same message again. */
  function retry(msgEl, again) {
    if (!msgEl) return;
    // An error message is nothing worth copying.
    var actions = msgEl.querySelector(':scope > .lc-actions');
    if (actions) actions.remove();
    var row = document.createElement('div');
    row.className = 'lc-retry';
    var btn = document.createElement('button');
    btn.type = 'button';
    btn.textContent = 'Try again';
    btn.addEventListener('click', function () {
      row.remove();
      again();
    });
    row.appendChild(btn);
    msgEl.appendChild(row);
  }

  var api = {
    escapeHtml: escapeHtml,
    renderMarkdown: renderMarkdown,
    makeTypewriter: makeTypewriter,
    follow: follow,
    decorate: decorate,
    retry: retry,
  };
  root.LindaChat = api;
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
})(typeof window !== 'undefined' ? window : globalThis);
