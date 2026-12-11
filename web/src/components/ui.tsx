import clsx from 'clsx'
import { animate, motion } from 'framer-motion'
import { Info } from 'lucide-react'
import { useEffect, useId, useState, type ReactNode } from 'react'

export function Card({
  children,
  className,
  pad = true,
}: {
  children: ReactNode
  className?: string
  pad?: boolean
}) {
  return <div className={clsx('card', pad && 'p-5 sm:p-6', className)}>{children}</div>
}

/** Inset grouped list: rows with hairline separators, no inner borders. */
export function GroupList({ children, className }: { children: ReactNode; className?: string }) {
  return <div className={clsx('card group-list overflow-hidden', className)}>{children}</div>
}

export function CardHeader({
  title,
  subtitle,
  right,
  icon,
}: {
  title: ReactNode
  subtitle?: ReactNode
  right?: ReactNode
  icon?: ReactNode
}) {
  return (
    <div className="mb-5 flex flex-wrap items-start justify-between gap-x-4 gap-y-3">
      <div className="flex items-start gap-3">
        {icon && <div className="mt-[3px] text-white/60">{icon}</div>}
        <div>
          <h3 className="text-[17px] font-semibold leading-snug tracking-[-0.01em] text-white">{title}</h3>
          {subtitle && <p className="mt-1 text-[13px] leading-snug text-white/60">{subtitle}</p>}
        </div>
      </div>
      {right}
    </div>
  )
}

export function PageHeader({
  eyebrow,
  title,
  children,
  right,
}: {
  eyebrow: string
  title: ReactNode
  children?: ReactNode
  right?: ReactNode
}) {
  return (
    <div className="mb-6 flex flex-wrap items-end justify-between gap-4" data-eyebrow={eyebrow}>
      <div className="max-w-3xl">
        <h1 className="text-[28px] font-bold leading-[1.15] tracking-[-0.03em] text-white">{title}</h1>
        {children && <p className="mt-1.5 line-clamp-2 text-[14px] leading-snug text-white/55">{children}</p>}
      </div>
      {right}
    </div>
  )
}

export function Badge({
  children,
  tone = 'neutral',
  className,
}: {
  children: ReactNode
  tone?: 'neutral' | 'good' | 'bad' | 'warn' | 'info' | 'violet'
  className?: string
}) {
  const tones = {
    neutral: 'bg-white/[0.08] text-white/70',
    good: 'bg-[#30D158]/15 text-[#30D158]',
    bad: 'bg-[#FF453A]/15 text-[#FF453A]',
    warn: 'bg-[#FF9F0A]/15 text-[#FF9F0A]',
    info: 'bg-white/[0.08] text-white/70',
    violet: 'bg-white/[0.08] text-white/70',
  }
  return (
    <span
      className={clsx(
        'inline-flex items-center gap-1 whitespace-nowrap rounded-full px-2.5 py-0.5 text-[12px] font-medium',
        tones[tone],
        className,
      )}
    >
      {children}
    </span>
  )
}

