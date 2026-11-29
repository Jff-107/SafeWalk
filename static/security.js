// Revalida las páginas restauradas con Atrás/Adelante después de cerrar sesión.
window.addEventListener('pageshow', event => {
  if (event.persisted) window.location.reload();
});

// Incluye el token de sesión en cada acción local del panel.
const safeWalkFetch = window.fetch.bind(window);
window.fetch = (input, init = {}) => {
  const url = new URL(input instanceof Request ? input.url : input, location.href);
  const method = (init.method || (input instanceof Request ? input.method : 'GET')).toUpperCase();
  if (url.origin === location.origin && !['GET', 'HEAD', 'OPTIONS'].includes(method)) {
    const token = document.querySelector('meta[name="csrf-token"]')?.content;
    if (token) {
      const headers = new Headers(init.headers || (input instanceof Request ? input.headers : undefined));
      headers.set('X-CSRF-Token', token);
      init = {...init, headers};
    }
  }
  return safeWalkFetch(input, init);
};
