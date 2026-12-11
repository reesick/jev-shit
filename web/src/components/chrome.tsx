import clsx from 'clsx'
import { AnimatePresence, motion } from 'framer-motion'
import { useEffect, useRef, useState, useSyncExternalStore } from 'react'
import { activityStore, api, timingLine } from '../lib/lib'
import { SPRING } from './ui'

export function useActivity() {
  return useSyncExternalStore(activityStore.subscribe, activityStore.get)
}

function useReducedMotion() {
  const [r, setR] = useState(() => (typeof window !== 'undefined' ? window.matchMedia('(prefers-reduced-motion: reduce)').matches : false))
  useEffect(() => {
    const m = window.matchMedia('(prefers-reduced-motion: reduce)')
    const f = () => setR(m.matches)
    m.addEventListener('change', f)
    return () => m.removeEventListener('change', f)
  }, [])
  return r
}

/** Thin bar fixed at the very top. Indeterminate shimmer while any API call is in flight,
 *  then completes to 100% and fades. A small glass chip names what is running. */
export function LoadingBar() {
  const { inflight } = useActivity()
  const reduce = useReducedMotion()
  const running = inflight.length > 0
  const [phase, setPhase] = useState<'idle' | 'run' | 'done'>('idle')
  const [pct, setPct] = useState(0)
  const [elapsed, setElapsed] = useState(0)
  const shown = useRef<{ label: string; n: number; start: number }>({ label: '', n: 0, start: 0 })
  const timers = useRef<number[]>([])

  // Prefer a "real" model call over the housekeeping calls for the label.
  const main = inflight.find((i) => !/health|models\/status|results|domains/.test(i.path)) ?? inflight[0]
  if (running && main) shown.current = { label: main.label, n: inflight.length, start: main.startedAt }

  useEffect(() => {
    timers.current.forEach(clearTimeout)
    timers.current = []
    if (running) {
      setPhase('run')
      setPct(0)
      // next frame: ease toward 88% slowly so long model calls still look alive
      const t = window.setTimeout(() => setPct(88), 30)
      timers.current.push(t)
    } else if (phase === 'run') {
      setPct(100)
      setPhase('done')
      timers.current.push(window.setTimeout(() => setPhase('idle'), reduce ? 400 : 650))
    }
    return () => timers.current.forEach(clearTimeout)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [running])

  useEffect(() => {
    if (!running) return
    const t = window.setInterval(() => setElapsed(Date.now() - shown.current.start), 100)
    return () => clearInterval(t)
  }, [running])

  const visible = phase !== 'idle'
  const slow = running && elapsed > 150
  return (
    <>
      <div
        role="progressbar"
        aria-label="Request in progress"
        aria-hidden={!visible}
        className="pointer-events-none fixed inset-x-0 top-0 z-[100] h-[3px]"
        style={{ opacity: visible ? 1 : 0, transition: `opacity ${phase === 'done' ? 450 : 120}ms ease ${phase === 'done' ? 200 : 0}ms` }}
      >
        <div
          className="relative h-full overflow-hidden bg-white"
          style={{
            width: `${pct}%`,
            boxShadow: '0 0 12px rgba(255,255,255,0.7)',
            transition: reduce ? 'none' : phase === 'done' ? 'width 220ms cubic-bezier(0.22,1,0.36,1)' : 'width 9s cubic-bezier(0.05,0.7,0.2,1)',
          }}
        >
          {!reduce && phase === 'run' && (
            <div className="bar-shimmer absolute inset-y-0 left-0 w-1/3 bg-gradient-to-r from-transparent via-black/35 to-transparent" />
          )}
        </div>
      </div>
      <AnimatePresence>
        {running && slow && (
          <motion.div
            initial={{ opacity: 0, y: -8, filter: 'blur(4px)' }}
            animate={{ opacity: 1, y: 0, filter: 'blur(0px)' }}
            exit={{ opacity: 0, y: -6, filter: 'blur(4px)' }}
            transition={SPRING}
            className="glass pointer-events-none fixed left-1/2 top-4 z-[99] flex -translate-x-1/2 items-center lg:left-auto lg:right-8 lg:translate-x-0 gap-2.5 rounded-full px-4 py-2 text-[13px] font-medium text-white"
          >
            <span className={clsx('h-1.5 w-1.5 rounded-full bg-white', !reduce && 'pulse-dot')} />
            <span>{shown.current.label}</span>
            {shown.current.n > 1 && <span className="text-white/50">+{shown.current.n - 1}</span>}
            <span className="font-mono text-[12px] text-white/50">{(elapsed / 1000).toFixed(1)}s</span>
          </motion.div>
        )}
      </AnimatePresence>
    </>
  )
}

/** One-line timing of the most recent call: "in 12:01:03.120 -> out 12:01:03.980 · 860 ms (server 812, ...)". */
export function TimingChip({ className }: { className?: string }) {
  const { last } = useActivity()
  if (!last) return null
  const t = timingLine(last)
  return (
    <div className={clsx('flex flex-wrap items-center gap-x-2 gap-y-0.5 font-mono text-[12px] text-white/50', className)} title={last.path}>
      <span className={clsx('h-1.5 w-1.5 rounded-full', last.status === 'error' || (typeof last.status === 'number' && last.status >= 400) ? 'bg-[#FF453A]' : 'bg-[#30D158]')} />
      <span className="font-sans font-medium text-white/70">{last.label}</span>
      <span>{t.text}</span>
      <span>{t.detail}</span>
    </div>
  )
}

/* ---------- model status ---------- */

export type ModelRow = {
  id: string
  kind: string
  label: string
  loaded: boolean
  load_ms: number | null
  calls: number
  avg_ms: number | null
  last_used_at: string | null
}
export type ModelStatus = {
  models: ModelRow[]
  llm: { provider: string | null; model: string | null; configured: boolean }
}
export type ModelState = { status: ModelStatus | null; unavailable: boolean; loading: boolean }

export function useModelStatus(): ModelState & { refresh: () => void } {
  const [state, setState] = useState<ModelState>({ status: null, unavailable: false, loading: true })
  const { doneTick, last } = useActivity()
  const refresh = () => {
    api<ModelStatus>('/api/models/status', undefined, { quiet: true })
      .then((s) => setState({ status: s, unavailable: false, loading: false }))
      .catch((e) => setState((p) => ({ status: p.status, unavailable: /^404/.test(String(e.message ?? e)) || !p.status, loading: false })))
  }
  useEffect(() => {
    refresh()
    const t = window.setInterval(refresh, 30000)
    return () => clearInterval(t)
  }, [])
  // After any model-using call finishes, counters have changed.
  useEffect(() => {
    if (last && /^\/api\/(ask|decide|race|predict|laya|prompt|usecases)/.test(last.path)) refresh()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [doneTick])
  return { ...state, refresh }
}
