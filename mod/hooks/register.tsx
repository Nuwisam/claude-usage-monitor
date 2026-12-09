import { atom, read, update } from 'claude-code'
import type { EngineInterface, Register, RenderChildren, Timer } from 'claude-code'

import type { Row, View } from '../types'
import { OTHER_ACCOUNT, WAITING, caption, pct, statusText } from './format'
import { BAR_THICKNESS, clockSvg, paletteOf } from './palette'
import type { EngineWindow, Pair, ProbeRecord } from './reading'
import { pairFromConfig, pickRecord, rowsOf, rowsOfEngine } from './reading'

// Two modes, picked by what is on the machine. With the usage probe installed, an overlay
// over what it measured: the probe's local log and the logged-in account. Without it, the
// windows the engine took from this session's last API response. Either way nothing is
// sent anywhere (AGENTS.md rule 1), and every read is behind a catch: a failing overlay
// must never break the session it sits in.

const TICK_MS = 30_000
const TAIL = 64 * 1024
const DEEP_TAIL = 1024 * 1024
const WAITING_VIEW: View = { v: 2, kind: 'waiting' }

const view = atom({ plugin: 'usage-limits', key: 'view' } as const, WAITING_VIEW)
const nowAt = atom({ plugin: 'usage-limits', key: 'nowAt' } as const, 0)
const engineAt = atom({ plugin: 'usage-limits', key: 'engineAt' } as const, 0)

// Module state starts over at each reload, and session.start runs again then.
let timer: Timer | undefined
let appearance: unknown = 'dark'
/**
 * The status line's width is never told to a mod. The band's `bodyColumns` counts code-font
 * cells; the line is drawn in the narrower interface font, about 1.8 characters to a cell
 * on the VS Code tab (measured 2026-12-08), so 1.5 is kept as a margin, less the host's
 * "usage-limits plugin " prefix.
 */
const statusBudget = (columns: number): number => Math.floor(columns * 1.5) - 20
let budget = statusBudget(70)
let pair: Pair | null = null
let configPath: string | null = null
let configSeen: number | null = null
let logSeen: string | null = null
let record: ProbeRecord | null = null
let isOtherAccountSeen = false

type Found = { path: string; mtimeMs: number }

/** `.claude.json` where the probe looks for it (`_find`): the config dir, then home. */
async function configFile($: EngineInterface): Promise<Found | null> {
  const dirs = [await $.env.get('CLAUDE_CONFIG_DIR'), await $.env.get('USERPROFILE'), await $.env.get('HOME')]

  for (const dir of dirs) {
    if (!dir) {
      continue
    }

    const path = `${dir}/.claude.json`
    const stat = await $.fs.stat(path).catch(() => null)

    if (stat !== null && stat.kind === 'file') {
      return { path, mtimeMs: stat.mtimeMs }
    }
  }

  return null
}

/** The probe's log, in the probe's OUTDIR (usage-probe.py). */
async function logFile($: EngineInterface): Promise<string | null> {
  const local = await $.env.get('LOCALAPPDATA')

  if (local) {
    return `${local}/claude-usage-monitor/usage-samples.jsonl`
  }

  const home = await $.env.get('HOME')

  return home ? `${home}/.local/state/claude-usage-monitor/usage-samples.jsonl` : null
}

/** A read that fails keeps the last good pair, and is tried again next tick. */
async function refreshPair($: EngineInterface): Promise<void> {
  const found = await configFile($)

  if (found === null) {
    pair = null
    configPath = null
    configSeen = null

    return
  }

  if (found.path === configPath && found.mtimeMs === configSeen) {
    return
  }

  const source = await $.fs.read(found.path).catch(() => null)
  const next = source === null ? null : pairFromConfig(source)

  if (next === null) {
    return
  }

  if (pair === null || next.uuid !== pair.uuid || next.org !== pair.org) {
    record = null
    isOtherAccountSeen = false
    logSeen = null
  }

  pair = next
  configPath = found.path
  configSeen = found.mtimeMs
}

type Log = { path: string; size: number; mtimeMs: number }

