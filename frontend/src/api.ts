import type { SseEvent } from './types'

export class ApiError extends Error {
  status: number

  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

export async function api<T>(path: string, options: RequestInit = {}): Promise<T> {
  const initData = window.Telegram?.WebApp?.initData ?? ''
  const res = await fetch(path, {
    ...options,
    headers: {
      'Content-Type': 'application/json',
      Authorization: `tma ${initData}`,
      ...options.headers,
    },
  })
  if (!res.ok) {
    const body = (await res.json().catch(() => null)) as { detail?: string } | null
    throw new ApiError(res.status, body?.detail ?? `Ошибка ${res.status}`)
  }
  return (await res.json()) as T
}

export async function apiBlob(path: string, body: unknown): Promise<Blob> {
  const initData = window.Telegram?.WebApp?.initData ?? ''
  const res = await fetch(path, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Authorization: `tma ${initData}` },
    body: JSON.stringify(body),
  })
  if (!res.ok) {
    const errBody = (await res.json().catch(() => null)) as { detail?: string } | null
    throw new ApiError(res.status, errBody?.detail ?? `Ошибка ${res.status}`)
  }
  return res.blob()
}

export async function apiForm<T>(path: string, form: FormData): Promise<T> {
  const initData = window.Telegram?.WebApp?.initData ?? ''
  const res = await fetch(path, { method: 'POST', headers: { Authorization: `tma ${initData}` }, body: form })
  if (!res.ok) {
    const errBody = (await res.json().catch(() => null)) as { detail?: string } | null
    throw new ApiError(res.status, errBody?.detail ?? `Ошибка ${res.status}`)
  }
  return (await res.json()) as T
}

export async function apiStream(path: string, body: unknown, onEvent: (event: SseEvent) => void): Promise<void> {
  const initData = window.Telegram?.WebApp?.initData ?? ''
  const res = await fetch(path, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Authorization: `tma ${initData}` },
    body: JSON.stringify(body),
  })
  if (!res.ok || !res.body) {
    const errBody = (await res.json().catch(() => null)) as { detail?: string } | null
    throw new ApiError(res.status, errBody?.detail ?? `Ошибка ${res.status}`)
  }
  const reader = res.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  for (;;) {
    const { done, value } = await reader.read()
    if (done) break
    buffer += decoder.decode(value, { stream: true })
    const blocks = buffer.split('\n\n')
    buffer = blocks.pop() ?? ''
    for (const block of blocks) {
      const line = block.split('\n').find((l) => l.startsWith('data: '))
      if (line) onEvent(JSON.parse(line.slice(6)) as SseEvent)
    }
  }
}