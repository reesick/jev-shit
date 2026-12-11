/* eslint-disable @typescript-eslint/no-explicit-any */
export type Results = any

/* ---------- activity store: in-flight requests and recent call timings ---------- */

export type CallRecord = {
  id: number
  path: string
  method: string
  label: string
  status: number | 'error'
  startedAt: number // client epoch ms
  endedAt: number
  clientMs: number
  serverMs?: number
  receivedAt?: string
  respondedAt?: string
  parts: Record<string, number> // Server-Timing entries
}
type Inflight = { id: number; path: string; label: string; startedAt: number }
type Activity = { inflight: Inflight[]; recent: CallRecord[]; last: CallRecord | null; doneTick: number }

let activity: Activity = { inflight: [], recent: [], last: null, doneTick: 0 }
const listeners = new Set<() => void>()
let seq = 0
const emit = (next: Activity) => {
  activity = next
  listeners.forEach((l) => l())
}
export const activityStore = {
  subscribe(l: () => void) {
    listeners.add(l)
    return () => {
      listeners.delete(l)
    }
  },
  get: () => activity,
}

/** Friendly name for what is running, shown beside the top loading bar. */
export function friendlyLabel(path: string, body?: unknown): string {
  const p = path.split('?')[0]
  const b = (body ?? {}) as Record<string, any>
  if (p === '/api/health') return 'Checking system'
  if (p === '/api/results') return 'Loading results'
  if (p === '/api/models/status') return 'Checking models'
  if (p === '/api/laya/status') return 'Checking Laya'
  if (p === '/api/laya/compare') return 'Laya is thinking'
  if (p === '/api/prompt/decisions') return b.laya ? 'Laya + JEV deciding' : 'JEV deciding'
  if (p === '/api/predict') return 'JEV deciding'
  if (p === '/api/race') return b.llm && b.llm !== 'sim' ? `${modelShort(String(b.llm))} racing` : 'Racing the gates'
  if (p === '/api/ask') return b.gate === 'jev' ? 'JEV deciding' : `${modelShort(String(b.model ?? 'LLM'))} writing`
  if (p === '/api/decide') return `${modelShort(String(b.model ?? 'LLM'))} scoring options`
  if (p.startsWith('/api/usecases/')) return p.endsWith('/ask') ? 'JEV deciding' : 'Loading use case'
  if (p.startsWith('/api/experiment')) return 'Running experiment'
  if (p === '/api/domains') return 'Loading domains'
  return p.replace('/api/', '')
}

