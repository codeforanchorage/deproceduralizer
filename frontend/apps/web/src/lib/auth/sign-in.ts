/**
 * Browser helper: asks the login endpoint for a session cookie.
 * Pass either the site password or a one-time share token.
 */
export async function signIn(
  credentials: { password: string } | { token: string }
): Promise<{ success: boolean; error?: string }> {
  const response = await fetch('/auth/session', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(credentials),
  });
  const result: unknown = await response.json().catch(() => null);
  if (typeof result === 'object' && result !== null && 'success' in result && result.success === true) {
    return { success: true };
  }
  const error =
    typeof result === 'object' && result !== null && 'error' in result && typeof result.error === 'string'
      ? result.error
      : 'Authentication failed';
  return { success: false, error };
}
