import { describe, expect, mock, test } from 'claude-code/testing'
import type { On, UsageUnit } from 'claude-code'

import { DAY, HOUR, MIN, NOW, OTHER, config, iso, record, session, weekAll, weekModel } from './fixtures'

const LOCAL = 'C:/local'
const HOME = 'C:/home'
const LOG = `${LOCAL}/claude-usage-monitor/usage-samples.jsonl`
const CONFIG = `${HOME}/.claude.json`

const BAND = {
  plugin: 'usage-limits',
  component: 'AbovePrompt',
  props: {
    hasSurvey: false,
    isCollapsed: false,
    isWorking: false,
    maxRows: 12,
    bodyColumns: 70,
    scroll: { offset: 0, bodyRows: 12 },
    view: {},
  },
} as const

const SURFACES = ['terminal', 'desktop', 'vscode', 'mobile'] as const

type Disk = Map<string, { text: string; mtimeMs: number }>

/** The engine hands hooks the host's spelling of a path (backslashes on Windows). */
const slash = (path: string): string => path.replace(/\\/g, '/')

/**
 * The engine beneath the plugin: a disk in memory, the environment, a clock, and the
 * status line recorded. Every call the mod makes is answered here, so a hook the
 * test forgot fails loudly instead of vanishing into the tick's catch.
 */
function world(on: On, files: Record<string, string>, env: Record<string, string> = {}) {
  const disk: Disk = new Map(Object.entries(files).map(([path, text]) => [path, { text, mtimeMs: NOW - MIN }]))
  const lines: (string | undefined)[] = []
  const reads: string[] = []

  mock.env(on, { LOCALAPPDATA: LOCAL, USERPROFILE: HOME, ...env })
  const clock = mock.clock(on, { now: NOW })

  on('fs.stat', (_, e) => {
    const file = disk.get(slash(e.path))

    if (file === undefined) {
      throw new Error(`${e.path} failed: ENOENT`)
    }

    return { value: { kind: 'file', size: file.text.length, mtimeMs: file.mtimeMs, isLink: false, version: 1 } }
  })
  on('fs.read', (_, e) => {
    const file = disk.get(slash(e.path))

    if (file === undefined) {
      throw new Error(`${e.path} failed: ENOENT`)
    }

    reads.push(slash(e.path))
    const start = e.offset ?? 0

    return { value: file.text.slice(start, e.length === undefined ? undefined : start + e.length) }
  })
  on('ui.status', (_, e) => {
    lines.push(e.text)

    return { value: undefined }
  })
  on('session.start', (_, e) => ({ cwd: e.cwd }))

  // The engine's own reading: what the last API response of the session reported.
  const engine: { windows: EngineWindow[] } = { windows: [] }
  on('session.usage', () => ({ value: { startedAt: NOW, context: { window: 200_000 }, rateLimits: engine.windows } }))
  on('session.measure', (_, e) => ({ changed: e.changed }))

  const write = (path: string, text: string) => disk.set(path, { text, mtimeMs: (disk.get(path)?.mtimeMs ?? NOW) + 1 })

  return { clock, lines, reads, write, disk, engine }
}

type EngineWindow = { kind: string; percentUsed: number; resetsAt?: string }

/** A turn's measurement, as the engine raises it after an API response (or without one). */
const measure = (windows: EngineWindow[], changed: UsageUnit[]) => ({
  context: { window: 200_000 },
  rateLimits: windows,
  changed,
})

const log = (...lines: string[]) => `${lines.join('\n')}\n`

/** The widths of the bars' accent fills, in drawing order. */
async function fills(ui: { findAll: (q: { type: string }) => Promise<{ props: Record<string, unknown> }[]> }) {
  const boxes = await ui.findAll({ type: 'Box' })

  return boxes.filter(box => box.props.backgroundColor === '#D97757').map(box => box.props.width)
}

test('the week and a model window, on every surface', async ($, on) => {
  const w = world(on, { [CONFIG]: config(), [LOG]: log(record()) })
  await $.session.start({ cwd: '/', surface: 'vscode', isInteractive: true })

  expect(w.lines.at(-1)).toBe('Week 16% · Fable 20% · reset in 4 d 0 h · 2 min ago')

  for (const surface of SURFACES) {
    const ui = await $.ui.mount({ ...BAND, surface })

    expect((await ui.find({ type: 'Text', text: 'Week' }))?.props.dimColor).toBe(true)
    expect((await ui.find({ type: 'Text', text: '16%' }))?.props.weight).toBe('bold')
    expect(await ui.find({ type: 'Text', text: 'Fable' })).toBeDefined()
    expect(await ui.find({ type: 'Text', text: /ago/ })).toBeUndefined()
    expect((await ui.findAll({ type: 'Svg' })).length > 0).toBe(surface !== 'terminal')
    expect(await fills(ui)).toEqual(['16%', '20%'])
    await ui.unmount()
  }
})

