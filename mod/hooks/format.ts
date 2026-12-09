// Words and numbers, after panel/panel/fmt.py and view.py's reset_note, without
// seconds: the band moves every 30 s, so a seconds figure would stand still.

import type { Row } from '../types'

const p2 = (n: number): string => String(n).padStart(2, '0')

/** Seconds from `now` to `at`, rounded as the panel rounds (view.py, reset_note). */
const secondsTo = (at: number, now: number): number => Math.round((at - now) / 1000)

/** "2 d 4 h" / "3 h 05 min" / "12 min" / "<1 min". */
export function countdown(seconds: number): string {
  const d = Math.floor(seconds / 86400)
  const h = Math.floor((seconds % 86400) / 3600)
  const m = Math.floor((seconds % 3600) / 60)

  if (d > 0) {
    return `${d} d ${h} h`
  }

  if (h > 0) {
    return `${h} h ${p2(m)} min`
  }

  return m > 0 ? `${m} min` : '<1 min'
}

/** "<1 min ago" / "5 min ago" / "1 h 25 min ago" / "3 d 4 h ago"; a time ahead of now is "<1 min ago". */
export function ago(at: number, now: number): string {
  const m = Math.floor(Math.max(0, secondsTo(now, at)) / 60)

  if (m < 1) {
    return '<1 min ago'
  }

  if (m < 60) {
    return `${m} min ago`
  }

  const h = Math.floor(m / 60)

  return h < 24 ? `${h} h ${p2(m % 60)} min ago` : `${Math.floor(h / 24)} d ${h % 24} h ago`
}

/** 31 -> "31", 30.5 -> "30.5" (fmt.py, pct). */
export const pct = (v: number): string => (Number.isInteger(v) ? String(v) : v.toFixed(1))

/**
 * The caption beside a window (view.py, reset_note, without the day stamp).
 *
 * A boundary that passed after the number was measured is `reset has passed`: the number
 * is from before the reset. One the dump measured after the boundary is `reset time
 * unknown`: the number is already past the reset, and the next boundary is not known yet.
 */
export function caption(row: Row, now: number): string {
  if (row.resetsAt === null) {
    return row.percent === 0 ? 'window has not started' : 'reset time unknown'
  }

  const seconds = secondsTo(row.resetsAt, now)

  if (seconds > 0) {
    return `reset in ${countdown(seconds)}`
  }

  return row.isCovered && row.readAt !== null && row.readAt >= row.resetsAt ? 'reset time unknown' : 'reset has passed'
}

/** The oldest reading among the rows, the one age the line shows; null when one is unknown. */
export function oldestOf(rows: readonly Row[]): number | null {
  const times = rows.map(row => row.readAt)

  return times.some(at => at === null) ? null : Math.min(...(times as number[]))
}

/** The age the status line ends with. */
export function ageOf(rows: readonly Row[], now: number): string {
  const oldest = oldestOf(rows)

  return oldest === null ? 'age unknown' : ago(oldest, now)
}

export const WAITING = 'waiting for the first limits reading'
export const OTHER_ACCOUNT = 'no reading for this account yet'

/**
 * The status line. Short of `budget` characters it drops the reset caption first, then
 * windows from the end as "+N" (one always stays); the age always stays, since it says
 * what the numbers are worth (AGENTS.md rule 4).
 */
export function statusText(rows: readonly Row[], now: number, budget: number): string {
  const tokens = rows.map(row => `${row.label} ${row.percent === null ? 'unknown' : `${pct(row.percent)}%`}`)
  const age = ageOf(rows, now)
  const ahead = rows
    .map((row, index) => ({ row, index }))
    .filter(({ row }) => row.percent !== null && row.resetsAt !== null && secondsTo(row.resetsAt, now) > 0)
  const top = ahead.reduce<(typeof ahead)[number] | undefined>(
    (best, one) => (best === undefined || (one.row.percent ?? 0) > (best.row.percent ?? 0) ? one : best),
    undefined,
  )
  const reset = top === undefined ? null : { index: top.index, text: caption(top.row, now) }

  const build = (count: number, withReset: boolean): string => {
    const parts: string[] = []

    tokens.slice(0, count).forEach((token, index) => {
      parts.push(token)

      if (withReset && reset !== null && reset.index === index) {
        parts.push(reset.text)
      }
    })

    if (count < tokens.length) {
      parts.push(`+${tokens.length - count}`)
    }

    parts.push(age)

    return parts.join(' · ')
  }

  const whole = build(tokens.length, true)

  if (whole.length <= budget) {
    return whole
  }

  for (let count = tokens.length; count >= 1; count -= 1) {
    const line = build(count, false)

    if (line.length <= budget || count === 1) {
      return line
    }
  }

  return whole
}
