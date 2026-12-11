'use server';
import 'server-only';
import { db } from '@deproceduralizer/database';
import { shareTokens } from '@deproceduralizer/database/schema';
import { randomBytes } from 'crypto';

/**
 * Generates a new one-time share token.
 *
 * Creates a cryptographically random 64-character hex token and stores it
 * in the database for later validation.
 *
 * @returns Success result with token, or error message
 */
export async function generateShareToken() {
  try {
    // Generate cryptographically random 64-character hex string
    const token = randomBytes(32).toString('hex');

    await db.insert(shareTokens).values({
      token,
      used: false,
    });

    return { success: true, token };
  } catch (error) {
    console.error('Error generating share token:', error);
    return { success: false, error: 'Failed to generate share link' };
  }
}
