const FAVORITES_KEY = "reclaimed-signal:favorites";
const RECENT_KEY = "reclaimed-signal:recent";

function readIds(key: string): string[] {
  if (typeof window === "undefined") return [];
  try {
    const raw = window.localStorage.getItem(key);
    if (!raw) return [];
    const parsed: unknown = JSON.parse(raw);
    if (!Array.isArray(parsed)) return [];
    return parsed.filter((value): value is string => typeof value === "string").slice(0, 50);
  } catch {
    return [];
  }
}

function writeIds(key: string, ids: string[]): void {
  if (typeof window === "undefined") return;
  try {
    window.localStorage.setItem(key, JSON.stringify(ids));
  } catch {
    // A full or blocked local storage must not stop playback.
  }
}

export function readFavoriteIds(): string[] {
  return readIds(FAVORITES_KEY);
}

export function toggleFavoriteId(trackId: string): string[] {
  const existing = readIds(FAVORITES_KEY);
  const next = existing.includes(trackId)
    ? existing.filter((value) => value !== trackId)
    : [trackId, ...existing];
  writeIds(FAVORITES_KEY, next);
  return next;
}

export function readRecentTrackIds(): string[] {
  return readIds(RECENT_KEY);
}

export function rememberTrack(trackId: string): void {
  const existing = readIds(RECENT_KEY);
  if (existing[0] === trackId) return;
  writeIds(RECENT_KEY, [trackId, ...existing.filter((value) => value !== trackId)].slice(0, 8));
}
