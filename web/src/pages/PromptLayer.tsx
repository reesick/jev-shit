import clsx from 'clsx'
import { motion } from 'framer-motion'
import { Check, ClipboardCopy, Layers, Puzzle, Send, ShieldAlert } from 'lucide-react'
import { useEffect, useState } from 'react'
import { Badge, Card, CardHeader, Explainer, PageHeader, Spinner } from '../components/ui'
import { ACTION_COLORS, api, fmt } from '../lib/lib'

/* eslint-disable @typescript-eslint/no-explicit-any */
const SAMPLES = [
  'How much would a 20 lakh home loan at 8.5% over 15 years cost per month, and is a SIP or a lump sum better for the down payment?',
  'How much urea is needed to supply 120 kg of nitrogen per hectare, and why do legumes reduce fertiliser needs?',
  'A person weighs 70 kg and is 1.75 m tall. What is their BMI? Also, how does stage 1 hypertension differ from stage 2?',
  'What are the early symptoms of dengue?',
  'Compare the right to education act for private and government schools; then list what admission steps a parent must follow.',
  'Plan my week',
]

export default function PromptLayer() {
  const [prompt, setPrompt] = useState(SAMPLES[0])
  const [res, setRes] = useState<any>(null)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState<string | null>(null)
  const [laya, setLaya] = useState(false)
  const [copied, setCopied] = useState(false)

  const go = async () => {
    if (busy || prompt.trim().length < 2) return
    setBusy(true)
    setErr(null)
    try {
      setRes(await api('/api/prompt/decisions', { prompt, laya }))
    } catch (e) {
      setErr(String(e instanceof Error ? e.message : e))
    } finally {
      setBusy(false)
    }
  }

  useEffect(() => {
    go()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  const composed = res ? `${prompt.trim()}\n\n${res.rendered}` : ''
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(composed)
      setCopied(true)
      setTimeout(() => setCopied(false), 1600)
    } catch {
      /* clipboard blocked: the text is selectable below */
    }
  }

  return (
    <div>
      <PageHeader eyebrow="Decision layer for LLMs · same engine as the Chrome extension" title="Prompt Layer. Turn any prompt into decisions.">
        JEV reads your prompt, splits it into the questions inside it, decides for each one whether to search, calculate, compare or stop, and
        attaches the supporting context. The extension puts this block under your prompt in ChatGPT. Try it here first.
      </PageHeader>

      <Card className="mb-6">
        <CardHeader icon={<Layers size={14} />} title="Your prompt" subtitle="What you would type into ChatGPT. Ctrl+Enter runs it." />
        <textarea
          value={prompt}
          onChange={(e) => setPrompt(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) {
              e.preventDefault()
              go()
            }
          }}
          aria-label="Your prompt"
          rows={3}
          maxLength={4000}
          className="w-full resize-none rounded-xl border border-white/10 bg-ink-800 p-3 text-[14px] leading-relaxed text-white/90 outline-none focus:border-jev/50"
        />
        <div className="mt-2 flex flex-wrap gap-1.5">
          {SAMPLES.map((s) => (
            <button
              key={s}
              onClick={() => setPrompt(s)}
              className={clsx(
                'max-w-[360px] truncate rounded-lg border px-2.5 py-1 text-[11.5px]',
                prompt === s ? 'border-jev/40 text-white' : 'border-white/10 bg-white/[0.03] text-white/55 hover:text-white',
              )}
              title={s}
            >
              {s}
            </button>
          ))}
        </div>
        <div className="mt-4 flex flex-wrap items-center gap-4">
          <button
            onClick={go}
            disabled={busy || prompt.trim().length < 2}
            className="inline-flex items-center gap-2 rounded-xl bg-jev px-4 py-2 text-[13px] font-semibold text-ink-950 disabled:opacity-50"
          >
            {busy ? <Spinner className="border-ink-950/30 border-t-ink-950" /> : <Send size={14} />} Generate decisions
          </button>
          <label className="flex cursor-pointer items-center gap-2 text-[12.5px] text-white/60">
            <input type="checkbox" checked={laya} onChange={(e) => setLaya(e.target.checked)} className="accent-emerald-400" />
            Route the domain with Laya (slower, about half a second)
          </label>
        </div>
        {err && <div className="mt-3 rounded-lg border border-rose-400/30 bg-rose-400/5 p-3 text-[12.5px] text-rose-200">{err}</div>}
      </Card>

      {res && (
        <div className="space-y-6">
          <div className="grid gap-4 lg:grid-cols-[1.15fr_1fr]">
            <Card>
              <CardHeader
                title="Decisions"
                subtitle={res.domain ? `Domain: ${res.domain}` : 'No single domain matched'}
                right={<Badge>{fmt.ms(res.meta?.latency_ms ?? 0)}</Badge>}
              />
              <ol className="space-y-2.5">
                {res.decisions.map((d: any, i: number) => (
                  <motion.li
                    key={d.id ?? i}
                    initial={{ opacity: 0, y: 6 }}
                    animate={{ opacity: 1, y: 0 }}
                    transition={{ delay: i * 0.05 }}
                    className="rounded-lg border border-white/[0.07] bg-white/[0.02] p-3"
                  >
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-mono text-[11px] text-white/30">{i + 1}</span>
                      <span
                        className="rounded px-1.5 py-0.5 font-mono text-[11px] font-bold"
                        style={{ background: `${ACTION_COLORS[d.action] ?? '#94a3b8'}22`, color: ACTION_COLORS[d.action] ?? '#94a3b8' }}
                      >
                        {d.action}
                      </span>
                      <span className="text-[13px] font-medium text-white/90">{d.label}</span>
                      {d.confidence != null && <span className="ml-auto font-mono text-[11px] text-white/50">{fmt.pct(d.confidence, 0)} sure</span>}
                    </div>
                    {d.sub_question && <div className="mt-1.5 text-[12px] text-white/45">For: “{d.sub_question}”</div>}
                    {d.reason && <div className="mt-1 text-[12.5px] leading-snug text-white/60">{d.reason}</div>}
                  </motion.li>
                ))}
              </ol>
            </Card>

            <Card>
              <CardHeader title="Context attached" subtitle={`${res.context.length} passages from the knowledge base`} />
              <div className="space-y-2">
                {res.context.length === 0 && <div className="text-[12.5px] text-white/45">Nothing in the knowledge base matched this prompt.</div>}
                {res.context.map((c: any, i: number) => (
                  <div key={i} className="rounded-lg bg-white/[0.03] p-2.5 text-[12px] leading-snug text-white/65">
                    <div className="mb-1 flex items-center gap-2 font-mono text-[10px] uppercase tracking-wider text-white/35">
                      <span>{c.domain}</span>
                      <span className="truncate">{c.source}</span>
                      {c.score != null && <span className="ml-auto">{Number(c.score).toFixed(1)}</span>}
                    </div>
                    {c.text}
                  </div>
                ))}
              </div>
            </Card>
          </div>

          <Card>
            <CardHeader
              icon={<Puzzle size={14} />}
              title="What goes into ChatGPT"
              subtitle="Your prompt, then the JEV block. This is exactly what the extension inserts."
              right={
                <button onClick={copy} className="inline-flex items-center gap-1.5 rounded-lg border border-white/10 px-2.5 py-1.5 text-[12px] text-white/70 hover:text-white">
                  {copied ? <Check size={13} className="text-jev" /> : <ClipboardCopy size={13} />} {copied ? 'Copied' : 'Copy'}
                </button>
              }
            />
            <pre className="max-h-[420px] overflow-auto whitespace-pre-wrap rounded-xl border border-white/10 bg-ink-800 p-4 font-mono text-[12.5px] leading-relaxed text-white/80">{composed}</pre>
            <div className="mt-3 flex items-start gap-2 rounded-lg bg-amber-400/[0.07] p-3 text-[12px] leading-relaxed text-amber-100/80">
              <ShieldAlert size={14} className="mt-0.5 shrink-0" />
              <span>{res.disclaimer}</span>
            </div>
          </Card>

          <Explainer title="Install the Chrome extension">
            Open <code className="font-mono">chrome://extensions</code>, switch on Developer mode, choose Load unpacked, and select the{' '}
            <code className="font-mono">extension</code> folder in the Jev project. Keep this server running on port 8000. On chatgpt.com a JEV button
            appears beside the prompt box. Your prompt goes only to this local server.
          </Explainer>
        </div>
      )}
    </div>
  )
}