test('the session label and a full window take the strong colour', async ($, on) => {
  const w = world(on, { [CONFIG]: config(), [LOG]: log(record({ limits: [session(40), weekAll(100)] })) })
  await $.session.start({ cwd: '/', surface: 'vscode', isInteractive: true })
  const ui = await $.ui.mount({ ...BAND, surface: 'vscode' })

  expect((await ui.find({ type: 'Text', text: 'Session (5 h)' }))?.props.color).toBe('#F0AB90')
  expect((await ui.find({ type: 'Text', text: '100%' }))?.props.color).toBe('#F0AB90')
  expect(w.lines.at(-1)).toBe('Session (5 h) 40% · Week 100% · reset in 4 d 0 h · 5 min ago')
  await ui.unmount()
})

test('the light appearance', { options: { appearance: 'light' } }, async ($, on) => {
  world(on, { [CONFIG]: config(), [LOG]: log(record({ limits: [session(40)] })) })
  await $.session.start({ cwd: '/', surface: 'vscode', isInteractive: true })
  const ui = await $.ui.mount({ ...BAND, surface: 'vscode' })

  expect((await ui.find({ type: 'Text', text: 'Session (5 h)' }))?.props.color).toBe('#8A4A33')
  await ui.unmount()
})

test('an appearance outside the list draws dark', { options: { appearance: 'sepia' } }, async ($, on) => {
  world(on, { [CONFIG]: config(), [LOG]: log(record({ limits: [session(40)] })) })
  await $.session.start({ cwd: '/', surface: 'vscode', isInteractive: true })
  const ui = await $.ui.mount({ ...BAND, surface: 'vscode' })

  expect((await ui.find({ type: 'Text', text: 'Session (5 h)' }))?.props.color).toBe('#F0AB90')
  await ui.unmount()
})

test('no log: waiting, and never a 0%', async ($, on) => {
  const w = world(on, { [CONFIG]: config() })
  await $.session.start({ cwd: '/', surface: 'vscode', isInteractive: true })

  expect(w.lines.at(-1)).toBe('waiting for the first limits reading')

  for (const surface of SURFACES) {
    const ui = await $.ui.mount({ ...BAND, surface })

    expect(await ui.find({ type: 'Text', text: 'waiting for the first limits reading' })).toBeDefined()
    expect(await ui.find({ type: 'Text', text: /%/ })).toBeUndefined()
    await ui.unmount()
  }
})

test('only another account in the log', async ($, on) => {
  const w = world(on, { [CONFIG]: config(), [LOG]: log(record({ pair: OTHER })) })
  await $.session.start({ cwd: '/', surface: 'vscode', isInteractive: true })

  expect(w.lines.at(-1)).toBe('no reading for this account yet')
})

test('a window with no number shows unknown and no bar', async ($, on) => {
  world(on, { [CONFIG]: config(), [LOG]: log(record({ limits: [weekAll(null)] })) })
  await $.session.start({ cwd: '/', surface: 'vscode', isInteractive: true })
  const ui = await $.ui.mount({ ...BAND, surface: 'vscode' })

  expect(await ui.find({ type: 'Text', text: 'unknown' })).toBeDefined()
  expect(await fills(ui)).toEqual([])
  await ui.unmount()
})

test('a tick re-reads only a log that changed, and keeps a record through skip lines', async ($, on) => {
  const w = world(on, { [CONFIG]: config(), [LOG]: log(record()) })
  await $.session.start({ cwd: '/', surface: 'vscode', isInteractive: true })
  const reads = w.reads.length

  await w.clock.advance(30_000)
  expect(w.reads.length).toBe(reads)

  w.write(LOG, log(record(), JSON.stringify({ skip: 'cache-expired', t: NOW / 1000 })))
  await w.clock.advance(30_000)
  expect(w.lines.at(-1)).toMatch(/^Week 16%/)

  w.write(LOG, log(record({ limits: [weekAll(21), weekModel('Fable', 25)] })))
  await w.clock.advance(30_000)
  expect(w.lines.at(-1)).toMatch(/^Week 21%/)
})

test('a switch of account drops the old record', async ($, on) => {
  const w = world(on, { [CONFIG]: config(), [LOG]: log(record({ pair: OTHER, limits: [weekAll(70)] }), record()) })
  await $.session.start({ cwd: '/', surface: 'vscode', isInteractive: true })
  expect(w.lines.at(-1)).toMatch(/^Week 16%/)

  w.write(CONFIG, config(OTHER))
  await w.clock.advance(30_000)
  expect(w.lines.at(-1)).toMatch(/^Week 70%/)
})

test('an unreadable config keeps the last good account', async ($, on) => {
  const w = world(on, { [CONFIG]: config(), [LOG]: log(record()) })
  await $.session.start({ cwd: '/', surface: 'vscode', isInteractive: true })

  w.write(CONFIG, '{"oauthAccount": {')
  await w.clock.advance(30_000)
  expect(w.lines.at(-1)).toMatch(/^Week 16%/)
})

