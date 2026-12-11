'use client';

import { useCallback, useSyncExternalStore } from 'react';
import {
  DEFAULT_JURISDICTION,
  JURISDICTION_STORAGE_KEY,
  VALID_JURISDICTIONS,
  type JurisdictionCode,
} from '@/types/state';

/** Fired in this tab when the saved jurisdiction changes ('storage' only fires in other tabs). */
const CHANGE_EVENT = 'saved-jurisdiction-change';

function subscribe(onChange: () => void): () => void {
  window.addEventListener('storage', onChange);
  window.addEventListener(CHANGE_EVENT, onChange);
  return () => {
    window.removeEventListener('storage', onChange);
    window.removeEventListener(CHANGE_EVENT, onChange);
  };
}

function readSaved(): JurisdictionCode {
  const saved = localStorage.getItem(JURISDICTION_STORAGE_KEY);
  return VALID_JURISDICTIONS.find((code) => code === saved) ?? DEFAULT_JURISDICTION;
}

/**
 * The jurisdiction the visitor last worked in, for pages whose URL names none
 * (/onboarding). The server render uses DEFAULT_JURISDICTION.
 */
export function useSavedJurisdiction(): [JurisdictionCode, (code: JurisdictionCode) => void] {
  const jurisdiction = useSyncExternalStore(subscribe, readSaved, () => DEFAULT_JURISDICTION);

  const save = useCallback((code: JurisdictionCode) => {
    localStorage.setItem(JURISDICTION_STORAGE_KEY, code);
    window.dispatchEvent(new Event(CHANGE_EVENT));
  }, []);

  return [jurisdiction, save];
}
