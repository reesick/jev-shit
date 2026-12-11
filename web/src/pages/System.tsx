/* eslint-disable @typescript-eslint/no-explicit-any */
import { RefreshCw } from 'lucide-react'
import { useEffect, useState } from 'react'
import { useLab } from '../App'
import { useActivity } from '../components/chrome'
import { Card, GroupList, PageHeader } from '../components/ui'
import { api, clock, llmInfo, modelShort, parseServerTime } from '../lib/lib'

function ago(iso: string | null) {
  if (!iso) return 'never'
  const t = parseServerTime(iso, Date.now())
  if (t === null) return iso
  const s = Math.max(0, Math.round((Date.now() - t) / 1000))
  return s < 60 ? `${s}s ago` : s < 3600 ? `${Math.round(s / 60)} min ago` : `${Math.round(s / 3600)} h ago`
}
const ms = (v: number | null | undefined) => (v === null || v === undefined ? '–' : `${v >= 100 ? Math.round(v) : v.toFixed(1)} ms`)

export default function System() {
  const { health, modelState } = useLab()
  const { recent } = useActivity()
  const llm = llmInfo(health)
  const features: { jev?: boolean; laya?: boolean; llm_mode?: string } | undefined = health?.features
  const { status, unavailable, loading } = modelState
  const [paths, setPaths] = useState<any>(null)
  useEffect(() => {
    api('/api/system/paths').then(setPaths).catch(() => setPaths(null))
  }, [])

  return (
    <div>
      <PageHeader eyebrow="System" title="System" right={
        <button onClick={modelState.refresh} className="inline-flex items-center gap-2 rounded-full bg-white/[0.08] px-4 py-2 text-[13px] font-medium text-white/80 transition hover:bg-white/[0.14]">
          <RefreshCw size={14} /> Refresh
        </button>
      }>
        What is loaded, what it costs, and how long recent calls took.
      </PageHeader>

      <h2 className="mb-3 px-1 text-[13px] font-medium text-white/60">Switches</h2>
      <GroupList className="mb-2">
        <Row k="JEV gate" v={<Dot ok={features?.jev !== false} text={features?.jev === false ? 'Off' : 'On'} />} />
        <Row k="Laya" v={<Dot ok={features?.laya !== false} text={features?.laya === false ? 'Off' : 'On'} />} />
        <Row k="LLM" v={<Dot ok={features?.llm_mode !== 'template'} text={features?.llm_mode === 'template' ? 'Paused (templates)' : 'Live'} />} />
      </GroupList>
      <p className="mb-8 px-1 text-[13px] text-white/40">
        Set in <code className="font-mono">.env</code>: <code className="font-mono">JEV_ENABLE_JEV</code>,{' '}
        <code className="font-mono">JEV_ENABLE_LAYA</code> (yes or no) and <code className="font-mono">JEV_LLM_MODE</code> (live or template),
        then restart the server.
      </p>

      <h2 className="mb-3 px-1 text-[13px] font-medium text-white/60">Where everything lives</h2>
      {paths ? (
        <GroupList className="mb-8">
          <PathRow k="Database (SQLite)" path={paths.database.path} meta={`${paths.database.size_mb} MB`} />
          {Object.entries(paths.database.tables as Record<string, Record<string, number>>).map(([g, t]) => (
            <div key={g} className="px-5 py-3 text-[13px]">
              <div className="text-white/80">{g === 'knowledge_base' ? 'RAG knowledge base' : g}</div>
              <div className="mt-0.5 font-mono text-[12px] text-white/45">
                {Object.entries(t).map(([n, c]) => `${g === 'knowledge_base' ? n : `${g}__${n}`} (${c.toLocaleString()})`).join(' · ')}
              </div>
            </div>
          ))}
          {paths.models.map((m: any) => (
            <PathRow key={m.name} k={m.name} path={m.path} meta={[m.size_mb !== null ? `${m.size_mb} MB` : null, m.enabled ? 'on' : 'off'].filter(Boolean).join(' · ')} />
          ))}
          <PathRow k="RAG index" path={paths.rag.index} />
          <PathRow k="Experiment results" path={paths.results} />
        </GroupList>
      ) : (
        <Card className="mb-8 text-[15px] text-white/60">Loading paths…</Card>
      )}

      <h2 className="mb-3 px-1 text-[13px] font-medium text-white/60">Language model</h2>
      <GroupList className="mb-8">
        <Row k="Status" v={<Dot ok={llm.up && llm.provider !== 'template'} text={llm.provider === 'template' ? 'Paused' : llm.up ? 'Ready' : 'Offline'} />} />
        <Row k="Provider" v={llm.provider ? (llm.provider === 'groq' ? 'Groq' : llm.provider === 'template' ? 'Templates (no LLM calls)' : llm.provider) : '–'} />
        <Row k="Model" v={llm.provider === 'template' ? '–' : llm.model ? `${modelShort(llm.model)} · ${llm.model}` : '–'} />
        <Row k="Available" v={llm.models.length ? String(llm.models.length) : '0'} />
      </GroupList>

      <h2 className="mb-3 px-1 text-[13px] font-medium text-white/60">Decision models</h2>
      {status ? (
        <GroupList className="mb-8">
          {status.models.map((m) => (
            <div key={m.id} className="flex flex-wrap items-center gap-x-5 gap-y-1 px-5 py-4">
              <div className="min-w-[180px] flex-1">
                <div className="text-[15px] font-medium text-white">{m.label}</div>
                <div className="text-[13px] text-white/50">{m.kind}</div>
              </div>
              <span className="min-w-[110px]"><Dot ok={m.loaded} text={m.loaded ? "Loaded" : "Not loaded"} /></span>
              <Stat k="Load" v={ms(m.load_ms)} />
              <Stat k="Calls" v={String(m.calls)} />
              <Stat k="Avg" v={ms(m.avg_ms)} />
              <Stat k="Last used" v={ago(m.last_used_at)} />
            </div>
          ))}
        </GroupList>
      ) : (
        <Card className="mb-8 text-[15px] text-white/60">
          {loading ? 'Checking models…' : unavailable ? 'Model status unavailable. The server has no /api/models/status yet; everything else keeps working.' : 'Model status unavailable.'}
        </Card>
      )}

      <h2 className="mb-3 px-1 text-[13px] font-medium text-white/60">Recent calls</h2>
      {recent.length ? (
        <GroupList>
          {recent.map((r) => {
            const bad = r.status === 'error' || (typeof r.status === 'number' && r.status >= 400)
            const tin = parseServerTime(r.receivedAt, r.startedAt) ?? r.startedAt
            const tout = parseServerTime(r.respondedAt, r.endedAt) ?? r.endedAt
            return (
              <div key={r.id} className="px-5 py-3.5">
                <div className="flex items-baseline gap-3">
                  <span className={bad ? 'text-[#FF453A]' : 'text-white'}>
                    <span className="text-[15px] font-medium">{r.label}</span>
                  </span>
                  <span className="truncate font-mono text-[12px] text-white/40">{r.method} {r.path}</span>
                  <span className="ml-auto font-mono text-[15px] font-semibold tabular-nums text-white">{Math.round(Math.max(r.clientMs, r.serverMs ?? 0))} ms</span>
                </div>
                <div className="mt-1 flex flex-wrap gap-x-4 font-mono text-[12px] text-white/50">
                  <span>in {clock(tin)}</span>
                  <span>out {clock(tout)}</span>
                  {r.serverMs !== undefined ? <span>server {Math.round(r.serverMs)}</span> : <span>server n/a</span>}
                  {Object.entries(r.parts).filter(([k]) => k !== 'app').map(([k, v]) => (
                    <span key={k}>{k.replace('_', ' ')} {Math.round(v)}</span>
                  ))}
                  <span className={bad ? 'text-[#FF453A]' : ''}>{String(r.status)}</span>
                </div>
              </div>
            )
          })}
        </GroupList>
      ) : (
        <Card className="text-[15px] text-white/60">No calls yet this session.</Card>
      )}
    </div>
  )
}

