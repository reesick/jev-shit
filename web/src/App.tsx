import clsx from 'clsx'
import { AnimatePresence, MotionConfig, motion } from 'framer-motion'
import {
  Activity,
  BookOpen,
  Brain,
  ChevronDown,
  Cpu,
  FlaskConical,
  GraduationCap,
  HeartPulse,
  LayoutDashboard,
  Megaphone,
  MessagesSquare,
  MoreHorizontal,
  SlidersHorizontal,
  Sparkles,
  Swords,
  Target,
  Zap,
  type LucideIcon,
} from 'lucide-react'
import { createContext, useCallback, useContext, useEffect, useState } from 'react'
import { LoadingBar, TimingChip, useModelStatus, type ModelState } from './components/chrome'
import { SPRING, Spinner } from './components/ui'
import { api, llmInfo, type Results } from './lib/lib'
import Ablations from './pages/Ablations'
import AskJev from './pages/AskJev'
import Calibration from './pages/Calibration'
import Explain from './pages/Explain'
import Frontier from './pages/Frontier'
import LayaLab from './pages/LayaLab'
import Methodology from './pages/Methodology'
import Overview from './pages/Overview'
import PromptLayer from './pages/PromptLayer'
import Race from './pages/Race'
import System from './pages/System'
import System1 from './pages/System1'
import UseCases from './pages/UseCases'
import ResultsPage from './pages/Results'

export type Health = {
  results_ready: boolean
  generated_at: string | null
  llm?: { up: boolean; provider: 'groq' | 'template' | null; model: string | null; models: string[] }
  experiment_running: boolean
}

type LabCtx = { results: Results; health: Health | null; reload: () => void; modelState: ModelState & { refresh: () => void } }
const Ctx = createContext<LabCtx>({
  results: null,
  health: null,
  reload: () => {},
  modelState: { status: null, unavailable: false, loading: true, refresh: () => {} },
})
export const useLab = () => useContext(Ctx)

type NavItem = { id: string; label: string; short?: string; icon: LucideIcon }
// Product pages first; research / evidence pages are collapsed under one group.
const PRODUCT: NavItem[] = [
  { id: 'system1', label: 'System 1', short: 'Sys 1', icon: Zap },
  { id: 'institution', label: 'College', short: 'College', icon: GraduationCap },
  { id: 'marketing', label: 'Marketing', short: 'Market', icon: Megaphone },
  { id: 'healthcare', label: 'Hospital', short: 'Hospital', icon: HeartPulse },
  { id: 'prompt', label: 'Prompt Layer', short: 'Prompt', icon: Sparkles },
  { id: 'ask', label: 'Ask JEV', short: 'Ask', icon: MessagesSquare },
  { id: 'laya', label: 'Laya Lab', short: 'Laya', icon: Brain },
]
const USE_CASES = new Set(['institution', 'marketing', 'healthcare'])
const RESEARCH: NavItem[] = [
  { id: 'overview', label: 'Overview', icon: LayoutDashboard },
  { id: 'race', label: 'Live Race', icon: Swords },
  { id: 'results', label: 'Results', icon: Activity },
  { id: 'frontier', label: 'Escalation Frontier', icon: SlidersHorizontal },
  { id: 'calibration', label: 'Calibration', icon: Target },
  { id: 'explain', label: 'Explainability', icon: Brain },
  { id: 'ablations', label: 'Ablations', icon: FlaskConical },
  { id: 'method', label: 'Methodology', icon: BookOpen },
]
const SYSTEM: NavItem = { id: 'system', label: 'System', icon: Cpu }
const ALL = [...PRODUCT, ...RESEARCH, SYSTEM]
const NEEDS_RESULTS = new Set(['race', ...RESEARCH.map((n) => n.id)])
type PageId = string

function usePage(): [PageId, (p: PageId) => void] {
  const read = () => {
    const id = window.location.hash.replace('#/', '')
    return ALL.some((n) => n.id === id) ? id : 'institution'
  }
  const [page, setPage] = useState<PageId>(read)
  useEffect(() => {
    const f = () => {
      setPage(read())
      window.scrollTo({ top: 0 })
    }
    window.addEventListener('hashchange', f)
    return () => window.removeEventListener('hashchange', f)
  }, [])
  return [
    page,
    (p) => {
      window.location.hash = `/${p}`
      window.scrollTo({ top: 0 })
    },
  ]
}

export function navigate(p: PageId) {
  window.location.hash = `/${p}`
  window.scrollTo({ top: 0 })
}

