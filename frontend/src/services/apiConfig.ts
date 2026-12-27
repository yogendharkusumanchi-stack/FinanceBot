const LOCAL_HOSTS = new Set(['localhost', '127.0.0.1', '0.0.0.0', '[::1]', '::1']);

/**
 * Resolve and validate the backend API base URL.
 *
 * - In development, an unset/empty VITE_API_BASE_URL defaults to '/api' (proxied by Vite).
 * - In production, VITE_API_BASE_URL is mandatory, must use HTTPS, and must not target
 *   localhost or loopback addresses.
 */
export function resolveApiBaseUrl(rawUrl: string | undefined, isProd: boolean): string {
  const trimmed = (rawUrl ?? '').trim();

  if (!trimmed) {
    if (isProd) {
      throw new Error(
        'VITE_API_BASE_URL is required in production builds. Set it to your deployed HTTPS backend URL.'
      );
    }
    return '/api';
  }

  if (trimmed.includes('<') || trimmed.includes('>')) {
    throw new Error('VITE_API_BASE_URL must not contain placeholder angle brackets.');
  }

  // Allow relative '/api' style path in development only
  if (!isProd && trimmed.startsWith('/') && !trimmed.startsWith('//')) {
    return trimmed.replace(/\/+$/, '') || '/api';
  }

  let parsed: URL;
  try {
    parsed = new URL(trimmed);
  } catch {
    throw new Error('VITE_API_BASE_URL must be a valid URL (e.g. https://api.example.com).');
  }

  if (parsed.username || parsed.password) {
    throw new Error('VITE_API_BASE_URL must not contain embedded credentials.');
  }

  if (parsed.search || parsed.hash) {
    throw new Error('VITE_API_BASE_URL must not include query strings or URL fragments.');
  }

  if (isProd) {
    if (parsed.protocol !== 'https:') {
      throw new Error('VITE_API_BASE_URL must use https:// in production builds.');
    }
    const hostname = parsed.hostname.toLowerCase();
    if (LOCAL_HOSTS.has(hostname) || hostname.endsWith('.localhost')) {
      throw new Error(
        'VITE_API_BASE_URL must not point to localhost or a loopback address in production builds.'
      );
    }
  } else if (parsed.protocol !== 'http:' && parsed.protocol !== 'https:') {
    throw new Error('VITE_API_BASE_URL must use http:// or https://.');
  }

  return trimmed.replace(/\/+$/, '');
}
