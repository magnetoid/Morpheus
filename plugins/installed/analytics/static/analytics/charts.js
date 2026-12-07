/* The Traffic chart's hover line. Listens on the document, so it works on a page the
   dashboard swapped in or brought back with the Back button, and binds only once. */
(function () {
  if (window.morphTrafficCharts) return;
  window.morphTrafficCharts = true;
  var open = null;

  function points(chart) {
    if (!chart._points) chart._points = JSON.parse(chart.querySelector('script').textContent);
    return chart._points;
  }

  function hide() {
    if (!open) return;
    open.querySelectorAll('[data-chart-cursor],[data-chart-dot],[data-chart-tip]').forEach(function (el) {
      el.hidden = true;
    });
    open = null;
  }

  function add(tip, tag, text) {
    tip.appendChild(document.createElement(tag)).textContent = text;
  }

  function show(chart, index) {
    if (open && open !== chart) hide();
    open = chart;
    var all = points(chart);
    index = Math.max(0, Math.min(all.length - 1, index));
    chart._index = index;
    var point = all[index];
    var left = index / Math.max(1, all.length - 1) * 100;
    var cursor = chart.querySelector('[data-chart-cursor]');
    var dot = chart.querySelector('[data-chart-dot]');
    var tip = chart.querySelector('[data-chart-tip]');
    cursor.style.left = dot.style.left = left + '%';
    dot.style.bottom = point.y + '%';
    tip.replaceChildren();
    add(tip, 'span', point.label);
    add(tip, 'strong', point.value);
    add(tip, 'span', point.beforeLabel + ': ' + point.before);
    tip.style.left = left < 50 ? 'calc(' + left + '% + 12px)' : 'auto';
    tip.style.right = left < 50 ? 'auto' : 'calc(' + (100 - left) + '% + 12px)';
    cursor.hidden = dot.hidden = tip.hidden = false;
  }

  document.addEventListener('pointermove', function (e) {
    var chart = e.target.closest && e.target.closest('[data-traffic-chart]');
    if (!chart) {
      if (open !== document.activeElement) hide();
      return;
    }
    var box = chart.getBoundingClientRect();
    show(chart, Math.round((e.clientX - box.left) / box.width * (points(chart).length - 1)));
  });
  document.addEventListener('keydown', function (e) {
    var chart = document.activeElement;
    if (!chart || !chart.matches('[data-traffic-chart]')) return;
    if (e.key === 'Escape') return hide();
    var step = { ArrowLeft: -1, ArrowRight: 1 }[e.key];
    if (!step) return;
    e.preventDefault();
    show(chart, open === chart ? chart._index + step : points(chart).length - 1);
  });
  document.addEventListener('focusout', hide);
})();
