import 'server-only';
import { NextResponse } from 'next/server';
import { db, eq, and } from '@deproceduralizer/database';
import { shareTokens } from '@deproceduralizer/database/schema';
import {
  SESSION_COOKIE,
  SESSION_MAX_AGE_SECONDS,
  isCorrectPassword,
  sessionTokenFor,
} from '@/lib/auth/session';

/**
 * Marks an unused share token as used. Returns false when the token does not
 * exist or was already used. One statement, so a link cannot be used twice.
 */
async function consumeShareToken(token: string): Promise<boolean> {
  const consumed = await db
    .update(shareTokens)
    .set({ used: true, usedAt: new Date() })
    .where(and(eq(shareTokens.token, token), eq(shareTokens.used, false)))
    .returning({ token: shareTokens.token });
  return consumed.length > 0;
}

function readString(body: unknown, key: 'password' | 'token'): string | null {
  if (typeof body !== 'object' || body === null || !(key in body)) return null;
  const value: unknown = Reflect.get(body, key);
  return typeof value === 'string' && value.length > 0 ? value : null;
}

/**
 * Login endpoint: accepts `{ password }` or `{ token }` (a one-time share
 * link) and, on success, sets the session cookie the proxy checks.
 *
 * This is a route handler rather than a server action so the proxy can leave
 * exactly this one path open to visitors who are not signed in.
 */
export async function POST(request: Request) {
  const sitePassword = process.env.SITE_PASSWORD;
  if (!sitePassword) {
    console.error('SITE_PASSWORD environment variable not set');
    return NextResponse.json({ success: false, error: 'Configuration error' }, { status: 500 });
  }

  let body: unknown;
  try {
    body = await request.json();
  } catch {
    return NextResponse.json({ success: false, error: 'Invalid request' }, { status: 400 });
  }

  const password = readString(body, 'password');
  const token = readString(body, 'token');

  let allowed = false;
  let error = 'Invalid request';
  try {
    if (password) {
      allowed = await isCorrectPassword(password, sitePassword);
      error = 'Incorrect password';
    } else if (token) {
      allowed = await consumeShareToken(token);
      error = 'Invalid or already used link';
    }
  } catch (cause) {
    console.error('Error checking credentials:', cause);
    return NextResponse.json({ success: false, error: 'Failed to sign in' }, { status: 500 });
  }

  if (!allowed) {
    return NextResponse.json({ success: false, error }, { status: 401 });
  }

  const response = NextResponse.json({ success: true });
  response.cookies.set(SESSION_COOKIE, await sessionTokenFor(sitePassword), {
    httpOnly: true,
    secure: process.env.NODE_ENV === 'production',
    sameSite: 'lax',
    path: '/',
    maxAge: SESSION_MAX_AGE_SECONDS,
  });
  return response;
}
