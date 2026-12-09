/** One limit window, ready to draw: every time is in epoch milliseconds. */
export type Row = {
  /** `kind` + model + surface: tells two windows of one record apart. */
  key: string
  kind: string
  label: string
  isSession: boolean
  /** The last measured percent; null when none was ever measured. */
  percent: number | null
  /** The window's boundary; null when the record does not say. */
  resetsAt: number | null
  /** When this window's number was measured; null when nobody knows (an engine reading found at start). */
  readAt: number | null
  /** Whether the stdout dump measured it (`measurement.fresh_covered`). */
  isCovered: boolean
}

/** What the band and the status line draw. `v` guards against a value an older build stored. */
export type View =
  | { v: 2; kind: 'rows'; rows: Row[] }
  | { v: 2; kind: 'waiting' }
  | { v: 2; kind: 'other-account' }

declare module 'claude-code' {
  interface PluginState {
    'usage-limits': {
      view: View
      /** The last tick, which moves every countdown and age. */
      nowAt: number
      /** When the engine last took a reading from an API response; 0 when not known. */
      engineAt: number
    }
  }
}
