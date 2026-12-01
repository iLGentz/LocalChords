/**
 * Dimensioni della finestra del testo (karaoke). Gli stessi limiti sono validati dal backend
 * (`DisplayPreferences` in app/preferences.py). I predefiniti riproducono l'aspetto originale:
 * parole a 16 px (text-base), accordi a 12 px (text-xs) e altezza massima di 448 px (28rem).
 */
export const LYRICS_FONT = { min: 12, max: 32, default: 16, step: 1, bigStep: 4 } as const;
export const LYRICS_HEIGHT = { min: 192, max: 1200, default: 448, step: 16, bigStep: 96 } as const;

/** Rapporto tra accordo e parola (12/16, come prima). */
export const CHORD_SCALE = 0.75;

export interface LyricsLayout {
  fontPx: number;
  heightPx: number;
}

export const DEFAULT_LYRICS_LAYOUT: LyricsLayout = {
  fontPx: LYRICS_FONT.default,
  heightPx: LYRICS_HEIGHT.default,
};

function clamp(value: number, min: number, max: number, fallback: number): number {
  if (!Number.isFinite(value)) return fallback;
  return Math.min(max, Math.max(min, Math.round(value)));
}

export function clampFont(px: number): number {
  return clamp(px, LYRICS_FONT.min, LYRICS_FONT.max, LYRICS_FONT.default);
}

export function clampHeight(px: number): number {
  return clamp(px, LYRICS_HEIGHT.min, LYRICS_HEIGHT.max, LYRICS_HEIGHT.default);
}

export function clampLayout(layout: Partial<LyricsLayout>): LyricsLayout {
  return {
    fontPx: clampFont(layout.fontPx ?? LYRICS_FONT.default),
    heightPx: clampHeight(layout.heightPx ?? LYRICS_HEIGHT.default),
  };
}

/**
 * Nuova altezza per un tasto sulla maniglia (pattern ARIA «window splitter»):
 * frecce ±16 px, PagSu/PagGiù ±96 px, Home/Fine al minimo/massimo. `null` = tasto non gestito.
 */
export function heightForKey(current: number, key: string, shift = false): number | null {
  const step = shift ? LYRICS_HEIGHT.bigStep : LYRICS_HEIGHT.step;
  switch (key) {
    case "ArrowDown":
      return clampHeight(current + step);
    case "ArrowUp":
      return clampHeight(current - step);
    case "PageDown":
      return clampHeight(current + LYRICS_HEIGHT.bigStep);
    case "PageUp":
      return clampHeight(current - LYRICS_HEIGHT.bigStep);
    case "Home":
      return LYRICS_HEIGHT.min;
    case "End":
      return LYRICS_HEIGHT.max;
    default:
      return null;
  }
}
