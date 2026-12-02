/* Floating AI Workshop Assistant */
(function () {
  const toggle = document.getElementById('chat-toggle');
  const panel = document.getElementById('chat-panel');
  if (!toggle || !panel) return;
  const body = document.getElementById('chat-body');
  const form = document.getElementById('chat-form');
  const input = document.getElementById('chat-input');
  const history = [];
  let busy = false;

  function escapeHtml(s) { return s.replace(/[&<>"']/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]; }); }
  function add(role, text) {
    const el = document.createElement('div');
    el.className = 'msg ' + role;
    if (role === 'bot') el.innerHTML = escapeHtml(text).replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>');
    else el.textContent = text;
    body.appendChild(el);
    body.scrollTop = body.scrollHeight;
    return el;
  }
  function open(show) {
    panel.hidden = !show;
    if (show) input.focus();
  }
  toggle.addEventListener('click', function () { open(panel.hidden); });
  document.getElementById('chat-close').addEventListener('click', function () { open(false); });
  document.addEventListener('keydown', function (e) { if (e.key === 'Escape') open(false); });

  async function send(text) {
    if (busy || !text) return;
    busy = true;
    add('user', text);
    const typing = add('bot', 'Thinking…');
    typing.classList.add('typing');
    try {
      const res = await fetch(window.APP.chatUrl, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-CSRFToken': window.csrfToken() },
        body: JSON.stringify({ message: text, history: history.slice(-6) })
      });
      const data = await res.json();
      typing.remove();
      const reply = data.reply || data.error || 'Sorry, something went wrong.';
      add('bot', reply);
      history.push({ role: 'user', text: text }, { role: 'bot', text: reply });
    } catch (err) {
      typing.remove();
      add('bot', 'I could not reach the server. Please check your connection and try again.');
    }
    busy = false;
  }
  form.addEventListener('submit', function (e) {
    e.preventDefault();
    const text = input.value.trim();
    input.value = '';
    send(text);
  });
  document.querySelectorAll('.chat-chips button').forEach(function (b) {
    b.addEventListener('click', function () { open(true); send(b.dataset.q); });
  });
})();
