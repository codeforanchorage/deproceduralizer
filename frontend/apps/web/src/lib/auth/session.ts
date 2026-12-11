/**
 * Server-side session for the site password.
 *
 * A visitor who gives the right password (or a one-time share link) gets an
 * httpOnly cookie. Its value is an HMAC keyed by SITE_PASSWORD, so it cannot
 * be forged without the password and stops working when the password changes.
 * The proxy (src/proxy.ts) checks it on every request.
 *
 * Uses Web Crypto so it runs wherever the proxy runs.
 */

export const SESSION_COOKIE = 'site_session';
export const SESSION_MAX_AGE_SECONDS = 60 * 60 * 24 * 30;

const SESSION_MESSAGE = 'deproceduralizer-site-session-v1';
const LOGIN_PAGE = '/auth';
const LOGIN_ENDPOINT = '/auth/session';

async function hmacHex(key: string, message: string): Promise<string> {
  const encoder = new TextEncoder();
  const cryptoKey = await crypto.subtle.importKey(
    'raw',
    encoder.encode(key),
    { name: 'HMAC', hash: 'SHA-256' },
    false,
    ['sign']
  );
  const signature = await crypto.subtle.sign('HMAC', cryptoKey, encoder.encode(message));
  return Array.from(new Uint8Array(signature), (byte) => byte.toString(16).padStart(2, '0')).join('');
}

/** Compares two strings without stopping at the first difference. */
function constantTimeEqual(a: string, b: string): boolean {
  if (a.length !== b.length) return false;
  let difference = 0;
  for (let i = 0; i < a.length; i++) {
    difference |= a.charCodeAt(i) ^ b.charCodeAt(i);
  }
  return difference === 0;
}

/** The cookie value that proves knowledge of the given site password. */
export function sessionTokenFor(sitePassword: string): Promise<string> {
  return hmacHex(sitePassword, SESSION_MESSAGE);
}

/**
 * Whether a cookie value is a valid session for the given site password.
 * With no password configured nothing is valid, so the site stays closed.
 */
export async function isValidSession(
  cookieValue: string | undefined,
  sitePassword: string | undefined
): Promise<boolean> {
  if (!cookieValue || !sitePassword) return false;
  return constantTimeEqual(cookieValue, await sessionTokenFor(sitePassword));
}

/** Whether a submitted password matches the site password. */
export async function isCorrectPassword(
  submitted: string,
  sitePassword: string
): Promise<boolean> {
  // Compare HMACs of both so the comparison time does not depend on the input.
  const [a, b] = await Promise.all([sessionTokenFor(submitted), sessionTokenFor(sitePassword)]);
  return constantTimeEqual(a, b);
}

/**
 * Whether a request may be served to a visitor who has no session.
 *
 * Only the login page (read) and the login endpoint (POST) qualify. Server
 * actions are POSTs to whatever page calls them, so any other method on the
 * login page is refused: otherwise every action would be reachable there.
 */
export function isPublicRequest(method: string, pathname: string): boolean {
  if (pathname === LOGIN_ENDPOINT) return method === 'POST';
  if (pathname === LOGIN_PAGE) return method === 'GET' || method === 'HEAD';
  return false;
}

export const LOGIN_PAGE_PATH = LOGIN_PAGE;