export default function App() {
  const [page, setPage] = usePage()
  const [results, setResults] = useState<Results>(null)
  const [health, setHealth] = useState<Health | null>(null)
  const [error, setError] = useState<string | null>(null)
  const modelState = useModelStatus()

  const reload = useCallback(() => {
    api<Health>('/api/health')
      .then((h) => {
        setHealth(h)
        if (h.results_ready) return api('/api/results').then(setResults)
      })
      .catch((e) => setError(String(e)))
  }, [])
  useEffect(reload, [reload])

  const needs = NEEDS_RESULTS.has(page)
  const body = (() => {
    if (needs && !results) {
      return error ? null : (
        <div className="grid h-[50vh] place-items-center text-white/60">
          <div className="flex items-center gap-3 text-[15px]">
            <Spinner /> {health && !health.results_ready ? 'No results yet. Run the experiment in Methodology.' : 'Loading…'}
          </div>
        </div>
      )
    }
    return (
      <>
        {page === 'overview' && <Overview />}
        {page === 'race' && <Race />}
        {page === 'results' && <ResultsPage />}
        {page === 'frontier' && <Frontier />}
        {page === 'calibration' && <Calibration />}
        {page === 'explain' && <Explain />}
        {page === 'ablations' && <Ablations />}
        {page === 'ask' && <AskJev />}
        {page === 'laya' && <LayaLab />}
        {USE_CASES.has(page) && <UseCases id={page} />}
        {page === 'prompt' && <PromptLayer />}
        {page === 'method' && <Methodology />}
        {page === 'system' && <System />}
        {page === 'system1' && <System1 />}
      </>
    )
  })()

  return (
    <MotionConfig reducedMotion="user">
      <Ctx.Provider value={{ results, health, reload, modelState }}>
        <LoadingBar />
        <div className="flex min-h-screen">
          <Sidebar page={page} setPage={setPage} health={health} />
          <main className="min-w-0 flex-1">
            <MobileTop health={health} />
            <div className="mx-auto max-w-[1200px] px-5 pb-36 pt-6 lg:px-12 lg:pb-16 lg:pt-10">
              <div className="mb-6 min-h-[18px]">
                <TimingChip />
              </div>
              {error && (
                <div className="card mb-8 border-[#FF453A]/30 p-5 text-[15px] text-[#ffb3ae]">
                  Cannot reach the JEV Lab API ({error}). Start it with <code className="font-mono">uv run jev-lab</code>.
                </div>
              )}
              <AnimatePresence mode="wait" initial={false}>
                <motion.div
                  key={page}
                  initial={{ opacity: 0, y: 10, filter: 'blur(6px)' }}
                  animate={{ opacity: 1, y: 0, filter: 'blur(0px)', transition: { duration: 0.35, ease: [0.22, 1, 0.36, 1] } }}
                  exit={{ opacity: 0, filter: 'blur(4px)', transition: { duration: 0.12 } }}
                >
                  {body}
                </motion.div>
              </AnimatePresence>
            </div>
          </main>
        </div>
        <CapsuleBar page={page} setPage={setPage} />
      </Ctx.Provider>
    </MotionConfig>
  )
}

function LlmStatus({ health, className }: { health: Health | null; className?: string }) {
  const l = llmInfo(health)
  const prov = l.provider === 'groq' ? 'Groq' : ''
  const paused = l.provider === 'template'
  const text = !health
    ? 'connecting'
    : paused
      ? 'LLM paused · templates'
      : l.up
        ? [l.name.split(' · ')[0], prov, 'ready'].filter(Boolean).join(' · ')
        : 'LLM offline'
  return (
    <div className={clsx('flex items-center gap-2 text-[13px] text-white/60', className)}>
      <span className={clsx('h-2 w-2 shrink-0 rounded-full', paused ? 'bg-[#FF9F0A]' : l.up ? 'bg-[#30D158]' : 'bg-white/30')} />
      <span className="truncate">{text}</span>
    </div>
  )
}

function NavButton({ n, page, setPage }: { n: NavItem; page: PageId; setPage: (p: PageId) => void }) {
  const Icon = n.icon
  const active = page === n.id
  return (
    <button
      onClick={() => setPage(n.id)}
      className={clsx(
        'relative flex w-full items-center gap-3 rounded-full px-4 py-2.5 text-left text-[15px] transition-colors',
        active ? 'font-semibold text-white' : 'text-white/60 hover:text-white',
      )}
    >
      {active && <motion.span layoutId="nav-lens" className="absolute inset-0 rounded-full bg-white/[0.12]" transition={SPRING} />}
      <Icon size={18} className="relative shrink-0" />
      <span className="relative">{n.label}</span>
    </button>
  )
}

