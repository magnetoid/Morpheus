/* Moved out of admin_dashboard/base.html so browsers cache it instead of
   downloading it with every page (v0.231.1). Loaded at the same spot, not deferred. */
(function () {
  var MAP = {
    // navigation / chrome
    'home':'ri-home-5-line','search':'ri-search-line','search-x':'ri-search-line',
    'bell':'ri-notification-3-line','settings':'ri-settings-3-line','cog':'ri-play-circle-line',
    'menu':'ri-menu-line','more-horizontal':'ri-more-line','arrow-down-wide-narrow':'ri-sort-desc','panel-left':'ri-side-bar-line',
    'grid-3x3':'ri-layout-grid-line','grip-vertical':'ri-draggable','sliders-horizontal':'ri-equalizer-line',
    'filter':'ri-filter-3-line','list':'ri-list-unordered','layers':'ri-stack-line',
    // people / accounts
    'user':'ri-user-line','users':'ri-group-line','user-plus':'ri-user-add-line',
    'log-in':'ri-login-box-line','log-out':'ri-logout-box-r-line',
    'lock':'ri-lock-line','key':'ri-key-2-line','key-round':'ri-key-2-line','shield':'ri-shield-line','eye':'ri-eye-line',
    // commerce
    'package':'ri-box-3-line','package-check':'ri-checkbox-circle-line',
    'shopping-bag':'ri-shopping-bag-line','shopping-cart':'ri-shopping-cart-line','truck':'ri-truck-line',
    'credit-card':'ri-bank-card-line','dollar-sign':'ri-money-dollar-circle-line','percent':'ri-percent-line',
    'tag':'ri-price-tag-3-line','gift':'ri-gift-line','store':'ri-store-2-line','building-2':'ri-building-2-line','heart':'ri-heart-line','star':'ri-star-line',
    // AI / intelligence
    'brain':'ri-brain-line','bot':'ri-robot-2-line','sparkles':'ri-sparkling-2-line','wand-2':'ri-magic-line',
    'zap':'ri-flashlight-line','flame':'ri-fire-line','lightbulb':'ri-lightbulb-line','flask-conical':'ri-flask-line',
    // data / infra
    'database':'ri-database-2-line','server':'ri-server-line','hard-drive':'ri-hard-drive-2-line','cpu':'ri-cpu-line',
    'cloud':'ri-cloud-line','plug':'ri-plug-line','unplug':'ri-plug-line','terminal':'ri-terminal-box-line',
    'code-2':'ri-code-s-slash-line','git-branch':'ri-git-branch-line','git-commit-horizontal':'ri-git-commit-line',
    'github':'ri-github-line','laptop':'ri-computer-line','smartphone':'ri-smartphone-line',
    // arrows / chevrons
    'chevron-down':'ri-arrow-down-s-line','chevron-left':'ri-arrow-left-s-line','chevron-right':'ri-arrow-right-s-line',
    'arrow-left':'ri-arrow-left-line','arrow-right':'ri-arrow-right-line',
    'trending-up':'ri-arrow-right-up-line','trending-down':'ri-arrow-right-down-line',
    'undo-2':'ri-arrow-go-back-line','maximize-2':'ri-fullscreen-line','send':'ri-send-plane-line','share-2':'ri-share-line',
    // status / feedback
    'check':'ri-check-line','check-check':'ri-check-double-line',
    'check-circle':'ri-checkbox-circle-line','check-circle-2':'ri-checkbox-circle-line',
    'circle':'ri-checkbox-blank-circle-line','dot':'ri-checkbox-blank-circle-fill','square':'ri-checkbox-blank-line',
    'x':'ri-close-line','x-circle':'ri-close-circle-line',
    'plus':'ri-add-line','plus-circle':'ri-add-circle-line','minus':'ri-subtract-line',
    'alert-triangle':'ri-error-warning-line','alert-circle':'ri-error-warning-line',
    'info':'ri-information-line','help-circle':'ri-question-line',
    // time / activity
    'calendar':'ri-calendar-line','clock':'ri-time-line','history':'ri-history-line','activity':'ri-pulse-line',
    'refresh-cw':'ri-refresh-line','refresh-ccw':'ri-arrow-go-back-line','loader':'ri-loader-4-line',
    'play-circle':'ri-play-circle-line','pause-circle':'ri-pause-circle-line',
    // files / content / media
    'download':'ri-download-2-line','upload':'ri-upload-2-line','upload-cloud':'ri-upload-cloud-2-line',
    'save':'ri-save-3-line','pencil':'ri-pencil-line','trash-2':'ri-delete-bin-line','copy':'ri-file-copy-line',
    'file':'ri-file-line','file-text':'ri-file-text-line','clipboard-list':'ri-file-list-3-line','book-open':'ri-book-open-line',
    'image':'ri-image-line','palette':'ri-palette-line','image-off':'ri-image-2-line','image-plus':'ri-image-add-line','type':'ri-text',
    'link':'ri-links-line','link-2':'ri-links-line','external-link':'ri-external-link-line',
    'mail':'ri-mail-line','message-square':'ri-chat-3-line','headphones':'ri-headphone-line',
    // charts
    'bar-chart':'ri-bar-chart-line','bar-chart-2':'ri-bar-chart-line','bar-chart-3':'ri-bar-chart-line',
    'pie-chart':'ri-pie-chart-line','line-chart':'ri-line-chart-line',
    // misc / geography / theme
    'globe':'ri-global-line','map':'ri-map-2-line','map-pin':'ri-map-pin-line','phone':'ri-phone-line',
    'languages':'ri-translate-2','folder':'ri-folder-line','inbox':'ri-inbox-line',
    'sun':'ri-sun-line','moon':'ri-moon-line','hexagon':'ri-hexagon-line',
    // config-driven names: plugin nav, settings categories, channel tiles, media
    // (these come from app.py / settings_categories.py / DB icon fields — if a
    //  name here is missing it shows the neutral fallback dot on a real feature).
    'megaphone':'ri-megaphone-line','ticket':'ri-ticket-2-line','wallet':'ri-wallet-3-line',
    'gauge':'ri-dashboard-3-line','radio':'ri-radio-line','radio-tower':'ri-broadcast-line',
    'tags':'ri-price-tag-3-line','calendar-check':'ri-calendar-check-line','users-round':'ri-team-line',
    'user-round':'ri-account-circle-line','message-circle':'ri-message-3-line','kanban':'ri-node-tree',
    'list-checks':'ri-list-check-2','list-ordered':'ri-list-ordered','facebook':'ri-facebook-circle-line',
    'braces':'ri-code-box-line','code':'ri-code-s-slash-line','target':'ri-focus-3-line',
    'scroll-text':'ri-file-list-2-line','shield-check':'ri-shield-check-line','edit-3':'ri-edit-line',
    'hash':'ri-hashtag','ghost':'ri-ghost-line','repeat':'ri-repeat-line',
    'music':'ri-music-2-line','webhook':'ri-plug-line','award':'ri-award-line',
    'sparkle':'ri-sparkling-2-line','route':'ri-route-line','puzzle':'ri-puzzle-line',
    'x-octagon':'ri-close-circle-line','alert-octagon':'ri-error-warning-line',
    'minimize-2':'ri-fullscreen-exit-line','rotate-ccw':'ri-arrow-go-back-line','archive':'ri-archive-line',
    'box':'ri-archive-stack-line','sheet':'ri-table-line','newspaper':'ri-newspaper-line',
    'film':'ri-film-line','video':'ri-vidicon-line','utensils':'ri-restaurant-line',
    'graduation-cap':'ri-graduation-cap-line','pilcrow':'ri-paragraph',
    // navigation tabs, settings tool cards and dashboard cards (v0.81.0)
    'layout-grid':'ri-layout-grid-line','folder-tree':'ri-folders-line','clipboard-check':'ri-clipboard-line',
    'file-pen':'ri-file-edit-line','git-pull-request':'ri-git-pull-request-line','git-merge':'ri-git-merge-line',
    'corner-up-right':'ri-corner-up-right-line','bed':'ri-hotel-bed-line','leaf':'ri-leaf-line',
    'smile':'ri-emotion-happy-line','message-square-warning':'ri-feedback-line','monitor-smartphone':'ri-device-line',
    'file-check':'ri-file-shield-2-line',
    'printer':'ri-printer-line','eye-off':'ri-eye-off-line','link-2-off':'ri-link-unlink',
    'git-compare':'ri-git-pull-request-line','workflow':'ri-flow-chart','pen-line':'ri-pencil-line',
    'radar':'ri-radar-line'
  };
  var FALLBACK = 'ri-checkbox-blank-circle-line';
  function renderIcons(root) {
    var scope = (root && root.querySelectorAll) ? root : document;
    var els = scope.querySelectorAll('[data-lucide]');
    for (var i = 0; i < els.length; i++) {
      var el = els[i];
      var cls = MAP[el.getAttribute('data-lucide')] || FALLBACK;
      if (el.getAttribute('data-ri') === cls) continue;        // already this glyph
      el.className = el.className.replace(/\bri-[a-z0-9-]+\b/g, '').replace(/\s+/g, ' ').trim();
      cls.split(' ').forEach(function (c) { if (c) el.classList.add(c); });
      el.setAttribute('data-ri', cls);
    }
  }
  // Shim the lucide global so every existing `lucide.createIcons()` call (24 sites)
  // renders Remix Icon glyphs instead — no other lucide API is used anywhere.
  window.lucide = { createIcons: renderIcons };
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', function () { renderIcons(document); });
  } else { renderIcons(document); }
})();
