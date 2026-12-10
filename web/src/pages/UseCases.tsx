/* eslint-disable @typescript-eslint/no-explicit-any */
import clsx from 'clsx'
import { motion } from 'framer-motion'
import { Brain, ChevronDown, Gauge, Layers, Send, ShieldAlert, Sparkles, UserRound } from 'lucide-react'
import { useEffect, useMemo, useState } from 'react'
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { Badge, Card, CardHeader, Explainer, PageHeader, Spinner } from '../components/ui'
import { ACTION_COLORS, api, fmt } from '../lib/lib'

const PRIORITY: Record<string, string> = {
  Critical: 'bg-rose-400/15 text-rose-300',
  High: 'bg-amber-400/15 text-amber-300',
  Medium: 'bg-sky-400/15 text-sky-300',
  Low: 'bg-white/10 text-white/55',
}
const GATES = [
  { id: 'jev', label: 'JEV', color: '#34d399' },
  { id: 'laya', label: 'Laya', color: '#38bdf8' },
  { id: 'baseline', label: 'Retrieve then stop', color: '#94a3b8' },
] as const

export default function UseCases() {
  const [list, setList] = useState<any[]>([])
  const [ucId, setUcId] = useState<string>('')
  const [overview, setOverview] = useState<any>(null)
  const [qs, setQs] = useState<any>(null)
  const [evalData, setEvalData] = useState<any>(null)
  const [role, setRole] = useState('director')
  const [dept, setDept] = useState('')
  const [user, setUser] = useState('')
  const [gate, setGate] = useState<string>('jev')
  const [layaRouter, setLayaRouter] = useState(false)
  const [q, setQ] = useState('')
  const [res, setRes] = useState<any>(null)
  const [err, setErr] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [metric, setMetric] = useState<string>('')

  useEffect(() => {
    api<any[]>('/api/usecases')
      .then((l) => {
        setList(l)
        if (l.length) setUcId((cur) => cur || l[0].id)
      })
      .catch((e) => setErr(String(e.message ?? e)))
  }, [])

  const uc = useMemo(() => list.find((u) => u.id === ucId), [list, ucId])
  const meta = uc?.meta ?? {}
  const roles: string[] = uc?.roles ?? []
  const rmeta = meta.roles?.[role] ?? {}

  useEffect(() => {
    if (!ucId) return
    setOverview(null)
    setQs(null)
    setEvalData(null)
    setRes(null)
    setErr(null)
    setQ('')
    api(`/api/usecases/${ucId}/overview`).then(setOverview).catch((e) => setErr(String(e.message ?? e)))
    api(`/api/usecases/${ucId}/questions`).then(setQs).catch(() => {})
    api(`/api/usecases/${ucId}/evaluation`).then(setEvalData).catch(() => setEvalData(null))
    const first = list.find((u) => u.id === ucId)
    if (first) {
      setRole(first.roles[0])
      setDept('')
      setUser(first.sample_users?.[0]?.user_id ?? '')
    }
  }, [ucId]) // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (overview?.chart?.series?.length && !metric) setMetric(overview.chart.series[0].key)
  }, [overview]) // eslint-disable-line react-hooks/exhaustive-deps

  const presets: any[] = (qs?.questions ?? []).filter((x: any) => x.role === role)
  const groups: any[] = uc?.groups ?? []
  const layaOk = overview?.laya_installed !== false

  const run = async (text = q, over: Record<string, any> = {}) => {
    if (busy || text.trim().length < 3) return
    setBusy(true)
    setErr(null)
    try {
      const r = over.role ?? role
      const needsUser = !!meta.roles?.[r]?.needs_user
      const body = {
        question: text,
        role: r,
        dept: (over.dept ?? dept) || null,
        user_id: needsUser ? (over.user_id ?? user) || null : null,
        gate,
        laya_router: layaRouter,
      }
      setRes(await api(`/api/usecases/${ucId}/ask`, body))
    } catch (e: any) {
      setRes(null)
      setErr(String(e.message ?? e))
    } finally {
      setBusy(false)
    }
  }

  const pickPreset = (p: any) => {
    setQ(p.text)
    const d = p.dept ?? ''
    const u = p.user_id ?? user
    setDept(d)
    setUser(u)
    run(p.text, { role: p.role, dept: d, user_id: u })
  }

  const chartRows = overview?.chart?.rows ?? []
  const series = overview?.chart?.series ?? []
  const gk = overview?.chart?.group_key ?? 'group'

  return (
    <div>
      <PageHeader eyebrow="Use cases · decision layer for LLMs · no LLM needed" title="Turn questions about your data into decisions.">
        Pick a use case, pick who is asking, and ask. Records are retrieved with role-based filtering, then JEV (or Laya) decides each step of the
        analysis: search, calculate, compare, stop. The output is a list of concrete decisions with an owner and evidence.
      </PageHeader>

      <div className="mb-5 flex flex-wrap gap-2" role="tablist" aria-label="Use case">
        {list.map((u) => (
          <button
            key={u.id}
            role="tab"
            aria-selected={u.id === ucId}
            onClick={() => setUcId(u.id)}
            className={clsx(
              'rounded-xl border px-4 py-2 text-left text-[13px] transition-colors',
              u.id === ucId ? 'border-jev/50 bg-jev/[0.07] text-white' : 'border-white/10 bg-white/[0.03] text-white/60 hover:text-white',
            )}
          >
            <div className="font-semibold">{u.title}</div>
            <div className="font-mono text-[10px] text-white/35">{u.n_questions} presets · {u.roles.length} roles</div>
          </button>
        ))}
        {!list.length && !err && <Spinner />}
      </div>

      {uc && (
        <Card className="mb-5 border-amber-400/20">
          <div className="flex items-start gap-2.5 text-[12.5px] leading-relaxed text-amber-100/80">
            <ShieldAlert size={15} className="mt-0.5 shrink-0" />
            <div>
              <b>Roles are simulated.</b> You choose the role yourself, there is no login or authentication. This demo shows data filtering by role, not
              security. All data is synthetic. <b>Decisions are advisory:</b> a person must review before acting.
            </div>
          </div>
        </Card>
      )}

      {uc && <div className="mb-2 text-[13px] text-white/55">{uc.blurb}</div>}

      {overview && chartRows.length > 0 && (
        <Card className="mb-6">
          <CardHeader
            icon={<Layers size={14} />}
            title={`By ${String(meta.group_label ?? 'group').toLowerCase()}`}
            subtitle={overview.totals ? Object.entries(overview.totals).map(([k, v]) => `${v} ${k}`).join(' · ') : undefined}
            right={
              <div className="flex flex-wrap justify-end gap-1">
                {series.map((s: any) => (
                  <button
                    key={s.key}
                    onClick={() => setMetric(s.key)}
                    className={clsx('rounded-md border px-2 py-0.5 text-[11px]', metric === s.key ? 'border-jev/40 text-white' : 'border-white/10 text-white/45 hover:text-white')}
                  >
                    {s.label}
                  </button>
                ))}
              </div>
            }
          />
          <div className="h-[220px]">
            <ResponsiveContainer>
              <BarChart data={chartRows} margin={{ top: 8, right: 8, left: -12, bottom: 0 }}>
                <CartesianGrid stroke="rgba(255,255,255,0.06)" vertical={false} />
                <XAxis dataKey={gk} tick={{ fill: 'rgba(255,255,255,0.5)', fontSize: 11 }} axisLine={false} tickLine={false} />
                <YAxis tick={{ fill: 'rgba(255,255,255,0.4)', fontSize: 11 }} axisLine={false} tickLine={false} />
                <Tooltip contentStyle={{ background: '#0b0f14', border: '1px solid rgba(255,255,255,.12)', borderRadius: 10, fontSize: 12 }} cursor={{ fill: 'rgba(255,255,255,0.04)' }} />
                <Bar dataKey={metric || series[0]?.key} fill="#34d399" radius={[6, 6, 0, 0]} isAnimationActive={false} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </Card>
      )}

      {uc && (
        <Card className="mb-6">
          <CardHeader icon={<UserRound size={14} />} title="Who is asking?" subtitle={rmeta.sees ? `${rmeta.label ?? role} sees: ${rmeta.sees}` : undefined} />
          <div className="mb-3 flex flex-wrap gap-1.5">
            {roles.map((r) => (
              <button
                key={r}
                onClick={() => {
                  setRole(r)
                  setRes(null)
                  setErr(null)
                }}
                className={clsx('rounded-lg border px-3 py-1.5 text-[12.5px] capitalize', role === r ? 'border-jev/40 bg-jev/10 text-white' : 'border-white/10 bg-white/[0.03] text-white/55 hover:text-white')}
              >
                {meta.roles?.[r]?.label ?? r}
              </button>
            ))}
            {groups.length > 0 && (
              <select
                aria-label={meta.group_label ?? 'Group'}
                value={dept}
                onChange={(e) => setDept(e.target.value)}
                className="ml-auto rounded-lg border border-white/10 bg-ink-800 px-2.5 py-1.5 text-[12.5px] text-white/85 outline-none"
              >
                <option value="">{rmeta.needs_group ? `Pick a ${String(meta.group_label ?? 'group').toLowerCase()}` : `All ${String(meta.group_label ?? 'groups').toLowerCase()}s`}</option>
                {groups.map((g: any) => (
                  <option key={g.id} value={g.id}>
                    {g.id} · {g.name}
                  </option>
                ))}
              </select>
            )}
            {rmeta.needs_user && (
              <select aria-label={meta.user_label ?? 'User'} value={user} onChange={(e) => setUser(e.target.value)} className="rounded-lg border border-white/10 bg-ink-800 px-2.5 py-1.5 text-[12.5px] text-white/85 outline-none">
                {(uc.sample_users ?? []).map((u: any) => (
                  <option key={u.user_id} value={u.user_id}>
                    {u.user_id} · {u.group}
                  </option>
                ))}
              </select>
            )}
          </div>

          <div className="mb-2 flex flex-wrap gap-1.5">
            {presets.map((p) => (
              <button key={p.id} onClick={() => pickPreset(p)} title={p.intent_title} className={clsx('max-w-full truncate rounded-lg border px-2.5 py-1 text-[11.5px]', q === p.text ? 'border-jev/40 text-white' : 'border-white/10 bg-white/[0.03] text-white/55 hover:text-white')}>
                <span className="mr-1.5 rounded bg-white/[0.06] px-1 font-mono text-[9.5px] uppercase text-white/45">{p.intent_title}</span>
                {p.text}
              </button>
            ))}
          </div>
          <textarea
            value={q}
            onChange={(e) => setQ(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) {
                e.preventDefault()
                run()
              }
            }}
            rows={2}
            maxLength={500}
            aria-label="Your question"
            placeholder="Ask your own question, or pick a preset above. Ctrl+Enter runs it."
            className="mt-2 w-full resize-none rounded-xl border border-white/10 bg-ink-800 p-3 text-[14px] leading-relaxed text-white/90 outline-none focus:border-jev/50"
          />
          <div className="mt-3 flex flex-wrap items-center gap-3">
            <div className="flex gap-1 rounded-xl border border-white/10 p-0.5" role="radiogroup" aria-label="Who decides each step">
              {GATES.map((g) => {
                const off = g.id === 'laya' && !layaOk
                return (
                  <button key={g.id} role="radio" aria-checked={gate === g.id} disabled={off} title={off ? 'Laya is not installed (uv sync --extra laya)' : undefined} onClick={() => setGate(g.id)} className={clsx('rounded-lg px-3 py-1 text-[12px] disabled:opacity-40', gate === g.id ? 'bg-white/10 text-white' : 'text-white/50 hover:text-white')}>
                    {g.label}
                  </button>
                )
              })}
            </div>
            <label className={clsx('flex items-center gap-1.5 text-[12px] text-white/50', !layaOk && 'opacity-40')}>
              <input type="checkbox" checked={layaRouter} disabled={!layaOk} onChange={(e) => setLayaRouter(e.target.checked)} /> Route the question with Laya
            </label>
            <button onClick={() => run()} disabled={busy || q.trim().length < 3 || (rmeta.needs_group && !dept) || (rmeta.needs_user && !user)} className="ml-auto inline-flex items-center gap-2 rounded-xl bg-jev px-4 py-2 text-[13px] font-semibold text-ink-950 disabled:opacity-50">
              {busy ? <Spinner className="border-ink-950/30 border-t-ink-950" /> : <Send size={14} />} Decide
            </button>
          </div>
          {err && <div className="mt-3 rounded-lg border border-rose-400/30 bg-rose-400/5 p-3 text-[12.5px] text-rose-200">{err}</div>}
        </Card>
      )}

      {res && <Result res={res} />}
      {evalData && <Evaluation ev={evalData} />}
    </div>
  )
}

