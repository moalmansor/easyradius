/** Small choices kept in this browser. Storage can be blocked, and then the defaults are used. */
export function remembered(key: string): string | null {
  try {
    return localStorage.getItem(key);
  } catch {
    return null;
  }
}

export function remember(key: string, value: string) {
  try {
    localStorage.setItem(key, value);
  } catch {
    // The choice is then valid until the page is closed.
  }
}
