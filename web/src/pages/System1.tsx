/* eslint-disable @typescript-eslint/no-explicit-any */
import clsx from 'clsx'
import { motion } from 'framer-motion'
import { Brain, Send, Zap } from 'lucide-react'
import { useEffect, useState } from 'react'
import { Badge, Card, CardHeader, Explainer, PageHeader, Spinner } from '../components/ui'
import { api, fmt } from '../lib/lib'

type Q = { type: 'choice' | 'score' | 'noul'; instructions: string; criteria?: any }

function label(name: string) {
  return name.replace(/_/g, ' ')
}

/** The single answer a typed question resolves to, as text. */
function verdict(q: Q, a: any): string {
  if (!a || a.error) return '–'
  if (q.type === 'noul') return (a.noul ?? 0) >= 0.5 ? 'yes' : 'no'
  if (q.type === 'score') {
    const probs = a.probabilities ?? {}
    const top = Object.entries(probs).sort((x: any, y: any) => y[1] - x[1])[0]
    if (top) return String(top[0])
    const crit: string[] = q.criteria ?? []
    return typeof a.score === 'number' && crit.length ? crit[Math.round(a.score * (crit.length - 1))] ?? String(a.score) : String(a.score)
  }
  return String(a.choice ?? '–')
}

function llmVerdict(q: Q, v: any): string {
  if (v === undefined || v === null) return '–'
  if (q.type === 'noul') return v === true || String(v).toLowerCase() === 'true' || String(v).toLowerCase() === 'yes' ? 'yes' : 'no'
  return String(v)
}

function Bars({ probs, pick }: { probs: Record<string, number>; pick: string }) {
  const rows = Object.entries(probs).sort((a, b) => b[1] - a[1])
  return (
    <div className="mt-2 space-y-1">
      {rows.map(([k, v]) => (
        <div key={k} className="flex items-center gap-2 text-[12px]">
          <span className={clsx('w-28 shrink-0 truncate', k === pick ? 'text-white' : 'text-white/45')}>{label(k)}</span>
          <div className="h-1.5 flex-1 overflow-hidden rounded-full bg-white/[0.07]">
            <motion.div initial={{ width: 0 }} animate={{ width: `${Math.max(1, v * 100)}%` }} className={clsx('h-full rounded-full', k === pick ? 'bg-white' : 'bg-white/30')} />
          </div>
          <span className="w-12 shrink-0 text-right font-mono text-white/55">{fmt.pct(v, 0)}</span>
        </div>
      ))}
    </div>
  )
}

