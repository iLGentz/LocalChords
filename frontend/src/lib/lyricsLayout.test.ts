import { describe, expect, it } from "vitest";

import {
  clampFont,
  clampHeight,
  clampLayout,
  DEFAULT_LYRICS_LAYOUT,
  heightForKey,
  LYRICS_FONT,
  LYRICS_HEIGHT,
} from "@/lib/lyricsLayout";

describe("limiti della finestra del testo", () => {
  it("i predefiniti riproducono l'aspetto originale", () => {
    expect(DEFAULT_LYRICS_LAYOUT).toEqual({ fontPx: 16, heightPx: 448 });
  });

  it("limita la dimensione del font tra min e max", () => {
    expect(clampFont(LYRICS_FONT.min - 1)).toBe(12);
    expect(clampFont(LYRICS_FONT.max + 10)).toBe(32);
    expect(clampFont(12)).toBe(12);
    expect(clampFont(32)).toBe(32);
    expect(clampFont(18.6)).toBe(19);
    expect(clampFont(Number.NaN)).toBe(LYRICS_FONT.default);
  });

  it("limita l'altezza del pannello tra min e max", () => {
    expect(clampHeight(0)).toBe(192);
    expect(clampHeight(-500)).toBe(192);
    expect(clampHeight(5000)).toBe(1200);
    expect(clampHeight(LYRICS_HEIGHT.min)).toBe(192);
    expect(clampHeight(LYRICS_HEIGHT.max)).toBe(1200);
    expect(clampHeight(Number.POSITIVE_INFINITY)).toBe(LYRICS_HEIGHT.default);
  });

  it("completa e corregge una preferenza parziale o fuori dai limiti", () => {
    expect(clampLayout({})).toEqual(DEFAULT_LYRICS_LAYOUT);
    expect(clampLayout({ fontPx: 99, heightPx: 10 })).toEqual({ fontPx: 32, heightPx: 192 });
  });

  it("maniglia da tastiera: passi e limiti", () => {
    expect(heightForKey(448, "ArrowDown")).toBe(464);
    expect(heightForKey(448, "ArrowUp")).toBe(432);
    expect(heightForKey(448, "ArrowDown", true)).toBe(544);
    expect(heightForKey(448, "PageUp")).toBe(352);
    expect(heightForKey(200, "ArrowUp", true)).toBe(192);
    expect(heightForKey(1190, "PageDown")).toBe(1200);
    expect(heightForKey(448, "Home")).toBe(192);
    expect(heightForKey(448, "End")).toBe(1200);
    expect(heightForKey(448, "Enter")).toBeNull();
  });
});
