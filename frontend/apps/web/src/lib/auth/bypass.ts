/**
 * Whether the password gate is switched off for this build.
 *
 * True in local development and in Vercel preview builds. Both values are
 * inlined at build time, so a production build can never take this path.
 * Shared by the proxy (server) and AuthGuard (browser) so the two always agree.
 */
export function isAuthBypassedByEnvironment(): boolean {
  if (process.env.NODE_ENV === 'development') return true;
  if (process.env.NEXT_PUBLIC_VERCEL_ENV === 'preview') return true;
  return false;
}