export default function System1() {
  const [examples, setExamples] = useState<any[]>([])
  const [id, setId] = useState('spam')
  const [text, setText] = useState('')
  const [withLlm, setWithLlm] = useState(true)
  const [res, setRes] = useState<any>(null)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState<string | null>(null)

  useEffect(() => {
    api<any[]>('/api/system1/examples')
      .then((l) => {
        setExamples(l)
        if (l[0]) setText(l[0].text)
      })
      .catch((e) => setErr(String(e.message ?? e)))
  }, [])

  const ex = examples.find((e) => e.id === id)
  const questions: Record<string, Q> = ex?.questions ?? {}

  const pick = (e: any) => {
    setId(e.id)
    setText(e.text)
    setRes(null)
    setErr(null)
  }

  const run = async () => {
    setBusy(true)
    setErr(null)
    setRes(null)
    try {
      setRes(await api('/api/system1/run', { example_id: id, text, llm: withLlm }))
    } catch (e: any) {
      setErr(String(e.message ?? e))
    } finally {
      setBusy(false)
    }
  }

  const s1 = res?.system1
  const s2 = res?.system2
  const speedup = s1?.ms && s2?.ms ? s2.ms / s1.ms : null

  return (
    <div>
      <PageHeader eyebrow="System 1" title="System 1 vs System 2" />

      <Card className="mb-5">
        <div className="mb-3 flex flex-wrap gap-1.5">
          {examples.map((e) => (
            <button
              key={e.id}
              onClick={() => pick(e)}
              className={clsx(
                'rounded-lg border px-3 py-1.5 text-left text-[12.5px] transition-colors',
                e.id === id ? 'border-jev/50 bg-jev/[0.08] text-white' : 'border-white/10 bg-white/[0.03] text-white/60 hover:text-white',
              )}
            >
              <span className="mr-1.5 font-mono text-[10px] uppercase text-white/35">{e.use_case}</span>
              {e.title}
            </button>
          ))}
          {!examples.length && !err && <Spinner />}
        </div>
        <textarea
          value={text}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => (e.ctrlKey || e.metaKey) && e.key === 'Enter' && run()}
          rows={3}
          className="w-full resize-none rounded-xl border border-white/10 bg-ink-800 p-3 text-[14px] leading-relaxed text-white/90 outline-none focus:border-jev/50"
        />
        <div className="mt-2 flex flex-wrap gap-1.5">
          {Object.entries(questions).map(([n, q]) => (
            <span key={n} className="rounded-md bg-white/[0.06] px-2 py-0.5 font-mono text-[11px] text-white/55">
              {n}: {q.type === 'noul' ? 'yes/no' : q.type}
            </span>
          ))}
        </div>
        <div className="mt-4 flex items-center gap-4">
          <button
            onClick={run}
            disabled={busy || text.trim().length < 2}
            className="inline-flex items-center gap-2 rounded-xl bg-jev px-4 py-2 text-[13px] font-semibold text-ink-950 disabled:opacity-50"
          >
            {busy ? <Spinner className="border-ink-950/30 border-t-ink-950" /> : <Send size={14} />} Decide
          </button>
          <label className="flex items-center gap-2 text-[13px] text-white/60">
            <input type="checkbox" checked={withLlm} onChange={(e) => setWithLlm(e.target.checked)} /> Also ask the LLM (System 2)
          </label>
          {speedup && <Badge tone="good">System 1 was {speedup >= 10 ? Math.round(speedup) : speedup.toFixed(1)}× faster</Badge>}
        </div>
        {err && <div className="mt-3 rounded-lg border border-rose-400/30 bg-rose-400/5 p-3 text-[12.5px] text-rose-200">{err}</div>}
      </Card>

      {res && (
        <div className="grid gap-5 lg:grid-cols-2">
          <Card>
            <CardHeader icon={<Zap size={14} />} title="System 1 · Laya" right={s1?.ms !== undefined && <Badge>{fmt.ms(s1.ms)}</Badge>} subtitle="one forward pass, every question at once" />
            {s1?.error ? (
              <div className="text-[13px] text-amber-200/80">{s1.error}</div>
            ) : (
              <div className="space-y-4">
                {Object.entries(questions).map(([n, q]) => {
                  const a = s1?.answers?.[n]
                  const v = verdict(q, a)
                  const conf = q.type === 'noul' ? (v === 'yes' ? a?.noul : 1 - (a?.noul ?? 0)) : a?.answer_confidence
                  return (
                    <div key={n}>
                      <div className="flex items-baseline justify-between gap-3">
                        <span className="text-[13px] text-white/60">{label(n)}</span>
                        <span className="text-[15px] font-semibold capitalize text-white">
                          {label(v)} {conf !== undefined && conf !== null && <span className="text-[12px] font-normal text-white/45">{fmt.pct(conf, 0)}</span>}
                        </span>
                      </div>
                      {q.type !== 'noul' && a?.probabilities && <Bars probs={a.probabilities} pick={v} />}
                    </div>
                  )
                })}
                <Explainer title="JSON in and out">
                  <pre className="max-h-72 overflow-auto whitespace-pre-wrap font-mono text-[11px] text-white/60">
                    {JSON.stringify({ in: s1?.json_in, out: s1?.answers }, null, 2)}
                  </pre>
                </Explainer>
              </div>
            )}
          </Card>

          <Card>
            <CardHeader
              icon={<Brain size={14} />}
              title={`System 2 · ${s2?.model ?? 'LLM'}`}
              right={s2?.ms !== undefined && <Badge>{fmt.ms(s2.ms)}</Badge>}
              subtitle={s2 && !s2.error ? `${s2.tokens_in ?? 0} tokens in · ${s2.tokens_out ?? 0} out` : undefined}
            />
            {!withLlm && !s2 && <div className="text-[13px] text-white/45">Not asked.</div>}
            {s2?.error && <div className="text-[13px] text-amber-200/80">{s2.error}</div>}
            {s2 && !s2.error && (
              <div className="space-y-4">
                {s2.answers && (
                  <div className="space-y-2">
                    {Object.entries(questions).map(([n, q]) => {
                      const v2 = llmVerdict(q, s2.answers[n])
                      const v1 = verdict(q, s1?.answers?.[n])
                      const same = v1 !== '–' && v1.toLowerCase() === v2.toLowerCase()
                      return (
                        <div key={n} className="flex items-baseline justify-between gap-3">
                          <span className="text-[13px] text-white/60">{label(n)}</span>
                          <span className="flex items-center gap-2 text-[15px] font-semibold capitalize text-white">
                            {label(v2)}
                            {v1 !== '–' && <span className={clsx('text-[11px] font-normal', same ? 'text-[#30D158]' : 'text-amber-300')}>{same ? 'agrees' : 'differs'}</span>}
                          </span>
                        </div>
                      )
                    })}
                  </div>
                )}
                <div className="rounded-xl bg-white/[0.04] p-3 text-[13px] leading-relaxed whitespace-pre-wrap text-white/70">{s2.text}</div>
              </div>
            )}
          </Card>
        </div>
      )}
    </div>
  )
}
