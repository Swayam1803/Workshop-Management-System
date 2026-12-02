/* Workshop create/edit form: show only the fields that apply to the chosen mode */
(function () {
  const mode = document.getElementById('mode');
  if (!mode) return;
  const venue = document.getElementById('venue-group');
  const link = document.getElementById('link-group');
  function apply() {
    venue.style.display = mode.value === 'Online' ? 'none' : '';
    link.style.display = mode.value === 'Offline' ? 'none' : '';
    document.getElementById('meeting_link').required = mode.value === 'Online';
    document.getElementById('venue').required = mode.value !== 'Online';
  }
  mode.addEventListener('change', apply);
  apply();
})();
