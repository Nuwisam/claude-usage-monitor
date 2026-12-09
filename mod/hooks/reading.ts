// Pure reading of what the probe left on disk: no `$`, no I/O, so the tests
// call these directly. The probe's own rules are cited where they are mirrored.

import type { Row } from '../types'

/** The account a record belongs to: AGENTS.md rule 7, a missing organization as "". */
export type Pair = { uuid: string; org: string }

/** A probe record, typed only as far as this overlay reads it. */
export type ProbeRecord = Record<string, unknown> & { usage: Record<string, unknown> }

type Obj = Record<string, unknown>

const isObj = (v: unknown): v is Obj => typeof v === 'object' && v !== null && !Array.isArray(v)

const text = (v: unknown): string | null => (typeof v === 'string' ? v : null)

const org = (v: unknown): string => (typeof v === 'string' ? v : '')

/** Epoch milliseconds from an ISO string; null for anything else. */
const ms = (v: unknown): number | null => {
  if (typeof v !== 'string') {
    return null
  }

  const t = Date.parse(v)

  return Number.isFinite(t) ? t : null
}

const samePair = (a: Pair, b: Pair): boolean => a.uuid === b.uuid && a.org === b.org

/** The logged-in pair from `.claude.json`'s `oauthAccount`; null when it cannot be read. */
export function pairFromConfig(source: string): Pair | null {
  let parsed: unknown

  try {
    parsed = JSON.parse(source)
  } catch {
    return null
  }

  const account = isObj(parsed) ? parsed.oauthAccount : undefined
  const uuid = isObj(account) ? text(account.accountUuid) : null

  return isObj(account) && uuid !== null ? { uuid, org: org(account.organizationUuid) } : null
}

/** The pair a probe record names (`account.uuid`, `account.org_uuid`). */
function pairOf(record: Obj): Pair | null {
  const account = record.account
  const uuid = isObj(account) ? text(account.uuid) : null

  return isObj(account) && uuid !== null ? { uuid, org: org(account.org_uuid) } : null
}

export type Pick = { record: ProbeRecord | null; isOtherAccountSeen: boolean }

/**
 * The newest successful record of `pair` in a tail of `usage-samples.jsonl`.
 *
 * `isCut`: the tail starts mid-file, so its first line is a fragment. A half-written
 * last line fails to parse and is passed over. Skip and alert lines carry no `ok`.
 */
export function pickRecord(tail: string, isCut: boolean, pair: Pair): Pick {
  const lines = tail.split('\n')
  const first = isCut ? 1 : 0
  let isOtherAccountSeen = false

  for (let i = lines.length - 1; i >= first; i -= 1) {
    const line = lines[i]?.trim() ?? ''

    if (line === '') {
      continue
    }

    let parsed: unknown

    try {
      parsed = JSON.parse(line)
    } catch {
      continue
    }

    if (!isObj(parsed) || parsed.ok !== true || !isObj(parsed.usage)) {
      continue
    }

    const owner = pairOf(parsed)

    if (owner !== null && samePair(owner, pair)) {
      return { record: parsed as ProbeRecord, isOtherAccountSeen }
    }

    isOtherAccountSeen = true
  }

  return { record: null, isOtherAccountSeen }
}

/** The model's name, with the probe's type guards (`_limit_model`, usage-probe.py). */
function modelOf(limit: Obj): string | null {
  const scope = limit.scope

  if (!isObj(scope) || !isObj(scope.model)) {
    return null
  }

  return text(scope.model.display_name)
}

function surfaceOf(limit: Obj): string | null {
  const scope = limit.scope

  if (!isObj(scope) || !isObj(scope.surface)) {
    return null
  }

  return text(scope.surface.display_name)
}

/** Matches a window between `usage_raw` and `usage`. */
const matchKey = (limit: Obj): string =>
  `${text(limit.kind) ?? ''}|${modelOf(limit) ?? ''}|${surfaceOf(limit) ?? ''}`

/** The probe's coverage key (`_limit_key`): no surface, by design. */
const coverKey = (limit: Obj): string => `limit:${text(limit.kind) || '?'}:${modelOf(limit) ?? '-'}`

