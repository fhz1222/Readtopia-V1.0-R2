import type { Anchor } from './anchors'

const session = document.querySelector<HTMLMetaElement>('[name=readtopia-session]')
const token = session?.content ?? ''
session?.remove()

export type Book = {
  sha: string; name: string; kind: 'pdf' | 'txt'; page?: number | null
  top?: number | null; left?: number | null; discover_full?: boolean | number
}
export type Health = { ollama: { state: string; detail: string } }
export type Answer = {
  state: 'answered' | 'offline' | 'insufficient'
  claims: { explanation: string; evidence_ids: string[] }[]
  citations: Record<string, Anchor>
  missing?: number
}

export async function request(path: string, init?: RequestInit) {
  const headers = new Headers(init?.headers)
  headers.set('X-Readtopia-Session', token)
  const response = await fetch('/api' + path, { ...init, headers })
  if (!response.ok) {
    const error = await response.json().catch(() => ({}))
    throw new Error(typeof error.detail === 'string' ? error.detail : '请求失败，请检查选区或重试')
  }
  return response
}

export async function json<T>(path: string, method = 'GET', data?: unknown, signal?: AbortSignal): Promise<T> {
  const response = await request(path, {
    method,
    signal,
    headers: data === undefined ? undefined : { 'Content-Type': 'application/json' },
    body: data === undefined ? undefined : JSON.stringify(data),
  })
  return response.json()
}

export type ChatEvent =
  | { type: 'status'; message: string }
  | { type: 'claim'; claim: Answer['claims'][number]; citations: Answer['citations'] }
  | ({ type: 'result' } & Answer)

export async function chat(data: unknown, signal: AbortSignal, receive: (event: ChatEvent) => void) {
  const response = await request('/chat/stream', {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data), signal,
  })
  if (!response.body) throw new Error('伴读响应为空')
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader()
  let buffer = ''
  let completed = false
  try {
    while (!completed) {
      const { value, done } = await reader.read()
      if (done) break
      buffer += value
      let boundary = buffer.indexOf('\n\n')
      while (boundary >= 0) {
        const [kind, content] = buffer.slice(0, boundary).split('\n')
        buffer = buffer.slice(boundary + 2)
        if (kind?.startsWith('event: ') && content?.startsWith('data: ')) {
          const type = kind.slice(7)
          receive({ type, ...JSON.parse(content.slice(6)) })
          if (type === 'result') completed = true
        }
        boundary = buffer.indexOf('\n\n')
      }
    }
    if (!completed) throw new Error('伴读连接中断，请重试')
  } finally {
    await reader.cancel().catch(() => {})
  }
}

export async function importBook(file: Blob, name: string): Promise<Book> {
  const response = await request('/books', {
    method: 'POST', body: file, headers: { 'X-Book-Name': encodeURIComponent(name) },
  })
  return response.json()
}