function ResearchGroup({ page, setPage }: { page: PageId; setPage: (p: PageId) => void }) {
  const inside = RESEARCH.some((n) => n.id === page)
  const [open, setOpen] = useState(inside)
  useEffect(() => {
    if (inside) setOpen(true)
  }, [inside])
  return (
    <div>
      <button
        onClick={() => setOpen((o) => !o)}
        aria-expanded={open}
        className="flex w-full items-center gap-3 rounded-full px-4 py-2.5 text-left text-[15px] text-white/60 transition-colors hover:text-white"
      >
        <FlaskConical size={18} />
        <span>Research</span>
        <ChevronDown size={16} className={clsx('ml-auto transition-transform duration-300', open && 'rotate-180')} />
      </button>
      <AnimatePresence initial={false}>
        {open && (
          <motion.div
            initial={{ height: 0, opacity: 0 }}
            animate={{ height: 'auto', opacity: 1 }}
            exit={{ height: 0, opacity: 0 }}
            transition={{ duration: 0.3, ease: [0.22, 1, 0.36, 1] }}
            className="overflow-hidden"
          >
            <div className="ml-3 border-l border-[#38383A] pl-2 pt-1">
              {RESEARCH.map((n) => (
                <NavButton key={n.id} n={n} page={page} setPage={setPage} />
              ))}
            </div>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  )
}

function Sidebar({ page, setPage, health }: { page: PageId; setPage: (p: PageId) => void; health: Health | null }) {
  return (
    <aside className="sticky top-0 hidden h-screen w-[264px] shrink-0 flex-col px-4 pb-6 pt-8 lg:flex">
      <div className="mb-8 px-4">
        <div className="text-[22px] font-bold tracking-[-0.03em] text-white">JEV Lab</div>
        <div className="text-[13px] text-white/50">One decision at a time.</div>
      </div>
      <nav className="flex-1 space-y-0.5 overflow-y-auto">
        {PRODUCT.map((n) => (
          <NavButton key={n.id} n={n} page={page} setPage={setPage} />
        ))}
        <div className="h-4" />
        <ResearchGroup page={page} setPage={setPage} />
      </nav>
      <div className="space-y-1">
        <NavButton n={SYSTEM} page={page} setPage={setPage} />
        <LlmStatus health={health} className="px-4 pt-2" />
      </div>
    </aside>
  )
}

function MobileTop({ health }: { health: Health | null }) {
  return (
    <div className="flex items-center justify-between px-5 pt-5 lg:hidden">
      <div className="text-[20px] font-bold tracking-[-0.03em]">JEV Lab</div>
      <LlmStatus health={health} />
    </div>
  )
}

function CapsuleTab({ label, icon: Icon, active, onClick }: { label: string; icon: LucideIcon; active: boolean; onClick: () => void }) {
  return (
    <button
      onClick={onClick}
      aria-label={label}
      aria-current={active ? 'page' : undefined}
      className={clsx(
        'relative flex h-full flex-1 flex-col items-center justify-center gap-0.5 rounded-full text-[10px] font-medium transition-colors',
        active ? 'text-white' : 'text-white/60',
      )}
    >
      {active && (
        <motion.span
          layoutId="capsule-lens"
          className="absolute inset-0 rounded-full bg-white/[0.16] backdrop-blur-md"
          style={{ boxShadow: '0 0 0 0.5px rgba(255,255,255,0.25) inset' }}
          transition={SPRING}
        />
      )}
      <Icon size={20} className="relative" />
      <span className="relative">{label}</span>
    </button>
  )
}

/** Floating glass capsule: four product tabs + More. A lens pill slides between tabs. */
function CapsuleBar({ page, setPage }: { page: PageId; setPage: (p: PageId) => void }) {
  const [more, setMore] = useState(false)
  const tabs = PRODUCT.slice(0, 4)
  const inMore = !tabs.some((t) => t.id === page)
  const go = (id: string) => {
    setMore(false)
    setPage(id)
  }
  return (
    <div className="lg:hidden">
      <AnimatePresence>
        {more && (
          <>
            <motion.div
              key="scrim"
              className="fixed inset-0 z-30 bg-black/50"
              initial={{ opacity: 0 }}
              animate={{ opacity: 1 }}
              exit={{ opacity: 0 }}
              onClick={() => setMore(false)}
            />
            <motion.div
              key="sheet"
              className="glass fixed inset-x-5 bottom-[100px] z-40 max-h-[65vh] overflow-y-auto rounded-[28px] p-3"
              initial={{ opacity: 0, y: 24, scale: 0.96 }}
              animate={{ opacity: 1, y: 0, scale: 1 }}
              exit={{ opacity: 0, y: 16, scale: 0.97 }}
              transition={SPRING}
            >
              {PRODUCT.slice(4).map((n) => (
                <NavButton key={n.id} n={n} page={page} setPage={go} />
              ))}
              <div className="px-4 pb-1 pt-3 text-[13px] font-medium text-white/50">Research</div>
              {RESEARCH.map((n) => (
                <NavButton key={n.id} n={n} page={page} setPage={go} />
              ))}
              <div className="my-2 h-px bg-white/10" />
              <NavButton n={SYSTEM} page={page} setPage={go} />
            </motion.div>
          </>
        )}
      </AnimatePresence>
      <nav className="glass fixed inset-x-5 bottom-5 z-50 flex h-16 items-center gap-1 rounded-full p-1.5" aria-label="Primary">
        {tabs.map((t) => (
          <CapsuleTab key={t.id} label={t.short ?? t.label} icon={t.icon} active={page === t.id && !more} onClick={() => go(t.id)} />
        ))}
        <CapsuleTab label="More" icon={MoreHorizontal} active={inMore || more} onClick={() => setMore((m) => !m)} />
      </nav>
    </div>
  )
}
