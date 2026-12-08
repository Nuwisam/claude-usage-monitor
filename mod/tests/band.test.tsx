import { expect, mock, test } from 'claude-code/testing'
import type { On } from 'claude-code'

import { MIN, NOW, OTHER, config, record, session, weekAll, weekModel } from './fixtures'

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

  const write = (path: string, text: string) => disk.set(path, { text, mtimeMs: (disk.get(path)?.mtimeMs ?? NOW) + 1 })

  return { clock, lines, reads, write, disk }
}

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
  await $.session.start({ cwd: '/', surface: 'vscode', isInteractive: true })
  await w.clock.advance(5 * 30_000)

  expect(w.lines).toHaveLength(0)
  expect(w.reads).toHaveLength(0)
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