/** The probe's log, if it is on this machine: its absence is the standalone mode. */
async function probeLog($: EngineInterface): Promise<Log | null> {
  const path = await logFile($)
  const stat = path === null ? null : await $.fs.stat(path).catch(() => null)

  return path === null || stat === null ? null : { path, size: stat.size, mtimeMs: stat.mtimeMs }
}

/** A tail with no record of this account keeps the one already read. */
async function refreshRecord($: EngineInterface, log: Log): Promise<void> {
  const seen = `${log.size}:${log.mtimeMs}`

  if (pair === null || seen === logSeen || log.size === 0) {
    return
  }

  for (const length of [TAIL, DEEP_TAIL]) {
    const offset = Math.max(0, log.size - length)
    const tail = await $.fs.read(log.path, { offset, length: log.size - offset })
    const pick = pickRecord(tail, offset > 0, pair)

    if (pick.record !== null) {
      record = pick.record
      isOtherAccountSeen = false
      break
    }

    isOtherAccountSeen = isOtherAccountSeen || pick.isOtherAccountSeen

    if (offset === 0) {
      break
    }
  }

  logSeen = seen
}

/** The engine's windows, read afresh at each tick: a copy kept in state would outlive a /login. */
async function engineWindows($: EngineInterface): Promise<readonly EngineWindow[]> {
  const usage = await $.session.usage().catch(() => null)

  return usage?.rateLimits ?? []
}

/**
 * A probe record of this account wins, however old: its age says what it is worth, and the
 * rows never swap sources by a threshold. Only without one does the engine speak.
 */
function currentView(windows: readonly EngineWindow[], at: number): View {
  const probeRows = pair !== null && record !== null ? rowsOf(record) : []

  if (probeRows.length > 0) {
    return { v: 2, kind: 'rows', rows: probeRows }
  }

  const engineRows = rowsOfEngine(windows, at > 0 ? at : null)

  if (engineRows.length > 0) {
    return { v: 2, kind: 'rows', rows: engineRows }
  }

  return pair !== null && isOtherAccountSeen ? { v: 2, kind: 'other-account' } : WAITING_VIEW
}

function lineOf(shown: View, now: number): string {
  if (shown.kind === 'rows') {
    return statusText(shown.rows, now, budget)
  }

  return shown.kind === 'other-account' ? OTHER_ACCOUNT : WAITING
}

async function tick($: EngineInterface): Promise<void> {
  try {
    const log = await probeLog($)

    if (log === null) {
      // Standalone: no probe, so no file is read at all.
      record = null
      isOtherAccountSeen = false
      logSeen = null
    } else {
      await refreshPair($)
      await refreshRecord($, log)
    }

    const windows = pair !== null && record !== null ? [] : await engineWindows($)
    const now = await $.clock.now()
    const shown = currentView(windows, await read($, engineAt))

    await update($, view, () => shown)
    await update($, nowAt, () => now)
    $.ui.status(lineOf(shown, now))
  } catch {
    // The next tick tries again; nothing the overlay reads is worth breaking a session for.
  }
}

/** Once per load; never in the probe's own `claude -p "/usage"` child. */
async function start($: EngineInterface): Promise<void> {
  if (timer !== undefined || (await $.env.get('CUM_PROBE_CHILD'))) {
    return
  }

  timer = $.clock.every(TICK_MS, () => {
    void tick($)
  })
  await tick($)
}

const isView = (v: unknown): v is View =>
  typeof v === 'object' && v !== null && (v as { v?: unknown }).v === 2