export function AnimatedNumber({
  value,
  format,
  className,
}: {
  value: number
  format: (v: number) => string
  className?: string
}) {
  const [out, setOut] = useState(format(0))
  useEffect(() => {
    const controls = animate(0, value, { duration: 0.9, ease: [0.16, 1, 0.3, 1], onUpdate: (v) => setOut(format(v)) })
    // Guarantee the exact final value even if animation frames are throttled (background tab).
    const t = setTimeout(() => {
      controls.stop()
      setOut(format(value))
    }, 1100)
    return () => {
      controls.stop()
      clearTimeout(t)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [value])
  return <span className={className}>{out}</span>
}

export function Kpi({
  label,
  value,
  format,
  delta,
  deltaGood,
  sub,
}: {
  label: string
  value: number
  format: (v: number) => string
  delta?: string
  deltaGood?: boolean
  sub?: ReactNode
  accent?: string
}) {
  return (
    <Card>
      <div className="text-[13px] font-medium text-white/60">{label}</div>
      <div className="mt-2 flex items-baseline gap-2">
        <AnimatedNumber value={value} format={format} className="text-[40px] font-semibold leading-none tracking-[-0.045em] text-white" />
        {delta && (
          <span className={clsx('text-[13px] font-semibold', deltaGood ? 'text-[#30D158]' : 'text-[#FF453A]')}>{delta}</span>
        )}
      </div>
      {sub && <div className="mt-2 text-[13px] leading-snug text-white/60">{sub}</div>}
    </Card>
  )
}

export const SPRING = { type: 'spring', stiffness: 380, damping: 31 } as const

export function Segmented<T extends string>({
  value,
  options,
  onChange,
}: {
  value: T
  options: { value: T; label: ReactNode }[]
  onChange: (v: T) => void
}) {
  const uid = useId()
  return (
    <div className="inline-flex max-w-full overflow-x-auto rounded-full bg-[#1C1C1E] p-1">
      {options.map((o) => (
        <button
          key={o.value}
          onClick={() => onChange(o.value)}
          className={clsx(
            'relative shrink-0 whitespace-nowrap rounded-full px-3.5 py-1.5 text-[13px] font-medium transition-colors',
            value === o.value ? 'text-white' : 'text-white/60 hover:text-white/85',
          )}
        >
          {value === o.value && (
            <motion.span layoutId={`seg-${uid}`} className="absolute inset-0 rounded-full bg-white/[0.16]" transition={SPRING} />
          )}
          <span className="relative">{o.label}</span>
        </button>
      ))}
    </div>
  )
}

/** Help text stays out of the way: a one-line toggle, opened on demand. */
export function Explainer({ title = 'How to read this', children }: { title?: string; children: ReactNode }) {
  return (
    <details className="group text-[13px] leading-snug text-white/55">
      <summary className="inline-flex cursor-pointer list-none items-center gap-1.5 text-white/45 transition-colors hover:text-white/80">
        <Info size={14} className="shrink-0" />
        {title}
      </summary>
      <div className="mt-2 rounded-2xl bg-white/[0.05] p-4">{children}</div>
    </details>
  )
}

export function ChartTooltip({ active, payload, label, formatter, labelFormatter }: any) {
  if (!active || !payload?.length) return null
  return (
    <div className="rounded-2xl bg-[#2C2C2E]/90 px-3.5 py-2.5 text-[13px] shadow-2xl backdrop-blur-xl">
      {label !== undefined && (
        <div className="mb-1 font-medium text-white/80">{labelFormatter ? labelFormatter(label) : label}</div>
      )}
      {payload.map((p: any) => (
        <div key={p.dataKey + p.name} className="flex items-center gap-2 text-white/70">
          <span className="h-2 w-2 rounded-full" style={{ background: p.color || p.payload?.fill }} />
          <span>{p.name}</span>
          <span className="ml-auto pl-4 font-mono text-white">{formatter ? formatter(p.value, p.name) : p.value}</span>
        </div>
      ))}
    </div>
  )
}

export function Legend({ items }: { items: { label: string; color: string }[] }) {
  return (
    <div className="flex flex-wrap gap-x-4 gap-y-1.5">
      {items.map((i) => (
        <div key={i.label} className="flex items-center gap-1.5 text-[13px] text-white/60">
          <span className="h-2.5 w-2.5 rounded-[3px]" style={{ background: i.color }} />
          {i.label}
        </div>
      ))}
    </div>
  )
}

export function ProbBar({ label, value, color, highlight }: { label: string; value: number; color: string; highlight?: boolean }) {
  return (
    <div className="flex items-center gap-3 text-[13px]">
      <span className={clsx('w-[72px] font-mono', highlight ? 'text-white' : 'text-white/50')}>{label}</span>
      <div className="relative h-1.5 flex-1 overflow-hidden rounded-full bg-white/[0.08]">
        <motion.div
          className="absolute inset-y-0 left-0 rounded-full"
          style={{ background: color, opacity: highlight ? 1 : 0.55 }}
          initial={{ width: 0 }}
          animate={{ width: `${Math.max(value * 100, 0.5)}%` }}
          transition={SPRING}
        />
      </div>
      <span className={clsx('w-12 text-right font-mono', highlight ? 'text-white' : 'text-white/50')}>
        {(value * 100).toFixed(1)}%
      </span>
    </div>
  )
}

export function Spinner({ className }: { className?: string }) {
  return (
    <span
      className={clsx('inline-block h-4 w-4 animate-spin rounded-full border-2 border-white/20 border-t-white', className)}
    />
  )
}
