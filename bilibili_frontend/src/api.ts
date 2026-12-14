// Development requests use Vite's /api proxy, including authenticated previews.
const base = import.meta.env.DEV
  ? ''
  : (import.meta.env.VITE_API_BASE_URL ?? 'https://api.lsj.baby').trim().replace(/\/+$/, '')

export function apiFetch(path: string, options?: RequestInit) {
  return fetch(base + path, {...options, credentials: 'same-origin'})
}
