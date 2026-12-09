import { describe, expect, test } from 'claude-code/testing'

import { ago, caption, countdown, pct, statusText } from '../hooks/format'
import type { Row } from '../types'
import { DAY, HOUR, MIN, NOW } from './fixtures'

const row = (over: Partial<Row> = {}): Row => ({
  key: 'weekly_all||',
  kind: 'weekly_all',
  label: 'Week',
  isSession: false,
  percent: 16,
  resetsAt: NOW + 4 * DAY + 18 * HOUR,
  readAt: NOW - 3 * MIN,
  isCovered: true,
  ...over,
})

describe('time', () => {
  test('countdown has no seconds', () => {
    expect([countdown(2 * 86400 + 4 * 3600 + 59), countdown(3 * 3600 + 5 * 60), countdown(12 * 60 + 40), countdown(59)]).toEqual([
      '2 d 4 h',
      '3 h 05 min',
      '12 min',
      '<1 min',
    ])
  })

  test('ago, and a time ahead of now', () => {
    expect([ago(NOW - 30_000, NOW), ago(NOW - 5 * MIN, NOW), ago(NOW - 85 * MIN, NOW), ago(NOW - 76 * HOUR, NOW), ago(NOW + MIN, NOW)]).toEqual([
      '<1 min ago',
      '5 min ago',
      '1 h 25 min ago',
      '3 d 4 h ago',
      '<1 min ago',
    ])
  })

  test('percent as the panel writes it', () => {
    expect([pct(31), pct(30.5), pct(101)]).toEqual(['31', '30.5', '101'])
  })
})

describe('the reset caption', () => {
  test('a boundary ahead', () => {
    expect(caption(row(), NOW)).toBe('reset in 4 d 18 h')
  })

  test('a boundary passed after the reading: the number is from before it', () => {
    expect(caption(row({ resetsAt: NOW - MIN, readAt: NOW - 3 * MIN }), NOW)).toBe('reset has passed')
  })

  test('a boundary passed, but not measured since by the dump', () => {
    expect(caption(row({ resetsAt: NOW - 10 * MIN, readAt: NOW - 2 * MIN, isCovered: false }), NOW)).toBe('reset has passed')
  })

  test('a boundary the dump measured past: the next one is not known', () => {
    expect(caption(row({ resetsAt: NOW - 10 * MIN, readAt: NOW - 2 * MIN }), NOW)).toBe('reset time unknown')
  })

  test('no boundary at 0% is a window not started; otherwise unknown', () => {
    expect(caption(row({ resetsAt: null, percent: 0 }), NOW)).toBe('window has not started')
    expect(caption(row({ resetsAt: null }), NOW)).toBe('reset time unknown')
  })

  test('a passed boundary of a reading with no known time has passed', () => {
    expect(caption(row({ resetsAt: NOW - MIN, readAt: null, isCovered: false }), NOW)).toBe('reset has passed')
  })

  test('the boundary is judged on whole rounded seconds', () => {
    expect(caption(row({ resetsAt: NOW + 400, readAt: NOW - MIN }), NOW)).toBe('reset has passed')
    expect(caption(row({ resetsAt: NOW + 600 }), NOW)).toBe('reset in <1 min')
  })
})

describe('the status line', () => {
  const three = [
    row({ kind: 'session', label: 'Session (5 h)', isSession: true, percent: 85, resetsAt: NOW + 100 * MIN }),
    row(),
    row({ label: 'Fable', percent: 18 }),
  ]

  test('everything fits', () => {
    expect(statusText(three, NOW, 200)).toBe('Session (5 h) 85% · reset in 1 h 40 min · Week 16% · Fable 18% · 3 min ago')
  })

  test('short of room the reset goes first, then windows as +N; the age stays', () => {
    expect(statusText(three, NOW, 60)).toBe('Session (5 h) 85% · Week 16% · Fable 18% · 3 min ago')
    expect(statusText(three, NOW, 50)).toBe('Session (5 h) 85% · Week 16% · +1 · 3 min ago')
    expect(statusText(three, NOW, 5)).toBe('Session (5 h) 85% · +2 · 3 min ago')
  })

  test('a reading with no known time ends in age unknown', () => {
    expect(statusText([row({ readAt: null })], NOW, 200)).toBe('Week 16% · reset in 4 d 18 h · age unknown')
  })

  test('a window with no number says unknown; the age is the oldest reading', () => {
    const rows = [row({ percent: null, readAt: NOW - HOUR }), row({ label: 'Fable', percent: 100 })]

    expect(statusText(rows, NOW, 200)).toBe('Week unknown · Fable 100% · reset in 4 d 18 h · 1 h 00 min ago')
  })
})
