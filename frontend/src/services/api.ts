import { useAppStore } from '@/stores/useAppStore'

export function getOrCreateDeviceId(): string {
  if (typeof window === 'undefined') return 'server-ssr'
  const key = 'intrasocial_device_id'
  let id = window.localStorage.getItem(key)
  if (!id) {
    id = typeof crypto !== 'undefined' && crypto.randomUUID
      ? crypto.randomUUID()
      : `dev-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`
    window.localStorage.setItem(key, id)
  }
  return id
}

function getDeviceName(): string {
  if (typeof navigator === 'undefined') return 'LAN Browser'
  const ua = navigator.userAgent
  if (/Android/i.test(ua)) return 'Android Mobile Browser'
  if (/iPhone|iPad/i.test(ua)) return 'iOS Mobile Browser'
  if (/Windows/i.test(ua)) return 'Windows Desktop Browser'
  if (/Mac/i.test(ua)) return 'macOS Browser'
  return 'LAN Browser'
}

function resolveApiBase(): string {
  const configured = import.meta.env.VITE_API_BASE_URL as string | undefined
  if (configured) {
    if (typeof window === 'undefined' || configured.startsWith('/')) return configured
    const host = window.location.hostname
    if (host && host !== 'localhost' && host !== '127.0.0.1') {
      return configured.replace('://localhost', `://${host}`).replace('://127.0.0.1', `://${host}`)
    }
    return configured
  }
  if (typeof window !== 'undefined' && !import.meta.env.DEV) {
    return '/api/v1'
  }
  const host = typeof window !== 'undefined' ? window.location.hostname || 'localhost' : 'localhost'
  return `http://${host}:8000/api/v1`
}

function resolveWsBase(): string {
  const configured = import.meta.env.VITE_WS_BASE_URL as string | undefined
  if (configured) {
    if (typeof window === 'undefined') return configured
    if (configured.startsWith('/')) {
      const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
      return `${proto}//${window.location.host}${configured}`
    }
    const host = window.location.hostname
    if (host && host !== 'localhost' && host !== '127.0.0.1') {
      return configured.replace('://localhost', `://${host}`).replace('://127.0.0.1', `://${host}`)
    }
    return configured
  }
  if (typeof window !== 'undefined' && !import.meta.env.DEV) {
    const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
    return `${proto}//${window.location.host}/api/v1`
  }
  const host = typeof window !== 'undefined' ? window.location.hostname || 'localhost' : 'localhost'
  return `ws://${host}:8000/api/v1`
}

export const API_BASE = resolveApiBase()
export const WS_BASE = resolveWsBase()

export function resolveBackendUrl(pathOrUrl: string): string {
  if (pathOrUrl.startsWith('http://') || pathOrUrl.startsWith('https://')) {
    return pathOrUrl
  }
  const origin = API_BASE.startsWith('/')
    ? window.location.origin
    : new URL(API_BASE).origin
  return `${origin}${pathOrUrl.startsWith('/') ? pathOrUrl : `/${pathOrUrl}`}`
}

export class ApiError extends Error {
  status: number
  constructor(message: string, status: number) {
    super(message)
    this.status = status
  }
}

export async function apiRequest<T>(
  path: string,
  options: RequestInit & { skipOrgHeader?: boolean } = {},
): Promise<T> {
  const { accessToken, activeOrgId } = useAppStore.getState()
  const headers = new Headers(options.headers || {})
  if (!headers.has('Content-Type') && !(options.body instanceof FormData)) {
    headers.set('Content-Type', 'application/json')
  }
  if (accessToken) {
    headers.set('Authorization', `Bearer ${accessToken}`)
  }
  if (activeOrgId && !options.skipOrgHeader) {
    headers.set('X-Organization-Id', activeOrgId)
  }
  headers.set('X-Device-Id', getOrCreateDeviceId())
  headers.set('X-Device-Name', getDeviceName())

  const res = await fetch(`${API_BASE}${path}`, {
    ...options,
    headers,
  })

  if (!res.ok) {
    let detail = `Request failed (${res.status})`
    try {
      const body = await res.json()
      detail = body.detail || detail
    } catch {
      // ignore non-json error body
    }
    throw new ApiError(detail, res.status)
  }

  if (res.status === 204) {
    return undefined as T
  }
  return res.json() as Promise<T>
}

export function uploadWithProgress<T>(
  path: string,
  formData: FormData,
  onProgress?: (percent: number) => void,
): Promise<T> {
  return new Promise((resolve, reject) => {
    const { accessToken, activeOrgId } = useAppStore.getState()
    const xhr = new XMLHttpRequest()
    xhr.open('POST', `${API_BASE}${path}`)
    if (accessToken) {
      xhr.setRequestHeader('Authorization', `Bearer ${accessToken}`)
    }
    if (activeOrgId) {
      xhr.setRequestHeader('X-Organization-Id', activeOrgId)
    }
    xhr.setRequestHeader('X-Device-Id', getOrCreateDeviceId())
    xhr.setRequestHeader('X-Device-Name', getDeviceName())
    xhr.upload.onprogress = (evt) => {
      if (evt.lengthComputable && onProgress) {
        onProgress(Math.round((evt.loaded / evt.total) * 100))
      }
    }
    xhr.onload = () => {
      if (xhr.status >= 200 && xhr.status < 300) {
        try {
          resolve(JSON.parse(xhr.responseText) as T)
        } catch {
          reject(new ApiError('Invalid JSON response', xhr.status))
        }
      } else {
        let detail = `Upload failed (${xhr.status})`
        try {
          detail = JSON.parse(xhr.responseText).detail || detail
        } catch {
          // ignore
        }
        reject(new ApiError(detail, xhr.status))
      }
    }
    xhr.onerror = () => reject(new ApiError('Network error during upload', 0))
    xhr.send(formData)
  })
}
