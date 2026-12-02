/* Global behaviour: CSRF helper, confirmations, notifications, auto-submitting filters */
(function () {
  const csrf = () => document.querySelector('meta[name="csrf-token"]').content;
  window.csrfToken = csrf;

  // Confirm dialogs for destructive forms: <form data-confirm="Are you sure?">
  document.addEventListener('submit', function (e) {
    const msg = e.target.dataset && e.target.dataset.confirm;
    if (msg && !window.confirm(msg)) e.preventDefault();
  });

  // Filters that submit when changed
  document.querySelectorAll('[data-autosubmit]').forEach(function (el) {
    el.addEventListener('change', function () { el.form.submit(); });
  });

  // Notifications dropdown
  const badge = document.getElementById('notif-badge');
  function setBadge(n) {
    if (!badge) return;
    badge.hidden = !n;
    badge.textContent = n > 9 ? '9+' : n;
  }
  function post(url) {
    return fetch(url, { method: 'POST', headers: { 'X-CSRFToken': csrf(), 'X-Requested-With': 'fetch' }, keepalive: true })
      .then(function (r) { return r.json(); });
  }
  document.querySelectorAll('.notif-item[data-notif]').forEach(function (a) {
    a.addEventListener('click', function (e) {
      if (!a.classList.contains('unread')) return;
      e.preventDefault();
      post('/notifications/' + a.dataset.notif + '/read').catch(function () {}).finally(function () { window.location = a.href; });
    });
  });
  const markAll = document.getElementById('mark-all-read');
  if (markAll) {
    markAll.addEventListener('click', function () {
      post(window.APP.readAllUrl).then(function (d) {
        setBadge(d.unread);
        document.querySelectorAll('.notif-item.unread').forEach(function (n) { n.classList.remove('unread'); });
      });
    });
  }
})();
