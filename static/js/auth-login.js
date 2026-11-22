'use strict';
const form = document.getElementById('login-form');
const message = document.getElementById('message');
const submit = document.getElementById('submit');
fetch('/api/auth/status', { credentials: 'same-origin' })
  .then(response => response.json())
  .then(status => {
    if (status.authenticated) window.location.replace('/');
    if (!status.configured) {
      form.hidden = true;
      document.getElementById('setup').hidden = false;
    }
  })
  .catch(() => { message.textContent = 'Server bilan aloqa yo‘q. Qayta urinib ko‘ring.'; });
form.addEventListener('submit', async event => {
  event.preventDefault();
  submit.disabled = true;
  message.textContent = '';
  try {
    const response = await fetch('/api/auth/login', {
      method: 'POST', credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ password: form.elements.password.value }),
    });
    form.elements.password.value = '';
    if (response.ok) { window.location.replace('/'); return; }
    message.textContent = response.status === 429
      ? 'Urinishlar limiti tugadi. 15 daqiqadan keyin qayta urinib ko‘ring.'
      : response.status === 503 ? 'Administrator paroli hali sozlanmagan.' : 'Parol noto‘g‘ri.';
  } catch {
    message.textContent = 'Server bilan aloqa yo‘q. Qayta urinib ko‘ring.';
  } finally { submit.disabled = false; }
});
