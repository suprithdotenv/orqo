import { get, set } from 'idb-keyval'

export type SaveStatus = 'idle' | 'saving' | 'local' | 'server' | 'interrupted' | 'reconnecting' | 'closed'
export type Answer = Record<string, unknown>
type Entry = { rev: number; ackedRev: number; answer: Answer | null; visited?: boolean; marked?: boolean; flagsDirty?: boolean }
type Store = Record<string, Entry>
export type SendItem = { assignment_id: string; client_rev: number; answer: Answer | null; visited?: boolean; marked_for_review?: boolean }
export type SendResult = { results: { assignment_id: string; client_rev: number; status: string; server_rev?: number }[] }
export type Sender = (items: SendItem[]) => Promise<SendResult>
export class ClosedError extends Error {}

/**
 * Local-first answer sync.
 *  - every change gets a monotonically increasing revision and is written to IndexedDB immediately ("saved locally")
 *  - a debounced flusher sends unacknowledged revisions in batches; the server is idempotent per (question, revision)
 *  - on network failure we keep the queue, back off, and replay on reconnect (works after a browser crash too)
 *  - the UI is only allowed to say "saved to server" once every revision has been acknowledged
 */
export class AnswerSync {
  status: SaveStatus = 'idle'
  lastServerSave: Date | null = null
  private store: Store = {}
  private timer: ReturnType<typeof setTimeout> | null = null
  private inflight = false
  private attempt = 0
  private listeners = new Set<() => void>()
  readonly enrollmentId: string
  private send: Sender
  private opts: { debounceMs: number; backoff: number[] }
  constructor(enrollmentId: string, send: Sender, opts = { debounceMs: 700, backoff: [1000, 2000, 4000, 8000, 15000] }) {
    this.enrollmentId = enrollmentId; this.send = send; this.opts = opts
  }

  private key() { return `orqo.exam.${this.enrollmentId}` }
  subscribe(f: () => void) { this.listeners.add(f); return () => { this.listeners.delete(f) } }
  private emit(s?: SaveStatus) { if (s && this.status !== 'closed') this.status = s; this.listeners.forEach(f => f()) }
  private async persist() { await set(this.key(), this.store) }

  /** Merge the server paper with anything saved locally (e.g. before a crash). Higher revision wins. */
  async hydrate(serverState: { assignment_id: string; client_rev: number; answer: Answer | null; visited?: boolean; marked_for_review?: boolean }[]) {
    const local: Store = (await get(this.key())) ?? {}
    for (const q of serverState) {
      const l = local[q.assignment_id]
      if (l && l.rev > q.client_rev) {
        this.store[q.assignment_id] = { ...l, ackedRev: Math.max(l.ackedRev, q.client_rev) }
      } else {
        this.store[q.assignment_id] = { rev: q.client_rev, ackedRev: q.client_rev, answer: q.answer, visited: q.visited, marked: q.marked_for_review }
      }
    }
    await this.persist()
    if (this.pending().length) { this.emit('local'); this.schedule(0) } else this.emit('server')
  }

  getAnswer(id: string): Answer | null { return this.store[id]?.answer ?? null }
  pending() { return Object.entries(this.store).filter(([, e]) => e.rev > e.ackedRev || e.flagsDirty) }

  async setAnswer(id: string, answer: Answer) {
    const e = (this.store[id] ??= { rev: 0, ackedRev: 0, answer: null })
    e.rev += 1
    e.answer = answer
    await this.persist()           // durable locally before anything else
    this.emit('local')
    this.schedule(this.opts.debounceMs)
  }
  async setFlags(id: string, f: { visited?: boolean; marked?: boolean }) {
    const e = (this.store[id] ??= { rev: 0, ackedRev: 0, answer: null })
    if (f.visited !== undefined) e.visited = f.visited
    if (f.marked !== undefined) e.marked = f.marked
    e.flagsDirty = true
    await this.persist()
    this.schedule(this.opts.debounceMs)
  }
  flags(id: string) { return { visited: !!this.store[id]?.visited, marked: !!this.store[id]?.marked } }
  isAnswered(id: string) { const a = this.store[id]?.answer; return !!a && Object.values(a).some(v => Array.isArray(v) ? v.length > 0 : typeof v === 'string' ? v.trim() !== '' && v !== 'python' && v !== 'c' && v !== 'cpp' && v !== 'java' : false) }

  private schedule(ms: number) {
    if (this.status === 'closed') return
    if (this.timer) clearTimeout(this.timer)
    this.timer = setTimeout(() => { void this.flush() }, ms)
  }

  async flush(): Promise<boolean> {
    if (this.inflight || this.status === 'closed') return false
    const pend = this.pending()
    if (!pend.length) { if (this.status !== 'interrupted') this.emit('server'); return true }
    this.inflight = true
    this.emit(this.attempt > 0 ? 'reconnecting' : 'saving')
    const items: SendItem[] = pend.slice(0, 30).map(([id, e]) => ({
      assignment_id: id, client_rev: Math.max(e.rev, 1), answer: e.rev > e.ackedRev ? e.answer : null,
      visited: e.visited, marked_for_review: e.marked,
    }))
    try {
      const res = await this.send(items)
      for (const r of res.results) {
        const e = this.store[r.assignment_id]; if (!e) continue
        if (r.status === 'saved' || r.status === 'duplicate' || r.status === 'flags_only') {
          if (r.status !== 'flags_only') e.ackedRev = Math.max(e.ackedRev, r.client_rev)
          if (e.rev === e.ackedRev || r.status === 'flags_only') e.flagsDirty = false
        } else if (r.status === 'stale') {          // another session wrote a newer revision: leapfrog it with our latest text
          e.rev = Math.max(e.rev, (r.server_rev ?? e.rev)) + 1
        }
      }
      await this.persist()
      this.attempt = 0
      this.lastServerSave = new Date()
      this.inflight = false
      if (this.pending().length) { this.emit('local'); this.schedule(0) } else this.emit('server')
      return true
    } catch (err) {
      this.inflight = false
      if (err instanceof ClosedError) { this.emit('closed'); return false }
      this.attempt += 1
      this.emit('interrupted')
      this.schedule(this.opts.backoff[Math.min(this.attempt - 1, this.opts.backoff.length - 1)])
      return false
    }
  }
  /** Called when the browser regains connectivity. */
  retryNow() { this.attempt = Math.max(this.attempt, 1); this.schedule(0) }
  dispose() { if (this.timer) clearTimeout(this.timer); this.listeners.clear() }
}
