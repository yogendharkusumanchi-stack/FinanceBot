import assert from 'node:assert/strict';
import test from 'node:test';
import { resolveApiBaseUrl } from '../src/services/apiConfig.ts';

test('development defaults to /api proxy when unset or empty', () => {
  assert.equal(resolveApiBaseUrl(undefined, false), '/api');
  assert.equal(resolveApiBaseUrl('', false), '/api');
  assert.equal(resolveApiBaseUrl('   ', false), '/api');
});

test('development accepts local http URLs and strips trailing slashes', () => {
  assert.equal(resolveApiBaseUrl('http://127.0.0.1:8000', false), 'http://127.0.0.1:8000');
  assert.equal(resolveApiBaseUrl('http://localhost:8000///', false), 'http://localhost:8000');
  assert.equal(resolveApiBaseUrl('/custom-api/', false), '/custom-api');
});

test('production requires VITE_API_BASE_URL', () => {
  assert.throws(() => resolveApiBaseUrl(undefined, true), /required in production/i);
  assert.throws(() => resolveApiBaseUrl('', true), /required in production/i);
  assert.throws(() => resolveApiBaseUrl('   ', true), /required in production/i);
});

test('production rejects localhost and loopback API URLs', () => {
  assert.throws(() => resolveApiBaseUrl('https://localhost:8000', true), /localhost/i);
  assert.throws(() => resolveApiBaseUrl('https://127.0.0.1:8000', true), /localhost/i);
  assert.throws(() => resolveApiBaseUrl('https://0.0.0.0:8000', true), /localhost/i);
  assert.throws(() => resolveApiBaseUrl('https://[::1]:8000', true), /localhost/i);
  assert.throws(() => resolveApiBaseUrl('https://sub.localhost', true), /localhost/i);
});

test('production rejects HTTP, malformed, placeholder, credentialed, and query URLs', () => {
  assert.throws(() => resolveApiBaseUrl('http://api.example.com', true), /https:\/\//i);
  assert.throws(() => resolveApiBaseUrl('not-a-url', true), /valid URL/i);
  assert.throws(() => resolveApiBaseUrl('https://<your-render>.onrender.com', true), /placeholder/i);
  assert.throws(() => resolveApiBaseUrl('https://user:pw@api.example.com', true), /credentials/i);
  assert.throws(() => resolveApiBaseUrl('https://api.example.com?token=1', true), /query/i);
  assert.throws(() => resolveApiBaseUrl('https://api.example.com#hash', true), /fragments/i);
  assert.throws(() => resolveApiBaseUrl('/api', true), /valid URL/i);
});

test('production accepts valid HTTPS API URL and normalizes trailing slashes', () => {
  assert.equal(resolveApiBaseUrl('https://api.example.com', true), 'https://api.example.com');
  assert.equal(resolveApiBaseUrl('https://api.example.com/', true), 'https://api.example.com');
  assert.equal(resolveApiBaseUrl('https://api.example.com/v1/', true), 'https://api.example.com/v1');
});
