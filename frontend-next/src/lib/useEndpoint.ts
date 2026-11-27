import { onBeforeUnmount, onMounted, ref, shallowRef, type Ref } from 'vue'
import { ApiError, request, type RequestOptions } from '@/lib/api'

export type EndpointStatus = 'idle' | 'loading' | 'ready' | 'empty' | 'error' | 'disconnected'

type ParamsInput = RequestOptions['params'] | (() => RequestOptions['params'])

export interface UseEndpointOptions extends Omit<RequestOptions, 'signal' | 'params'> {
  /** Fetch immediately on mount (default true). */
  immediate?: boolean
  /** Treat an empty payload (null/{}/[]) as 'empty' status. */
  isEmpty?: (data: unknown) => boolean
  /** Params may be a getter so reactive filters are read at fetch time. */
  params?: ParamsInput
}

function resolveParams(p: ParamsInput | undefined): RequestOptions['params'] {
  return typeof p === 'function' ? p() : p
}

function defaultIsEmpty(data: unknown): boolean {
  if (data === null || data === undefined) return true
  if (Array.isArray(data)) return data.length === 0
  if (typeof data === 'object') return Object.keys(data as object).length === 0
  return false
}

/**
 * Minimal data-fetching composable: one endpoint → reactive state machine
 * (loading / ready / empty / error / disconnected) + manual reload.
 */
export function useEndpoint<T = unknown>(path: string | (() => string), opts: UseEndpointOptions = {}) {
  const { immediate = true, isEmpty = defaultIsEmpty, params, method, body, ...rest } = opts
  const pathOf = typeof path === 'function' ? path : () => path
  const data = shallowRef<T | null>(null) as Ref<T | null>
  const status = ref<EndpointStatus>('idle')
  const error = ref<string | null>(null)
  const httpStatus = ref<number | null>(null)
  let controller: AbortController | null = null

  async function reload() {
    controller?.abort()
    controller = new AbortController()
    status.value = 'loading'
    error.value = null
    httpStatus.value = null
    try {
      const payload = await request<T>(pathOf(), {
        method,
        body,
        params: resolveParams(params as ParamsInput),
        signal: controller.signal,
        ...rest,
      } as RequestOptions)
      data.value = payload
      status.value = isEmpty(payload) ? 'empty' : 'ready'
    } catch (e) {
      if (e instanceof ApiError && e.kind === 'network') {
        status.value = 'disconnected'
        error.value = 'Backend no disponible — ¿está corriendo en :8000?'
      } else if (e instanceof ApiError) {
        status.value = 'error'
        error.value = e.message
        httpStatus.value = e.status || null
      } else {
        status.value = 'error'
        error.value = e instanceof Error ? e.message : 'Error desconocido'
      }
    }
  }

  if (immediate) onMounted(reload)
  onBeforeUnmount(() => controller?.abort())
  // params/body are captured per reload() call; callers needing reactive
  // refetch should call reload() from a watch of their own inputs.

  return { data, status, error, httpStatus, reload }
}