function Result({ res }: { res: any }) {
  const G = GATES.find((g) => g.id === res.gate)!
  const m = res.metrics
  return (
    <div className="mb-8 space-y-5">
      <Card>
        <CardHeader
          icon={<Sparkles size={14} />}
          title={res.intent.title}
          subtitle={`Routed by ${res.intent.router}${res.dept ? ` · scope ${res.dept}` : ''}`}
          right={<Badge>{G.label}</Badge>}
        />
        {res.scope_note && (
          <div
            className={
              res.scope_note.startsWith('Ignored')
                ? 'mb-3 rounded-lg border border-amber-400/30 bg-amber-400/[0.08] px-3 py-2 text-[12.5px] text-amber-100/90'
                : 'mb-3 rounded-lg border border-sky-400/25 bg-sky-400/[0.06] px-3 py-2 text-[12.5px] text-sky-100/85'
            }
          >
            {res.scope_note.startsWith('Ignored') ? 'Not shown: ' : ''}
            {res.scope_note} The results below cover {res.dept ?? 'everything this role can see'}.
          </div>
        )}
        <p className="text-[14px] leading-relaxed text-white/85">{res.summary}</p>
        {res.phrased && <p className="mt-2 text-[13px] italic text-white/60">{res.phrased}</p>}
        <div className="mt-4 grid grid-cols-2 gap-2 sm:grid-cols-5">
          {[
            ['Steps', String(m.decisions_made)],
            ['Deciding', fmt.ms(m.decision_ms)],
            ['Coverage', fmt.pct(m.coverage, 0)],
            ['Confidence', m.min_confidence == null ? '–' : fmt.pct(m.min_confidence, 0)],
            ['Records visible', String(res.visible_passages)],
          ].map(([k, v]) => (
            <div key={k} className="rounded-lg bg-white/[0.04] px-3 py-2">
              <div className="text-[10px] uppercase tracking-wider text-white/35">{k}</div>
              <div className="font-mono text-[15px] text-white/90">{v}</div>
            </div>
          ))}
        </div>
        <div className="mt-3 text-[11.5px] text-white/40">{res.advisory}</div>
      </Card>

      {res.decisions.length > 0 && (
        <div className="grid gap-3 lg:grid-cols-2">
          {res.decisions.map((d: any, i: number) => (
            <motion.div key={i} initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: i * 0.06 }} className="card p-5">
              <div className="mb-2 flex items-center gap-2">
                <span className={clsx('rounded px-1.5 py-0.5 text-[10.5px] font-bold uppercase', PRIORITY[d.priority])}>{d.priority}</span>
                <span className="font-mono text-[11px] text-white/40">{d.count} record{d.count === 1 ? '' : 's'}</span>
              </div>
              <div className="text-[15px] font-semibold leading-snug text-white">{d.action}</div>
              <div className="mt-1 text-[12.5px] text-white/60">For: {d.target}</div>
              <div className="text-[12.5px] text-white/60">Who acts: {d.owner}</div>
              {d.detail && <div className="mt-1.5 text-[12px] text-white/45">{d.detail}</div>}
              {d.evidence_ids?.length > 0 && (
                <div className="mt-3 flex flex-wrap gap-1">
                  {d.evidence_ids.map((id: string) => (
                    <span key={id} className="rounded bg-white/[0.06] px-1.5 py-0.5 font-mono text-[10.5px] text-white/55">{id}</span>
                  ))}
                  {d.count > d.evidence_ids.length && <span className="px-1 text-[10.5px] text-white/35">+{d.count - d.evidence_ids.length} more</span>}
                </div>
              )}
            </motion.div>
          ))}
        </div>
      )}

      {res.breakdown?.length > 1 && (
        <Card>
          <CardHeader title="Compared across groups" subtitle={res.breakdown[0].label} />
          <div className="h-[170px]">
            <ResponsiveContainer>
              <BarChart data={res.breakdown} margin={{ top: 4, right: 8, left: -12, bottom: 0 }}>
                <CartesianGrid stroke="rgba(255,255,255,0.06)" vertical={false} />
                <XAxis dataKey="group" tick={{ fill: 'rgba(255,255,255,0.5)', fontSize: 11 }} axisLine={false} tickLine={false} />
                <YAxis tick={{ fill: 'rgba(255,255,255,0.4)', fontSize: 11 }} axisLine={false} tickLine={false} />
                <Tooltip contentStyle={{ background: '#0b0f14', border: '1px solid rgba(255,255,255,.12)', borderRadius: 10, fontSize: 12 }} />
                <Bar dataKey="value" fill="#38bdf8" radius={[6, 6, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </Card>
      )}

      <Card>
        <CardHeader icon={<Brain size={14} />} title="How the controller got there" subtitle={`${G.label} chose each step from 15 live numbers about the run`} />
        <ol className="space-y-2">
          {res.steps.map((s: any, i: number) => (
            <li key={i} className="rounded-lg border border-white/[0.07] bg-white/[0.02] p-2.5">
              <div className="flex flex-wrap items-center gap-2">
                <span className="font-mono text-[10.5px] text-white/30">{i + 1}</span>
                <span className="rounded px-1.5 py-0.5 font-mono text-[11px] font-bold" style={{ background: `${ACTION_COLORS[s.action] ?? '#94a3b8'}22`, color: ACTION_COLORS[s.action] ?? '#94a3b8' }}>{s.action}</span>
                {s.confidence != null && s.source !== 'guard' && <span className="font-mono text-[10.5px] text-white/50">{fmt.pct(s.confidence, 0)} sure</span>}
                <span className="ml-auto font-mono text-[10.5px] text-white/40">{fmt.ms(s.decide_ms ?? 0)}</span>
                {!s.productive && <span className="rounded bg-amber-400/10 px-1.5 py-0.5 text-[10px] text-amber-300">no progress</span>}
              </div>
              {s.note && <div className="mt-1.5 text-[12px] text-white/55">{s.note}</div>}
              {s.why?.length > 0 && <div className="mt-1 text-[11px] text-white/35">Why: {s.why.map((w: any) => w.feature.replace(/_/g, ' ')).join(' · ')}</div>}
            </li>
          ))}
        </ol>
        {res.evidence.length > 0 && (
          <details className="mt-4 group">
            <summary className="flex cursor-pointer items-center gap-1 text-[12.5px] text-white/60 hover:text-white">
              <ChevronDown size={14} className="transition-transform group-open:rotate-180" /> {res.evidence.length} retrieved record(s), visible to this role only
            </summary>
            <div className="mt-2 space-y-1.5">
              {res.evidence.map((e: any) => (
                <div key={e.id} className="rounded-lg bg-white/[0.03] p-2.5 text-[12px] leading-snug text-white/60">
                  <span className="mr-2 font-mono text-[10.5px] text-white/35">{e.id}</span>
                  {e.text}
                </div>
              ))}
            </div>
          </details>
        )}
      </Card>
    </div>
  )
}

