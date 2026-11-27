import { describe, it, expect, vi, beforeEach } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'
import { createRouter, createMemoryHistory } from 'vue-router'
import DecisionsCenter from '@/pages/DecisionsCenter.vue'

const mockGet = vi.hoisted(() => vi.fn())
const mockPost = vi.hoisted(() => vi.fn())
vi.mock('@/lib/api', () => ({
  api: {
    get: (...args: unknown[]) => mockGet(...args),
    post: (...args: unknown[]) => mockPost(...args),
  },
}))

function mountPage() {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [{ path: '/:pathMatch(.*)*', component: { template: '<div />' } }],
  })
  return mount(DecisionsCenter, { global: { plugins: [router] } })
}

const EMPTY_DIGEST = { decisions: [], best_action: null, counts: {}, generated_at: '' }

function mockAll(overrides: Record<string, unknown> = {}) {
  mockGet.mockImplementation((path: string) => {
    const table: Record<string, unknown> = {
      '/api/daily-digest': EMPTY_DIGEST,
      '/api/notifications/pending-actions': { data: { actions: [], total: 0 } },
      '/api/execution-queue': [],
      '/api/capability-expansion/approvals': { count: 0, pending: [] },
      '/decision/status': { decisions_made: 0 },
      ...overrides,
    }
    const v = table[path]
    return v instanceof Error ? Promise.reject(v) : Promise.resolve(v)
  })
}

beforeEach(() => {
  vi.clearAllMocks()
  mockPost.mockResolvedValue({})
})

describe('DecisionsCenter', () => {
  it('renders all four decision sources with real endpoint data', async () => {
    mockAll({
      '/api/daily-digest': {
        decisions: [{ type: 'submission', title: 'Validar finding #12', priority: 1500, reward: 500 }],
        best_action: null,
        counts: {},
      },
      '/api/notifications/pending-actions': {
        data: {
          actions: [{
            action_id: 'a1', title: 'Conectar plataforma', reason: 'sin credenciales',
            impact: 'alto', steps: ['s1'], ui_path: '/settings', category: 'auth',
            priority: 'high', created_at: '2025-01-01',
          }],
          total: 1,
        },
      },
      '/api/execution-queue': [
        { item_id: 'q1', state: 'waiting_human', payload: { title: 'Submit report X' }, history: [] },
      ],
      '/api/capability-expansion/approvals': {
        pending: [{ approval_id: 'c1', capability: 'cap.x', module: 'mod', name: 'Cap X' }],
      },
    })
    const wrapper = mountPage()
    await flushPromises()

    const text = wrapper.text()
    expect(text).toContain('Validar finding #12')
    expect(text).toContain('Conectar plataforma')
    expect(text).toContain('Submit report X')
    expect(text).toContain('Cap X')
    // Claridad de provenance: la cola libera ejecución real; capabilities NO.
    expect(text).toContain('única vía que libera una ejecución real')
    expect(text).toContain('NO autoriza órdenes ni ejecuciones reales')
  })

  it('approve on execution queue posts to the real endpoint and removes the item', async () => {
    mockAll({
      '/api/execution-queue': [
        { item_id: 'q1', state: 'waiting_human', payload: { title: 'Job real' }, history: [] },
      ],
    })
    const wrapper = mountPage()
    await flushPromises()

    const approveBtn = wrapper.findAll('button').find(b => b.text().includes('Aprobar'))
    expect(approveBtn).toBeTruthy()
    await approveBtn!.trigger('click')
    await flushPromises()

    expect(mockPost).toHaveBeenCalledWith('/api/execution-queue/q1/approve', {})
    expect(wrapper.text()).not.toContain('Job real')
  })

  it('capability decide posts granted flag to capability-expansion endpoint', async () => {
    mockAll({
      '/api/capability-expansion/approvals': {
        pending: [{ approval_id: 'c9', capability: 'cap.y', module: 'm' }],
      },
    })
    const wrapper = mountPage()
    await flushPromises()

    const denyBtn = wrapper.findAll('button').find(b => b.text().includes('Denegar'))
    await denyBtn!.trigger('click')
    await flushPromises()

    expect(mockPost).toHaveBeenCalledWith(
      '/api/capability-expansion/approvals/c9/decide',
      { granted: false },
    )
  })

  it('shows honest empty state only when every source responded empty', async () => {
    mockAll()
    const wrapper = mountPage()
    await flushPromises()
    expect(wrapper.text()).toContain('Sin decisiones pendientes')
    expect(wrapper.text()).not.toContain('Datos parciales')
  })

  it('shows partial-data banner and NOT the empty state when sources fail', async () => {
    mockAll({
      '/api/notifications/pending-actions': new Error('boom'),
      '/api/execution-queue': new Error('boom'),
      '/api/capability-expansion/approvals': new Error('boom'),
    })
    const wrapper = mountPage()
    await flushPromises()
    expect(wrapper.text()).toContain('Datos parciales')
    expect(wrapper.text()).toContain('acciones de notificaciones')
    expect(wrapper.text()).not.toContain('Sin decisiones pendientes')
  })
})
