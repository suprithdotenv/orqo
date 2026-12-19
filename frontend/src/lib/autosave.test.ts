import { beforeEach, describe, expect, it, vi } from 'vitest'
import { clear, get } from 'idb-keyval'
import { AnswerSync, ClosedError, type Sender } from './autosave'

const ok = (log: unknown[] = []): Sender => async items => {
  log.push(items.map(i => [i.assignment_id, i.client_rev]))
  return { results: items.map(i => ({ assignment_id: i.assignment_id, client_rev: i.client_rev, status: i.answer ? 'saved' : 'flags_only' })) }
}
const fast = { debounceMs: 0, backoff: [5, 5, 5] }
const wait = (ms = 30) => new Promise(r => setTimeout(r, ms))
beforeEach(async () => { await clear() })

describe('AnswerSync', () => {
  it('writes locally first, then reports "server" only after acknowledgement', async () => {
    const s = new AnswerSync('e1', ok(), fast)
    await s.hydrate([{ assignment_id: 'a', client_rev: 0, answer: null }])
    await s.setAnswer('a', { text: 'hi' })
    expect(s.status).toBe('local')
    expect(((await get('orqo.exam.e1')) as Record<string, { answer: unknown }>)['a'].answer).toEqual({ text: 'hi' })
    await wait()
    expect(s.status).toBe('server')
    expect(s.pending()).toHaveLength(0)
  })

  it('keeps work through a network outage and replays after reconnect', async () => {
    let down = true
    const log: unknown[] = []
    const send: Sender = async items => { if (down) throw new TypeError('network'); return ok(log)(items) }
    const s = new AnswerSync('e2', send, fast)
    await s.hydrate([{ assignment_id: 'a', client_rev: 0, answer: null }])
    await s.setAnswer('a', { code: 'v1' }); await s.setAnswer('a', { code: 'v2' })
    await wait(40)
    expect(['interrupted', 'reconnecting']).toContain(s.status)
    expect(s.pending()).toHaveLength(1)          // nothing lost, nothing falsely "saved"
    down = false
    await wait(60)
    expect(s.status).toBe('server')
    expect(log.flat(1)).toContainEqual(['a', 2]) // latest revision reached the server
  })

  it('recovers unsent work after a browser crash (new instance, same IndexedDB)', async () => {
    const dead: Sender = async () => { throw new TypeError('offline') }
    const first = new AnswerSync('e3', dead, fast)
    await first.hydrate([{ assignment_id: 'a', client_rev: 1, answer: { text: 'old' } }])
    await first.setAnswer('a', { text: 'typed just before crash' })
    first.dispose()                                  // tab dies
    const log: unknown[] = []
    const second = new AnswerSync('e3', ok(log), fast)
    await second.hydrate([{ assignment_id: 'a', client_rev: 1, answer: { text: 'old' } }])   // server still has rev 1
    expect(second.getAnswer('a')).toEqual({ text: 'typed just before crash' })
    await wait(40)
    expect(second.status).toBe('server')
    expect(log.flat(1)).toContainEqual(['a', 2])
  })

  it('prefers the server copy when it is newer than local', async () => {
    const s = new AnswerSync('e4', ok(), fast)
    await s.hydrate([{ assignment_id: 'a', client_rev: 5, answer: { text: 'server' } }])
    expect(s.getAnswer('a')).toEqual({ text: 'server' })
    expect(s.status).toBe('server')
  })

  it('leapfrogs a stale revision instead of losing the latest local text', async () => {
    let first = true
    const log: unknown[] = []
    const send: Sender = async items => {
      if (first) { first = false; return { results: items.map(i => ({ assignment_id: i.assignment_id, client_rev: i.client_rev, status: 'stale', server_rev: 9 })) } }
      return ok(log)(items)
    }
    const s = new AnswerSync('e5', send, fast)
    await s.hydrate([{ assignment_id: 'a', client_rev: 0, answer: null }])
    await s.setAnswer('a', { text: 'mine' })
    await wait(60)
    expect(log.flat(1)).toContainEqual(['a', 10])
    expect(s.status).toBe('server')
  })

  it('stops syncing once the exam is closed by the server', async () => {
    const send = vi.fn(async () => { throw new ClosedError('closed') })
    const s = new AnswerSync('e6', send, fast)
    await s.hydrate([{ assignment_id: 'a', client_rev: 0, answer: null }])
    await s.setAnswer('a', { text: 'x' })
    await wait(30)
    expect(s.status).toBe('closed')
    const calls = send.mock.calls.length
    await s.setAnswer('a', { text: 'y' }); await wait(30)
    expect(send.mock.calls.length).toBe(calls)
  })
})