const RANK: Record<string, number> = { session: 0, weekly_all: 1 }

function labelOf(kind: string, model: string | null, surface: string | null): string {
  if (kind === 'session') {
    return 'Session (5 h)'
  }

  if (kind === 'weekly_all') {
    return 'Week'
  }

  const name = model ?? (kind === 'weekly_scoped' ? 'Week' : kind)

  return surface === null ? name : `${name} / ${surface}`
}

const limitsOf = (block: unknown): Obj[] | null =>
  isObj(block) && Array.isArray(block.limits) ? block.limits.filter(isObj) : null

/**
 * The windows of a record, in the panel's order: session, week, then the rest as listed.
 *
 * Which windows exist comes from `usage_raw` (the cache as Anthropic sent it), because
 * `sanitize` drops a window whose boundary passed from `usage`; the values come from
 * `usage`, falling back to `usage_raw` for a dropped window.
 */
export function rowsOf(record: ProbeRecord): Row[] {
  const used = limitsOf(record.usage) ?? []
  const listed = limitsOf(record.usage_raw) ?? used
  const byKey = new Map(used.map(limit => [matchKey(limit), limit]))
  const measurement = isObj(record.measurement) ? record.measurement : {}
  const freshAt = ms(measurement.fresh_at)
  const covered = new Set(
    Array.isArray(measurement.fresh_covered) ? measurement.fresh_covered.filter(k => typeof k === 'string') : [],
  )
  const capturedAt = ms(record.captured_at) ?? (typeof record.t === 'number' ? record.t * 1000 : 0)

  const rows = listed.map((raw, index): Row & { index: number } => {
    const kind = text(raw.kind) ?? '?'
    const model = modelOf(raw)
    const surface = surfaceOf(raw)
    const merged = byKey.get(matchKey(raw))
    const source = merged ?? raw
    const percent = typeof source.percent === 'number' && Number.isFinite(source.percent) ? source.percent : null
    const isCovered = freshAt !== null && covered.has(coverKey(raw))

    return {
      index,
      key: matchKey(raw),
      kind,
      label: labelOf(kind, model, surface),
      isSession: kind === 'session',
      percent,
      resetsAt: ms(merged?.resets_at) ?? ms(raw.resets_at),
      readAt: isCovered && freshAt !== null ? freshAt : capturedAt,
      isCovered,
    }
  })

  return rows
    .sort((a, b) => (RANK[a.kind] ?? 2) - (RANK[b.kind] ?? 2) || a.index - b.index)
    .map(({ index: _index, ...row }) => row)
}

/** One window as the engine reports it (`$.session.usage().rateLimits`). */
export type EngineWindow = { kind: string; percentUsed: number; resetsAt?: string }

const ENGINE_RANK: Record<string, number> = { five_hour: 0, seven_day: 1 }
const ENGINE_LABEL: Record<string, string> = { five_hour: 'Session (5 h)', seven_day: 'Week' }

/**
 * The windows the engine took from the session's last API response: the standalone mode,
 * with no probe on the machine. `spend_limit` is a gateway's estimate of spend, which this
 * overlay does not show; any other kind keeps its own name (AGENTS.md rule 5).
 *
 * `at` is when that response came, or null when nobody knows. Not covered, so a boundary that
 * passed reads `reset has passed`: a response after it would have carried the next one.
 */
export function rowsOfEngine(windows: readonly EngineWindow[], at: number | null): Row[] {
  return windows
    .map((window, index) => ({ window, index }))
    .filter(({ window }) => window.kind !== 'spend_limit')
    .sort((a, b) => (ENGINE_RANK[a.window.kind] ?? 2) - (ENGINE_RANK[b.window.kind] ?? 2) || a.index - b.index)
    .map(({ window }) => ({
      key: `engine|${window.kind}`,
      kind: window.kind,
      label: ENGINE_LABEL[window.kind] ?? window.kind,
      isSession: window.kind === 'five_hour',
      percent: Number.isFinite(window.percentUsed) ? window.percentUsed : null,
      resetsAt: ms(window.resetsAt),
      readAt: at,
      isCovered: false,
    }))
}
