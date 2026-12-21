import type { Anchor } from './anchors'

const session = document.querySelector<HTMLMetaElement>('[name=readtopia-session]')
const token = session?.content ?? ''
session?.remove()

export type Book = { sha: string; name: string; kind: 'pdf' | 'txt' }
export type Health = { ollama: { state: string; detail: string } }
export type Answer = {
  state: 'answered' | 'offline' | 'insufficient'
  claims: { explanation: string; evidence_ids: string[] }[]
  citations: Record<string, Anchor>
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

export async function json<T>(path: string, method = 'GET', data?: unknown): Promise<T> {
  const response = await request(path, {
    method,
    headers: data === undefined ? undefined : { 'Content-Type': 'application/json' },
    body: data === undefined ? undefined : JSON.stringify(data),
  })
  return response.json()
}

export async function importBook(file: Blob, name: string): Promise<Book> {
  const response = await request('/books', {
    method: 'POST', body: file, headers: { 'X-Book-Name': encodeURIComponent(name) },
  })
  return response.json()
}
