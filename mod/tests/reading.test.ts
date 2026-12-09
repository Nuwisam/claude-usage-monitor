import { describe, expect, test } from 'claude-code/testing'

import { pairFromConfig, pickRecord, rowsOf, rowsOfEngine } from '../hooks/reading'
import type { ProbeRecord } from '../hooks/reading'
import { DAY, HOUR, ME, MIN, NOW, OTHER, config, record, session, skipLine, weekAll, weekModel } from './fixtures'

const parse = (line: string): ProbeRecord => JSON.parse(line) as ProbeRecord

describe('the account pair', () => {
  test('comes from oauthAccount', () => {
    expect(pairFromConfig(config())).toEqual(ME)
  })

  test('a missing organization is ""', () => {
    expect(pairFromConfig(config({ uuid: ME.uuid, org: null }))).toEqual({ uuid: ME.uuid, org: '' })
  })

  test('a file that does not parse, or has no account, gives none', () => {
    expect(pairFromConfig('{"oauthAccount": {"accountUuid": "x"')).toBeNull()
    expect(pairFromConfig('{"projects": {}}')).toBeNull()
  })
})

describe('picking the record', () => {
  test('a whole small file keeps its first line', () => {
    const tail = `${record()}\n`

    expect(pickRecord(tail, false, ME).record).not.toBeNull()
  })

  test('a cut tail drops its first line, even when it parses', () => {
    const tail = `${record()}\n${skipLine()}\n`

    expect(pickRecord(tail, true, ME).record).toBeNull()
  })

  test('a half-written last line and skip lines are passed over', () => {
    const tail = `${record({ limits: [weekAll(7)] })}\n${skipLine()}\n${record().slice(0, 50)}`
    const picked = pickRecord(tail, false, ME).record

    expect(picked === null ? null : rowsOf(picked)[0]?.percent).toBe(7)
  })

  test("the newest record of this account wins over a newer one of another", () => {
    const tail = [record({ limits: [weekAll(30)] }), record({ pair: OTHER, limits: [weekAll(90)] })].join('\n')
    const pick = pickRecord(tail, false, ME)

    expect(pick.record === null ? null : rowsOf(pick.record)[0]?.percent).toBe(30)
  })

  test('only another account: no record, and that is said', () => {
    const pick = pickRecord(record({ pair: OTHER }), false, ME)

    expect(pick.record).toBeNull()
    expect(pick.isOtherAccountSeen).toBe(true)
  })

  test('an organization logged as null matches one read as ""', () => {
    const pair = { uuid: ME.uuid, org: '' }

    expect(pickRecord(record({ pair: { uuid: ME.uuid, org: null } }), false, pair).record).not.toBeNull()
  })

  test('an empty tail gives nothing', () => {
    expect(pickRecord('', false, ME)).toEqual({ record: null, isOtherAccountSeen: false })
  })
})

describe('rows', () => {
  test('session first, then the week, then models as listed', () => {
    const rows = rowsOf(parse(record({ limits: [weekModel('Fable', 20), weekAll(16), session(85)] })))

    expect(rows.map(row => row.label)).toEqual(['Session (5 h)', 'Week', 'Fable'])
    expect(rows[0]?.isSession).toBe(true)
  })

  test('a window sanitize dropped from usage keeps its row and its raw values', () => {
    const raw = [session(62, -10 * MIN), weekAll(16)]
    const rows = rowsOf(parse(record({ limits: [weekAll(16)], raw })))

    expect(rows[0]?.label).toBe('Session (5 h)')
    expect(rows[0]?.percent).toBe(62)
    expect(rows[0]?.resetsAt).toBe(NOW - 10 * MIN)
  })

  test('a percent that is not a number is null, never 0', () => {
    expect(rowsOf(parse(record({ limits: [weekAll(null)] })))[0]?.percent).toBeNull()
  })

  test('an unknown kind keeps its own name; a scope that is not an object names no model', () => {
    const odd = { kind: 'monthly_pool', percent: 3, resets_at: null, scope: 'global' }
    const bare = { kind: 'weekly_scoped', percent: 4, resets_at: null, scope: 'global' }
    const rows = rowsOf(parse(record({ limits: [odd, bare] })))

    expect(rows.map(row => row.label)).toEqual(['monthly_pool', 'Week'])
  })

  test('a surface is named after the model', () => {
    expect(rowsOf(parse(record({ limits: [weekModel('Fable', 5, DAY, 'Code')] })))[0]?.label).toBe('Fable / Code')
  })

  test('a record from before usage_raw reads usage alone', () => {
    expect(rowsOf(parse(record({ limits: [weekAll(9)], raw: null }))).map(row => row.percent)).toEqual([9])
  })

  test('a covered window is dated by the dump, the rest by the cache', () => {
    const rows = rowsOf(
      parse(
        record({
          limits: [weekAll(16), weekModel('Fable', 20, DAY, 'Code'), weekModel('Opus', 3)],
          covered: ['limit:weekly_all:-', 'limit:weekly_scoped:Fable'],
          capturedAgo: 30 * MIN,
          freshAgo: 2 * MIN,
        }),
      ),
    )

    expect(rows.map(row => row.readAt)).toEqual([NOW - 2 * MIN, NOW - 2 * MIN, NOW - 30 * MIN])
    expect(rows.map(row => row.isCovered)).toEqual([true, true, false])
  })

  test('no fresh_at: nothing is covered', () => {
    const rows = rowsOf(parse(record({ freshAgo: null, capturedAgo: HOUR })))

    expect(rows.every(row => !row.isCovered && row.readAt === NOW - HOUR)).toBe(true)
  })
})

describe("the engine's windows", () => {
  test('session first, the week, then any other kind under its own name; no spend estimate', () => {
    const rows = rowsOfEngine(
      [
        { kind: 'spend_limit', percentUsed: 80 },
        { kind: 'seven_day_pool', percentUsed: 3 },
        { kind: 'seven_day', percentUsed: 27, resetsAt: '2026-12-11T12:00:00Z' },
        { kind: 'five_hour', percentUsed: 42 },
      ],
      NOW,
    )

    expect(rows.map(row => row.label)).toEqual(['Session (5 h)', 'Week', 'seven_day_pool'])
    expect(rows.map(row => row.isSession)).toEqual([true, false, false])
    expect(rows[1]?.resetsAt).toBe(Date.parse('2026-12-11T12:00:00Z'))
    expect(rows[0]?.resetsAt).toBeNull()
  })

  test('dated by the reading, or not at all; never covered', () => {
    const [known] = rowsOfEngine([{ kind: 'seven_day', percentUsed: 27 }], NOW - MIN)
    const [unknown] = rowsOfEngine([{ kind: 'seven_day', percentUsed: 27 }], null)

    expect([known?.readAt, unknown?.readAt]).toEqual([NOW - MIN, null])
    expect(known?.isCovered).toBe(false)
  })
})
