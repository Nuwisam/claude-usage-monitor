// Invented records shaped like the probe's (client/usage-probe.py, the record it
// logs): invented accounts, invented numbers.

export const ME = { uuid: '00000000-0000-4000-8000-0000000000aa', org: '00000000-0000-4000-8000-0000000000bb' }
export const OTHER = { uuid: '00000000-0000-4000-8000-0000000000cc', org: '00000000-0000-4000-8000-0000000000dd' }

/** 2026-12-07 12:00:00 UTC. */
export const NOW = Date.parse('2026-12-07T12:00:00Z')

export const iso = (msFromNow: number): string => new Date(NOW + msFromNow).toISOString()

const MIN = 60_000
const HOUR = 60 * MIN
const DAY = 24 * HOUR

export { MIN, HOUR, DAY }

type Limit = Record<string, unknown>

export const weekAll = (percent: number | null, resetsIn = 4 * DAY): Limit => ({
  kind: 'weekly_all',
  group: 'weekly',
  percent,
  severity: 'normal',
  resets_at: iso(resetsIn),
  scope: null,
  is_active: false,
})

export const weekModel = (name: string, percent: number | null, resetsIn = 4 * DAY, surface?: string): Limit => ({
  kind: 'weekly_scoped',
  group: 'weekly',
  percent,
  severity: 'normal',
  resets_at: iso(resetsIn),
  scope: { model: { id: null, display_name: name }, surface: surface === undefined ? null : { display_name: surface } },
  is_active: true,
})

export const session = (percent: number | null, resetsIn = 2 * HOUR): Limit => ({
  kind: 'session',
  group: 'session',
  percent,
  severity: 'normal',
  resets_at: iso(resetsIn),
  scope: null,
  is_active: true,
})

type RecordOptions = {
  pair?: { uuid: string; org: string | null }
  limits?: Limit[]
  raw?: Limit[] | null
  capturedAgo?: number
  freshAgo?: number | null
  covered?: string[]
}

/** One probe log line (JSON, no newline). */
export function record(options: RecordOptions = {}): string {
  const pair = options.pair ?? ME
  const limits = options.limits ?? [weekAll(16), weekModel('Fable', 20)]
  const raw = options.raw === undefined ? limits : options.raw
  const fresh = options.freshAgo === undefined ? 2 * MIN : options.freshAgo

  return JSON.stringify({
    account: { uuid: pair.uuid, email: 'someone@example.org', org_uuid: pair.org },
    captured_at: iso(-(options.capturedAgo ?? 5 * MIN)),
    measurement: {
      source: 'cli_merged',
      fresh_at: fresh === null ? null : iso(-fresh),
      fresh_covered: options.covered ?? ['bucket:seven_day', 'limit:weekly_all:-', 'limit:weekly_scoped:Fable'],
      dropped: [],
    },
    usage: { five_hour: null, seven_day: { utilization: 16 }, limits },
    usage_raw: raw === null ? undefined : { five_hour: null, limits: raw },
    t: (NOW - MIN) / 1000,
    ok: true,
  })
}

export const skipLine = (): string => JSON.stringify({ t: NOW / 1000, skip: 'cache-expired' })

export const config = (pair: { uuid: string; org?: string | null } = ME): string =>
  JSON.stringify({ projects: {}, oauthAccount: { accountUuid: pair.uuid, organizationUuid: pair.org ?? null } })
