/* Install before legacy app scripts: every existing same-origin fetch gets CSRF. */
'use strict';
(() => {
  const nativeFetch = window.fetch.bind(window);
  const sessionReady = nativeFetch('/api/auth/status', { credentials: 'same-origin' })
    .then(async response => {
      if (!response.ok) throw new Error('Session unavailable');
      const status = await response.json();
      if (!status.authenticated) {
        window.location.replace('/login');
        throw new Error('Sign-in required');
      }
      return status.csrf_token;
    });
  // Handle startup rejection even if no legacy request has started yet.
  sessionReady.catch(() => {});
  window.fetch = async (input, init) => {
    const request = new Request(input, init);
    const url = new URL(request.url);
    if (url.origin === window.location.origin && url.pathname.startsWith('/api/')) {
      const csrf = await sessionReady;
      const headers = new Headers(request.headers);
      if (!['GET', 'HEAD', 'OPTIONS'].includes(request.method)) headers.set('X-CSRF-Token', csrf);
      const response = await nativeFetch(new Request(request, { headers, credentials: 'same-origin' }));
      if (response.status === 401) window.location.replace('/login');
      return response;
    }
    return nativeFetch(request);
  };
  window.ownerLogout = async () => {
    const response = await window.fetch('/api/auth/logout', { method: 'POST' });
    if (response.ok) window.location.replace('/login');
  };
  document.addEventListener('DOMContentLoaded', () => {
    document.getElementById('owner-logout')?.addEventListener('click', () => {
      window.ownerLogout().catch(() => alert('Chiqishda xatolik. Qayta urinib ko‘ring.'));
    });
  });
})();
