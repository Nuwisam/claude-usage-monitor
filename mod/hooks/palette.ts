// The designer's colours (mock-up "Specyfikacja"), one set per editor theme. A mod
// cannot learn the editor's theme, so the person picks it in the `appearance` option.

export type Palette = {
  /** Bar fill and the reset clock. */
  accent: string
  /** Bar track. */
  track: string
  /** The session label and a number at or past 100%. */
  strong: string
  /** The clock of a state with no numbers. */
  muted: string
}

export const PALETTES: Record<'dark' | 'light', Palette> = {
  dark: { accent: '#D97757', track: '#322F2B', strong: '#F0AB90', muted: '#7A746A' },
  light: { accent: '#D97757', track: '#D6D2C6', strong: '#8A4A33', muted: '#7A746A' },
}

export const paletteOf = (appearance: unknown): Palette =>
  appearance === 'light' ? PALETTES.light : PALETTES.dark

/** The bar's height in rows, where a surface draws part of a row: about the mock-up's 6 px. */
export const BAR_THICKNESS = 0.35

export const clockSvg = (color: string): string =>
  '<svg xmlns="http://www.w3.org/2000/svg" width="11" height="11" viewBox="0 0 11 11">' +
  `<circle cx="5.5" cy="5.5" r="4.6" fill="none" stroke="${color}" stroke-width="1.2"/>` +
  `<path d="M5.5 3v2.7l1.8 1.1" fill="none" stroke="${color}" stroke-width="1.2" stroke-linecap="round"/>` +
  '</svg>'