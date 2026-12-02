/* Renders every <canvas class="js-chart"> with Chart.js using the JSON config in data-config */
(function () {
  const palette = ['#4f46e5', '#2563eb', '#16a34a', '#f59e0b', '#dc2626', '#7c3aed', '#0891b2', '#64748b', '#db2777'];
  document.querySelectorAll('canvas.js-chart').forEach(function (cv) {
    if (typeof Chart === 'undefined') { cv.parentElement.textContent = 'Charts could not be loaded (check your internet connection).'; return; }
    const cfg = JSON.parse(cv.dataset.config);
    const type = cv.dataset.type || 'bar';
    const round = type === 'doughnut' || type === 'pie';
    const empty = !cfg.datasets.some(function (d) { return d.data.some(function (v) { return v > 0; }); });
    if (empty) { cv.parentElement.innerHTML = '<div class="empty-state h-100 d-flex align-items-center justify-content-center">No data yet</div>'; return; }
    cfg.datasets.forEach(function (ds, i) {
      const color = palette[i % palette.length];
      if (round) { ds.backgroundColor = palette; ds.borderWidth = 0; }
      else if (type === 'line') { ds.borderColor = color; ds.backgroundColor = color + '33'; ds.fill = true; ds.tension = .35; ds.pointRadius = 3; }
      else { ds.backgroundColor = i === 1 ? '#c7d2fe' : color; ds.borderRadius = 6; }
    });
    new Chart(cv, {
      type: type, data: { labels: cfg.labels, datasets: cfg.datasets },
      options: {
        responsive: true, maintainAspectRatio: false,
        plugins: { legend: { display: round || cfg.datasets.length > 1, position: 'bottom' } },
        scales: round ? {} : { y: { beginAtZero: true, ticks: { precision: 0 }, grid: { color: '#eef1f7' } }, x: { grid: { display: false } } }
      }
    });
  });
})();