/** "groq/llama-3.3-70b-versatile" -> "Llama 70B"; "llama3.2:3b" -> "Llama 3B". */
export function modelShort(m: string): string {
  const id = m.replace(/^groq\//, '')
  const size = id.match(/(\d+(?:\.\d+)?)\s*b\b/i)?.[1] ?? id.match(/-(\d+)b/i)?.[1]
  const fam = /llama/i.test(id) ? 'Llama' : /gpt-oss/i.test(id) ? 'GPT-OSS' : /qwen/i.test(id) ? 'Qwen' : /mistral/i.test(id) ? 'Mistral' : id.split('/').pop()!.split(/[-:]/)[0]
  return size ? `${fam} ${size}B` : fam
}

function parseServerTiming(h: string | null): Record<string, number> {
  const out: Record<string, number> = {}
  if (!h) return out
  for (const part of h.split(',')) {
    const [name, ...rest] = part.trim().split(';')
    const dur = rest.map((r) => r.trim()).find((r) => r.startsWith('dur='))
    if (name && dur) {
      const v = parseFloat(dur.slice(4))
      if (!Number.isNaN(v)) out[name.trim()] = v
    }
  }
  return out
}

export async function api<T = any>(path: string, body?: unknown, opts?: { quiet?: boolean }): Promise<T> {
  const quiet = !!opts?.quiet
  const id = ++seq
  const startedAt = Date.now()
  const t0 = performance.now()
  const label = friendlyLabel(path, body)
  if (!quiet) emit({ ...activity, inflight: [...activity.inflight, { id, path, label, startedAt }] })
  let status: number | 'error' = 'error'
  let res: Response | null = null
  const finish = () => {
    if (quiet) return
    const h = res?.headers
    const rec: CallRecord = {
      id,
      path,
      method: body === undefined ? 'GET' : 'POST',
      label,
      status,
      startedAt,
      endedAt: Date.now(),
      clientMs: performance.now() - t0,
      serverMs: h?.get('X-Response-Time-Ms') ? parseFloat(h.get('X-Response-Time-Ms')!) : undefined,
      receivedAt: h?.get('X-Request-Received-At') ?? undefined,
      respondedAt: h?.get('X-Responded-At') ?? undefined,
      parts: parseServerTiming(h?.get('Server-Timing') ?? null),
    }
    if (Number.isNaN(rec.serverMs)) rec.serverMs = undefined
    emit({
      inflight: activity.inflight.filter((i) => i.id !== id),
      recent: [rec, ...activity.recent].slice(0, 20),
      last: rec,
      doneTick: activity.doneTick + 1,
    })
  }
  try {
    try {
      res = await fetch(path, {
        method: body === undefined ? 'GET' : 'POST',
        headers: body === undefined ? undefined : { 'Content-Type': 'application/json' },
        body: body === undefined ? undefined : JSON.stringify(body),
      })
      status = res.status
    } catch {
      // The browser could not reach the server at all (stopped, restarting, or wrong port).
      throw new Error(
        'Cannot reach the JEV Lab server. Make sure it is still running (uv run jev-lab, or .\\start.ps1), then try again.',
      )
    }
    if (!res.ok) {
      let detail = res.statusText
      try {
        const j = await res.json()
        detail = typeof j.detail === 'string' ? j.detail : JSON.stringify(j.detail ?? j)
      } catch {
        /* not JSON */
      }
      throw new Error(res.status === 429 ? `Too many requests: ${detail}` : `${res.status}: ${detail}`)
    }
    return await res.json()
  } finally {
    finish()
  }
}

/* ---------- LLM provider info (health.llm, falling back to health.ollama) ---------- */

export type LlmInfo = { up: boolean; provider: string | null; model: string | null; models: string[]; name: string }
export function llmInfo(health: any): LlmInfo {
  const l = health?.llm
  const src = l ?? health?.ollama
  const models: string[] = [...(src?.models ?? [])]
  // Groq 70B first, then other Groq models, then local.
  const rank = (m: string) => (/^groq\/.*70b/i.test(m) ? 0 : /^groq\//.test(m) ? 1 : /70b/i.test(m) ? 2 : 3)
  models.sort((a, b) => rank(a) - rank(b))
  const provider: string | null = l ? (l.provider ?? null) : src?.up ? 'ollama' : null
  const model: string | null = models[0] ?? l?.model ?? null
  const prov = provider === 'groq' ? 'Groq' : provider === 'ollama' ? 'Ollama' : null
  return {
    up: !!src?.up,
    provider,
    model,
    models,
    name:
      provider === 'template'
        ? 'LLM paused · templates'
        : src?.up && model
          ? `${modelShort(model)}${prov ? ` · ${prov}` : ''}`
          : 'No LLM',
  }
}

export const COND_COLORS: Record<string, string> = {
  vanilla: '#48484A',
  selfgate: '#8E8E93',
  jevgate: '#FFFFFF',
  jev_escalate: '#FF9F0A',
  oracle: '#636366',
}

export const ACTION_COLORS: Record<string, string> = {
  RETRIEVE: '#E5E5EA',
  COMPUTE: '#8E8E93',
  BRANCH: '#636366',
  CONTINUE: '#48484A',
  STOP: '#FFFFFF',
  ESCALATE: '#FF9F0A',
}

export const ACTION_DESC: Record<string, string> = {
  RETRIEVE: 'Fetch another passage from the filings',
  COMPUTE: 'Run the calculator on retrieved figures',
  BRANCH: 'Explore two interpretations in parallel, then merge',
  CONTINUE: 'Think more without new information',
  STOP: 'Evidence is sufficient: write the answer',
  ESCALATE: 'Hand the decision to the LLM',
}

export const QTYPE_LABEL: Record<string, string> = {
  factual_retrieval: 'Factual',
  calculation: 'Calculation',
  comparison: 'Comparison',
  multi_document_synthesis: 'Multi-doc synthesis',
  causal_analysis: 'Causal analysis',
}

export const FEATURE_LABEL: Record<string, string> = {
  num_steps_taken: 'Steps taken',
  num_retrievals: 'Retrievals',
  num_computations: 'Computations',
  num_branches: 'Branches',
  evidence_count: 'Evidence count',
  coverage_signal: 'Coverage signal',
  last_retrieval_gain: 'Last retrieval gain',
  distinct_documents_seen: 'Documents seen',
  steps_since_progress: 'Steps since progress',
  context_ktokens: 'Context (k tokens)',
  has_computed: 'Has computed',
  has_branched: 'Has branched',
  question_complexity: 'Question complexity',
  numeric_question: 'Numeric question',
  ambiguity_signal: 'Ambiguity signal',
}

export const fmt = {
  usd: (v: number, d = 4) => `$${v.toFixed(d)}`,
  ms: (v: number) => (v >= 1000 ? `${(v / 1000).toFixed(2)}s` : `${v.toFixed(v < 10 ? 2 : 0)}ms`),
  pct: (v: number, d = 1) => `${(v * 100).toFixed(d)}%`,
  num: (v: number, d = 2) => v.toFixed(d),
  signedPct: (v: number, d = 1) => `${v > 0 ? '+' : ''}${(v * 100).toFixed(d)}%`,
  big: (v: number) =>
    Math.abs(v) >= 1e6 ? `${(v / 1e6).toFixed(1)}M` : Math.abs(v) >= 1e3 ? `${(v / 1e3).toFixed(1)}k` : v.toFixed(0),
  p: (v: number) => `p = ${pval(v)}`,
}

/** p-values: plain to 4 dp, scientific notation below 0.001 (so 2.5e-28, not "<0.0001"). */
export function pval(v: number): string {
  if (!(v > 0)) return '< 1e-300'
  if (v < 1e-3) return v.toExponential(1)
  return v.toFixed(4)
}

/* ---------- time helpers for the timing chip ---------- */

/** Parse a server ISO timestamp. If it has no timezone, pick UTC or local, whichever is closer to the client clock. */
export function parseServerTime(iso: string | undefined, near: number): number | null {
  if (!iso) return null
  if (/(Z|[+-]\d\d:?\d\d)$/.test(iso)) {
    const t = Date.parse(iso)
    return Number.isNaN(t) ? null : t
  }
  const utc = Date.parse(iso + 'Z')
  const local = Date.parse(iso)
  const cands = [utc, local].filter((x) => !Number.isNaN(x))
  if (!cands.length) return null
  return cands.sort((a, b) => Math.abs(a - near) - Math.abs(b - near))[0]
}
export function clock(t: number): string {
  const d = new Date(t)
  const p = (n: number, w = 2) => String(n).padStart(w, '0')
  return `${p(d.getHours())}:${p(d.getMinutes())}:${p(d.getSeconds())}.${p(d.getMilliseconds(), 3)}`
}
export function timingLine(r: CallRecord): { text: string; detail: string } {
  const tin = parseServerTime(r.receivedAt, r.startedAt) ?? r.startedAt
  const tout = parseServerTime(r.respondedAt, r.endedAt) ?? r.endedAt
  // A round trip is never shorter than the server's own time (a throttled or virtual-time clock can
  // under-report the client side), so show the larger of the two.
  const total = Math.round(Math.max(r.clientMs, r.serverMs ?? 0))
  const bits: string[] = []
  if (r.serverMs !== undefined) bits.push(`server ${Math.round(r.serverMs)}`)
  if (r.parts.model_load !== undefined) bits.push(`model load ${Math.round(r.parts.model_load)}`)
  if (r.parts.llm !== undefined) bits.push(`LLM ${Math.round(r.parts.llm)}`)
  if (r.parts.gate !== undefined) bits.push(`gate ${r.parts.gate.toFixed(1)}`)
  return {
    text: `in ${clock(tin)} → out ${clock(tout)} · ${total} ms`,
    detail: bits.length ? `(${bits.join(', ')})` : '(server timing unavailable)',
  }
}
