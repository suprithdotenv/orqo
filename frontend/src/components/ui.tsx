import type { ButtonHTMLAttributes, InputHTMLAttributes, ReactNode, SelectHTMLAttributes, TextareaHTMLAttributes } from 'react'

const cx = (...a: (string | false | undefined)[]) => a.filter(Boolean).join(' ')

export function Button({ variant = 'primary', className, ...p }: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: 'primary' | 'secondary' | 'danger' | 'ghost' }) {
  const v = {
    primary: 'bg-indigo-800 text-white hover:bg-indigo-900 disabled:bg-indigo-300',
    secondary: 'bg-white text-slate-800 border border-slate-300 hover:bg-slate-50 disabled:text-slate-400',
    danger: 'bg-red-700 text-white hover:bg-red-800 disabled:bg-red-300',
    ghost: 'text-slate-700 hover:bg-slate-100 disabled:text-slate-400',
  }[variant]
  return <button {...p} className={cx('inline-flex items-center justify-center gap-1.5 rounded-md px-3 py-1.5 text-sm font-medium transition-colors disabled:cursor-not-allowed', v, className)} />
}

export const Input = (p: InputHTMLAttributes<HTMLInputElement>) =>
  <input {...p} className={cx('w-full rounded-md border border-slate-300 bg-white px-3 py-1.5 text-sm placeholder:text-slate-400 disabled:bg-slate-100', p.className)} />
export const Select = (p: SelectHTMLAttributes<HTMLSelectElement>) =>
  <select {...p} className={cx('w-full rounded-md border border-slate-300 bg-white px-2 py-1.5 text-sm', p.className)} />
export const Textarea = (p: TextareaHTMLAttributes<HTMLTextAreaElement>) =>
  <textarea {...p} className={cx('w-full rounded-md border border-slate-300 bg-white px-3 py-2 text-sm', p.className)} />

export function Field({ label, hint, children }: { label: string; hint?: string; children: ReactNode }) {
  return <label className="block text-sm"><span className="mb-1 block font-medium text-slate-700">{label}</span>{children}{hint && <span className="mt-1 block text-xs text-slate-500">{hint}</span>}</label>
}

export const Card = ({ title, action, children, className }: { title?: string; action?: ReactNode; children: ReactNode; className?: string }) => (
  <section className={cx('rounded-lg border border-slate-200 bg-white', className)}>
    {(title || action) && <header className="flex items-center justify-between border-b border-slate-100 px-4 py-3"><h2 className="text-sm font-semibold text-slate-900">{title}</h2>{action}</header>}
    <div className="p-4">{children}</div>
  </section>
)

const tone: Record<string, string> = {
  green: 'bg-emerald-50 text-emerald-800 ring-emerald-200', amber: 'bg-amber-50 text-amber-900 ring-amber-200',
  red: 'bg-red-50 text-red-800 ring-red-200', slate: 'bg-slate-100 text-slate-700 ring-slate-200', blue: 'bg-indigo-50 text-indigo-800 ring-indigo-200',
}
export const Badge = ({ t = 'slate', children }: { t?: keyof typeof tone; children: ReactNode }) =>
  <span className={cx('inline-flex items-center rounded px-1.5 py-0.5 text-xs font-medium ring-1 ring-inset', tone[t])}>{children}</span>

export function Notice({ kind = 'error', items }: { kind?: 'error' | 'ok' | 'info'; items: string[] | string | null | undefined }) {
  const list = !items ? [] : Array.isArray(items) ? items : [items]
  if (!list.length) return null
  const c = { error: 'border-red-200 bg-red-50 text-red-900', ok: 'border-emerald-200 bg-emerald-50 text-emerald-900', info: 'border-slate-200 bg-slate-50 text-slate-800' }[kind]
  return <div role={kind === 'error' ? 'alert' : 'status'} className={cx('rounded-md border px-3 py-2 text-sm', c)}>{list.map((m, i) => <p key={i}>{m}</p>)}</div>
}

export const Empty = ({ children }: { children: ReactNode }) => <p className="rounded-md border border-dashed border-slate-300 px-4 py-8 text-center text-sm text-slate-500">{children}</p>
export const Spinner = ({ label = 'Loading…' }: { label?: string }) => <p role="status" className="py-8 text-center text-sm text-slate-500">{label}</p>

export function Table({ head, children }: { head: string[]; children: ReactNode }) {
  return <div className="overflow-x-auto"><table className="w-full text-left text-sm"><thead><tr className="border-b border-slate-200 text-xs uppercase tracking-wide text-slate-500">{head.map(h => <th key={h} className="px-2 py-2 font-medium">{h}</th>)}</tr></thead><tbody className="divide-y divide-slate-100 [&_td]:px-2 [&_td]:py-2">{children}</tbody></table></div>
}

export function Modal({ title, onClose, children, wide }: { title: string; onClose: () => void; children: ReactNode; wide?: boolean }) {
  return <div className="fixed inset-0 z-40 flex items-start justify-center overflow-y-auto bg-slate-900/40 p-4" role="dialog" aria-modal="true" aria-label={title}>
    <div className={cx('mt-12 w-full rounded-lg bg-white shadow-xl', wide ? 'max-w-3xl' : 'max-w-lg')}>
      <header className="flex items-center justify-between border-b border-slate-100 px-4 py-3"><h2 className="font-semibold">{title}</h2><button onClick={onClose} aria-label="Close" className="rounded p-1 text-slate-500 hover:bg-slate-100">✕</button></header>
      <div className="p-4">{children}</div>
    </div>
  </div>
}
