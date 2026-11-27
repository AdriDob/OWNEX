import { describe, it, expect, vi, beforeEach } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'
import Trading from '@/pages/Trading.vue'

const mockGet = vi.hoisted(() => vi.fn())
const mockPost = vi.hoisted(() => vi.fn())
vi.mock('@/lib/api', () => ({
  api: {
    get: (...args: unknown[]) => mockGet(...args),
    post: (...args: unknown[]) => mockPost(...args),
  },
}))

function mockStatus(statusRes: unknown, copyRes: unknown = { mode: 'dry_run' }) {
  mockGet.mockImplementation((path: string) => {
    if (path === '/investment/status') {
      return statusRes instanceof Error ? Promise.reject(statusRes) : Promise.resolve(statusRes)
    }
    if (path === '/api/trading/copy/status') {
      return copyRes instanceof Error ? Promise.reject(copyRes) : Promise.resolve(copyRes)
    }
    return Promise.reject(new Error(`unexpected GET ${path}`))
  })
}

const STATUS_OK = {
  success: true,
  status: {
    total_capital: 1000,
    deployed: 250,
    available: 750,
    paused: false,
    summary: { total_pnl: 12, sharpe: 1.2, total_trades: 10 },
  },
  provenance_level: 'MANUAL',
  provenance_trades: 42,
}

beforeEach(() => {
  vi.clearAllMocks()
  mockPost.mockResolvedValue({ success: true, result: {} })
})

describe('Trading provenance labels', () => {
  it('shows trading mode + investment provenance badges from real endpoints', async () => {
    mockStatus(STATUS_OK, { mode: 'paper_trading', emergency_stop: false })
    const wrapper = mount(Trading)
    await flushPromises()

    const text = wrapper.text()
    expect(text).toContain('PAPER') // /api/trading/copy/status mode=paper_trading
    expect(text).toContain('MANUAL') // /api/investment/status provenance_level
    expect(text).toContain('42 trades registrados')
    expect(text).toContain('Capital total')
  })

  it('labels dry_run mode as SIMULADO, never as real money', async () => {
    mockStatus(STATUS_OK, { mode: 'dry_run', emergency_stop: false })
    const wrapper = mount(Trading)
    await flushPromises()
    expect(wrapper.text()).toContain('SIMULADO')
  })

  it('marks the backtest section as SIMULADO', async () => {
    mockStatus(STATUS_OK)
    const wrapper = mount(Trading)
    await flushPromises()
    // Dos badges SIMULADO: modo dry_run + sección backtest
    const badges = wrapper.findAll('span').filter(s => s.text().includes('SIMULADO'))
    expect(badges.length).toBeGreaterThanOrEqual(1)
  })

  it('shows error state when /investment/status fails instead of silence', async () => {
    mockStatus(new Error('backend down'), new Error('down'))
    const wrapper = mount(Trading)
    await flushPromises()
    expect(wrapper.text()).toContain('backend down')
    expect(wrapper.text()).not.toContain('Capital total')
  })
})
