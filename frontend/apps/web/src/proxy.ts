import { NextResponse } from 'next/server';
import type { NextRequest } from 'next/server';
import { isAuthBypassedByEnvironment } from '@/lib/auth/bypass';
import {
  LOGIN_PAGE_PATH,
  SESSION_COOKIE,
  isPublicRequest,
  isValidSession,
} from '@/lib/auth/session';

/**
 * Enforces the site password on the server.
 *
 * Every page, data request and server action passes through here. A visitor
 * without a valid session cookie can reach only the login page and the login
 * endpoint: page requests are sent to the login page, anything else gets 401.
 */
export async function proxy(request: NextRequest) {
  if (isAuthBypassedByEnvironment()) return NextResponse.next();

  const { pathname } = request.nextUrl;
  if (isPublicRequest(request.method, pathname)) return NextResponse.next();

  const cookie = request.cookies.get(SESSION_COOKIE)?.value;
  if (await isValidSession(cookie, process.env.SITE_PASSWORD)) return NextResponse.next();

  if (request.method === 'GET' || request.method === 'HEAD') {
    return NextResponse.redirect(new URL(LOGIN_PAGE_PATH, request.url));
  }
  return NextResponse.json({ error: 'Authentication required' }, { status: 401 });
}

export const config = {
  // Everything except build assets, the site icon and the link-preview image,
  // which hold no data.
  matcher: ['/((?!_next/static|_next/image|icon.svg|favicon.ico|opengraph-image).*)'],
};
