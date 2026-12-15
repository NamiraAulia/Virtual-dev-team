import { useState, useCallback } from "react";

/**
 * State hook backed by localStorage with safe fallback when storage is unavailable.
 */
export function usePersistentState(
  storageKey: string,
  defaultValue: string | null = null,
): [string | null, (next: string | null) => void] {
  const [value, setValueState] = useState<string | null>(() => {
    try {
      return localStorage.getItem(storageKey) || defaultValue;
    } catch {
      return defaultValue;
    }
  });

  const setValue = useCallback(
    (next: string | null) => {
      setValueState(next);
      try {
        if (next) {
          localStorage.setItem(storageKey, next);
        } else {
          localStorage.removeItem(storageKey);
        }
      } catch {
        // Ignore storage errors (e.g. private browsing / quota exceeded)
      }
    },
    [storageKey],
  );

  return [value, setValue];
}