test('the clock starts once, and never in the probe child', async ($, on) => {
  const w = world(on, { [CONFIG]: config(), [LOG]: log(record()) }, { CUM_PROBE_CHILD: '1' })
  w.engine.windows = [{ kind: 'seven_day', percentUsed: 27 }]
  await $.session.start({ cwd: '/', surface: 'vscode', isInteractive: true })
  await $.session.measure(measure(w.engine.windows, ['rateLimits', 'cost']))
  await w.clock.advance(5 * 30_000)

  expect(w.lines).toHaveLength(0)
  expect(w.reads).toHaveLength(0)
})

describe('standalone, with no probe on the machine', () => {
  const SESSION_AND_WEEK: EngineWindow[] = [
    { kind: 'seven_day', percentUsed: 27, resetsAt: iso(4 * DAY) },
    { kind: 'five_hour', percentUsed: 42, resetsAt: iso(2 * HOUR) },
  ]

  test("the engine's windows, dated by the turn that brought them, and no file read", async ($, on) => {
    const w = world(on, { [CONFIG]: config() })
    w.engine.windows = SESSION_AND_WEEK
    await $.session.start({ cwd: '/', surface: 'vscode', isInteractive: true })

    // Found at start: the numbers are known, when they were taken is not.
    expect(w.lines.at(-1)).toBe('Session (5 h) 42% · reset in 2 h 00 min · Week 27% · age unknown')

    await $.session.measure(measure(SESSION_AND_WEEK, ['context', 'rateLimits', 'cost']))
    expect(w.lines.at(-1)).toBe('Session (5 h) 42% · reset in 2 h 00 min · Week 27% · <1 min ago')

    await w.clock.advance(5 * MIN)
    expect(w.lines.at(-1)).toMatch(/ · 5 min ago$/)
    expect(w.reads).toHaveLength(0)

    for (const surface of SURFACES) {
      const ui = await $.ui.mount({ ...BAND, surface })

      expect((await ui.find({ type: 'Text', text: 'Session (5 h)' }))?.props.color).toBe('#F0AB90')
      expect(await fills(ui)).toEqual(['42%', '27%'])
      await ui.unmount()
    }
  })

  test('a turn that moved only the context does not make the reading look new', async ($, on) => {
    const w = world(on, {})
    w.engine.windows = SESSION_AND_WEEK
    await $.session.start({ cwd: '/', surface: 'vscode', isInteractive: true })
    await $.session.measure(measure(SESSION_AND_WEEK, ['context']))

    expect(w.lines.at(-1)).toMatch(/ · age unknown$/)
  })

  test('before the first response: waiting, never a 0%', async ($, on) => {
    const w = world(on, {})
    await $.session.start({ cwd: '/', surface: 'vscode', isInteractive: true })

    expect(w.lines.at(-1)).toBe('waiting for the first limits reading')
  })

  test("a gateway's spend estimate is not a limit window here", async ($, on) => {
    const w = world(on, {})
    w.engine.windows = [{ kind: 'spend_limit', percentUsed: 80 }]
    await $.session.start({ cwd: '/', surface: 'vscode', isInteractive: true })

    expect(w.lines.at(-1)).toBe('waiting for the first limits reading')
  })
})

describe('with the probe and the engine both there', () => {
  test("the probe's record wins, however old: it has the model windows, and its age", async ($, on) => {
    const w = world(on, { [CONFIG]: config(), [LOG]: log(record({ capturedAgo: 3 * HOUR, freshAgo: 3 * HOUR })) })
    w.engine.windows = [{ kind: 'seven_day', percentUsed: 30 }]
    await $.session.start({ cwd: '/', surface: 'vscode', isInteractive: true })
    await $.session.measure(measure(w.engine.windows, ['rateLimits', 'cost']))

    expect(w.lines.at(-1)).toBe('Week 16% · Fable 20% · reset in 4 d 0 h · 3 h 00 min ago')
  })

  test("only another account's records: the engine speaks for this one", async ($, on) => {
    const w = world(on, { [CONFIG]: config(), [LOG]: log(record({ pair: OTHER, limits: [weekAll(70)] })) })
    w.engine.windows = [{ kind: 'seven_day', percentUsed: 30 }]
    await $.session.start({ cwd: '/', surface: 'vscode', isInteractive: true })

    expect(w.lines.at(-1)).toBe('Week 30% · age unknown')
  })
})

test('the age moves with the clock', async ($, on) => {
  const w = world(on, { [CONFIG]: config(), [LOG]: log(record()) })
  await $.session.start({ cwd: '/', surface: 'vscode', isInteractive: true })
  await w.clock.advance(10 * 30_000)

  expect(w.lines.at(-1)).toMatch(/ · 7 min ago$/)
})

test('a survey holds the band', async ($, on) => {
  world(on, { [CONFIG]: config(), [LOG]: log(record()) })
  on('ui.render', ($, e) => {
    const { Text } = $.ui.resolve(e)

    return <Text>survey</Text>
  })
  await $.session.start({ cwd: '/', surface: 'vscode', isInteractive: true })
  const ui = await $.ui.mount({ ...BAND, surface: 'vscode', props: { ...BAND.props, hasSurvey: true } })

  expect(await ui.find({ type: 'Text', text: '16%' })).toBeUndefined()
  await ui.unmount()
})