export const register: Register = (on, options) => {
  appearance = options.appearance

  on('session.start', async ($, e, next) => {
    await start($)

    return next(e)
  }).catch(($, e, next) => next(e))

  // The engine's reading has no time of its own: it is the moment an API response moved the
  // limits or the cost. A turn with no response (a local command, `!`) moves only the context
  // and must not make an old reading look new (AGENTS.md rule 4).
  on('session.measure', async ($, e, next) => {
    if (timer !== undefined) {
      if (e.changed.includes('rateLimits') || e.changed.includes('cost')) {
        const now = await $.clock.now()
        await update($, engineAt, () => now)
      }

      await tick($)
    }

    return next(e)
  }).catch(($, e, next) => next(e))

  on('ui.render', { component: 'AbovePrompt' }, async ($, e, next) => {
    budget = statusBudget(e.props.bodyColumns)

    if (e.props.hasSurvey) {
      return next(e)
    }

    const stored = await read($, view)
    const shown: View = isView(stored) ? stored : WAITING_VIEW
    const now = (await read($, nowAt)) || (await $.clock.now())
    const palette = paletteOf(appearance)
    const table = $.ui.resolve(e)
    const { Box, Text } = table
    // The terminal's table has no Svg: there the bar is drawn in cells, with no icons.
    const Svg = 'Svg' in table ? table.Svg : undefined

    if (shown.kind !== 'rows') {
      return (
        <Box flexDirection="row" gap={1} alignItems="center">
          {Svg && <Svg source={clockSvg(palette.muted)} alt="clock" width={11} height={11} />}
          <Text dimColor>{shown.kind === 'other-account' ? OTHER_ACCOUNT : WAITING}</Text>
        </Box>
      )
    }

    const rows = shown.rows
    // The terminal draws whole cells; a graphical surface may draw part of one.
    const thickness = Svg ? BAR_THICKNESS : 1

    const name = (row: Row) =>
      row.isSession ? (
        <Text wrap="truncate-end" color={palette.strong}>
          {row.label}
        </Text>
      ) : (
        <Text wrap="truncate-end" dimColor>
          {row.label}
        </Text>
      )

    const number = (row: Row) =>
      row.percent === null ? (
        <Text dimColor>unknown</Text>
      ) : row.percent >= 100 ? (
        <Text weight="bold" tabular color={palette.strong}>
          {pct(row.percent)}%
        </Text>
      ) : (
        <Text weight="bold" tabular>
          {pct(row.percent)}%
        </Text>
      )

    // A bar of Boxes, not an Svg: an Svg is sized in pixels, and a mod never learns the
    // band's width in pixels, so only a Box can stretch over the room the row leaves.
    const bar = (row: Row) => {
      if (row.percent === null) {
        return null
      }

      const filled = Math.max(0, Math.min(100, row.percent))

      return (
        <Box flexGrow={1} height={thickness} backgroundColor={palette.track}>
          {filled > 0 && <Box width={`${filled}%`} height={thickness} backgroundColor={palette.accent} />}
        </Box>
      )
    }

    const reset = (row: Row) => {
      const words = caption(row, now)
      const lead = 'reset in '

      return (
        <Box flexDirection="row" gap={1} alignItems="center">
          {Svg && <Svg source={clockSvg(palette.accent)} alt="clock" width={11} height={11} />}
          {words.startsWith(lead) ? (
            <Text>
              <Text dimColor>reset in</Text> {words.slice(lead.length)}
            </Text>
          ) : (
            <Text dimColor>{words}</Text>
          )}
        </Box>
      )
    }

    const cell = (child: RenderChildren) => (
      <Box height={1} alignItems="center">
        {child}
      </Box>
    )

    // The reading's age is not drawn here: it ends the status line just under the band
    // (owner's choice), so the numbers still stand beside what they are worth.
    return (
      <Box flexDirection="row" gap={1} width="100%">
        <Box flexDirection="column" flexShrink={1}>
          {rows.map(row => cell(name(row)))}
        </Box>
        <Box flexDirection="column" flexShrink={0} alignItems="flex-end">
          {rows.map(row => cell(number(row)))}
        </Box>
        <Box flexDirection="column" flexGrow={1} flexShrink={1}>
          {rows.map(row => (
            <Box height={1} alignItems="center">
              {bar(row)}
            </Box>
          ))}
        </Box>
        <Box flexDirection="column" flexShrink={0}>
          {rows.map(row => cell(reset(row)))}
        </Box>
      </Box>
    )
  }).catch(($, e, next) => next(e))
}
