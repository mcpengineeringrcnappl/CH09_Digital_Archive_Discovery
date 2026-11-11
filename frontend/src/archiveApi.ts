export interface Workspace { id: string; name: string; region: string }
export interface Identity { token?: string; id: string; name: string; role: string; workspaces: string[] }
export interface Capability { id: string; name: string; kind: 'tool' | 'resource' | 'prompt'; description: string; input_schema: Record<string, unknown>; uri: string | null; side_effect: boolean; owner: string; protocol_version: string }
export interface ArchiveRecord { record_id: string; workspace_id: string; collection_id: string; collection: string; title: string; creator: string; date_range: string; media_type: string; rights: string; summary: string; uri: string; updated_at: string }
export interface CataloguePage { records: ArchiveRecord[]; nextCursor: string | null; hasMore: boolean; pageSize: number; ttlMs: number; cacheScope: 'private' | 'public'; query: string; consistency: string; source: { provider: string; label: string; uri: string; updated_at: string; classification: string } }
export interface ArchiveRequest { id: string; actor: string; workspace_id: string; status: 'completed' | 'failed'; query: string; result: { page: CataloguePage; featured_record: { record: ArchiveRecord; ttlMs: number; cacheScope: 'private'; source: { uri: string; label: string; updated_at: string } } | Record<string, unknown>; protocol_version: string; workflow_steps: string[]; limitations: string } | null; error: { category: string; message: string; retryable: boolean } | null; created_at: string; correlation_id: string; invocations: { invocation_id: string; method: string; outcome: string; duration_ms: number; protocol: string; correlation_id: string }[] }
export interface ArchiveHistory { requests: { id: string; query: string; status: string; created_at: string; correlation_id: string }[]; audit: { action: string; resource: string; outcome: string; correlation_id: string; created_at: string }[] }

export class ApiError extends Error {
  status: number
  category: string
  correlationId: string
  retryable: boolean
  constructor(status: number, detail: Record<string, unknown>) {
    const body = typeof detail.error === 'object' && detail.error !== null ? detail.error as Record<string, unknown> : detail
    super(typeof body.message === 'string' ? body.message : 'The API request could not be completed.')
    this.status = status
    this.category = typeof body.category === 'string' ? body.category : 'request_failed'
    this.correlationId = typeof body.correlation_id === 'string' ? body.correlation_id : ''
    this.retryable = body.retryable === true
  }
}

export async function api<T>(path: string, options: { method?: string; body?: unknown; headers?: Record<string, string>; signal?: AbortSignal } = {}): Promise<T> {
  const method = options.method ?? 'GET'
  const headers: Record<string, string> = {
    Authorization: `Bearer ${sessionStorage.getItem('archive-demo-token') ?? 'demo-researcher'}`,
    ...options.headers,
  }
  if (method !== 'GET' && method !== 'HEAD') headers['X-Requested-With'] = 'digital-archive-discovery'
  if (options.body !== undefined) headers['Content-Type'] = 'application/json'
  const response = await fetch(`/api/v1${path}`, { method, headers,
    body: options.body === undefined ? undefined : JSON.stringify(options.body), signal: options.signal, cache: 'no-store' })
  const value = await response.json().catch(() => ({})) as Record<string, unknown>
  if (!response.ok) throw new ApiError(response.status, value)
  return value as T
}

export function errorMessage(error: unknown): string {
  if (error instanceof ApiError) return `${error.category}: ${error.message}${error.correlationId ? ` (trace ${error.correlationId})` : ''}`
  return error instanceof Error ? error.message : 'Unexpected request failure.'
}