function PathRow({ k, path, meta }: { k: string; path: string; meta?: string }) {
  return (
    <div className="px-5 py-3">
      <div className="flex items-baseline justify-between gap-4 text-[15px]">
        <span className="text-white">{k}</span>
        {meta && <span className="shrink-0 text-[13px] text-white/50">{meta}</span>}
      </div>
      <div className="mt-0.5 select-all break-all font-mono text-[12px] text-white/45">{path}</div>
    </div>
  )
}
function Row({ k, v }: { k: string; v: React.ReactNode }) {
  return (
    <div className="flex items-center justify-between gap-4 px-5 py-3.5 text-[15px]">
      <span className="text-white">{k}</span>
      <span className="text-right text-white/60">{v}</span>
    </div>
  )
}
function Stat({ k, v }: { k: string; v: string }) {
  return (
    <div className="min-w-[64px] text-right">
      <div className="font-mono text-[14px] tabular-nums text-white">{v}</div>
      <div className="text-[12px] text-white/40">{k}</div>
    </div>
  )
}
function Dot({ ok, text }: { ok: boolean; text: string }) {
  return (
    <span className="inline-flex items-center gap-2 text-[14px] text-white/80">
      <span className={`h-2 w-2 rounded-full ${ok ? 'bg-[#30D158]' : 'bg-white/30'}`} />
      {text}
    </span>
  )
}
