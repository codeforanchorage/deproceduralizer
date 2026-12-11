import { describe, expect, it } from 'vitest';
import {
  isCorrectPassword,
  isPublicRequest,
  isValidSession,
  sessionTokenFor,
} from './session';

describe('session cookie', () => {
  it('accepts the token made from the current password', async () => {
    const token = await sessionTokenFor('hunter2');
    expect(await isValidSession(token, 'hunter2')).toBe(true);
  });

  it('rejects a token made from another password', async () => {
    const token = await sessionTokenFor('old-password');
    expect(await isValidSession(token, 'new-password')).toBe(false);
  });

  it('rejects a missing or made-up cookie', async () => {
    expect(await isValidSession(undefined, 'hunter2')).toBe(false);
    expect(await isValidSession('true', 'hunter2')).toBe(false);
  });

  it('stays closed when no password is configured', async () => {
    expect(await isValidSession(await sessionTokenFor('hunter2'), undefined)).toBe(false);
    expect(await isValidSession('anything', '')).toBe(false);
  });

  it('does not put the password in the cookie', async () => {
    expect(await sessionTokenFor('hunter2')).not.toContain('hunter2');
  });
});

describe('password check', () => {
  it('matches only the exact password', async () => {
    expect(await isCorrectPassword('hunter2', 'hunter2')).toBe(true);
    expect(await isCorrectPassword('hunter', 'hunter2')).toBe(false);
    expect(await isCorrectPassword('HUNTER2', 'hunter2')).toBe(false);
  });
});

describe('requests open to visitors without a session', () => {
  it('allows reading the login page and posting to the login endpoint', () => {
    expect(isPublicRequest('GET', '/auth')).toBe(true);
    expect(isPublicRequest('HEAD', '/auth')).toBe(true);
    expect(isPublicRequest('POST', '/auth/session')).toBe(true);
  });

  it('refuses a POST to the login page, which is how a server action would arrive', () => {
    expect(isPublicRequest('POST', '/auth')).toBe(false);
  });

  it('refuses everything else', () => {
    expect(isPublicRequest('GET', '/')).toBe(false);
    expect(isPublicRequest('GET', '/ak/browse')).toBe(false);
    expect(isPublicRequest('POST', '/ak/browse')).toBe(false);
    expect(isPublicRequest('GET', '/auth/session')).toBe(false);
    expect(isPublicRequest('GET', '/auth/other')).toBe(false);
    expect(isPublicRequest('GET', '/authentic')).toBe(false);
  });
});