function Evaluation({ ev }: { ev: any }) {
  const rows = Object.entries(ev.gates ?? {}) as [string, any][]
  const weak = Object.entries(ev.by_intent ?? {})
    .filter(([, v]: any) => (v.jev?.perfect ?? 1) < 1)
    .map(([k]) => k.replace(/_/g, ' '))
  return (
    <Card>
      <CardHeader
        icon={<Gauge size={14} />}
        title="Measured on this use case"
        subtitle={`${ev.meta.n_questions} preset questions against a rule-based reference · ${String(ev.meta.generated_at).slice(0, 10)}`}
      />
      <div className="overflow-x-auto">
        <table className="w-full text-left text-[12.5px]">
          <thead>
            <tr className="text-white/40">
              <th className="py-2 pr-3 font-medium">Who decides</th>
              <th className="py-2 pr-3 text-right font-medium">Correct decisions</th>
              <th className="py-2 pr-3 text-right font-medium">Expected path</th>
              <th className="py-2 pr-3 text-right font-medium">Steps</th>
              <th className="py-2 pr-3 text-right font-medium">Median deciding</th>
              <th className="py-2 pr-3 text-right font-medium">Confidence</th>
            </tr>
          </thead>
          <tbody>
            {rows.map(([g, s]) => (
              <tr key={g} className="border-t border-white/[0.06] text-white/80">
                <td className="py-2 pr-3 font-medium">{GATES.find((x) => x.id === g)?.label ?? g}</td>
                <td className="py-2 pr-3 text-right font-mono">{fmt.pct(s.perfect_rate, 0)}</td>
                <td className="py-2 pr-3 text-right font-mono">{fmt.pct(s.exact_path_rate, 0)}</td>
                <td className="py-2 pr-3 text-right font-mono">{s.mean_steps}</td>
                <td className="py-2 pr-3 text-right font-mono">{fmt.ms(s.median_decision_ms)}</td>
                <td className="py-2 pr-3 text-right font-mono">{s.mean_min_confidence == null ? '–' : fmt.pct(s.mean_min_confidence, 0)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <Explainer title="Read this honestly">
        JEV was trained on {ev.meta.jev_trained_on}. Here it transfers well but not perfectly
        {weak.length ? `: it missed the comparison step on ${weak.join(' and ')}` : ''}. Laya, used zero-shot as the step controller, tends to stop at once, so it
        computes nothing; its strength is routing the question ({ev.router.laya ? fmt.pct(ev.router.laya.accuracy, 0) : 'n/a'} vs {fmt.pct(ev.router.rules.accuracy, 0)} for plain
        keywords on {ev.router.n} phrasings). "Retrieve then stop" is what a plain RAG pipeline does: it finds records but never runs the analysis. These
        are results on synthetic data with a rule-based reference, not a claim about real institutions.
      </Explainer>
    </Card>
  )
}
