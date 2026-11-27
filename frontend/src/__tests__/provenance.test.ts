import { describe, it, expect } from 'vitest'
import { provenanceMeta, normalizeProvenanceToken, tradingModeToken } from '@/lib/provenance'

describe('provenanceMeta', () => {
  it('maps real/verified money to REAL/success', () => {
    expect(provenanceMeta('real').label).toBe('REAL')
    expect(provenanceMeta('real').variant).toBe('success')
    expect(provenanceMeta('EXCHANGE').label).toBe('REAL')
  })

  it('maps pending/estimated to warning labels', () => {
    expect(provenanceMeta('pending').label).toBe('PENDIENTE')
    expect(provenanceMeta('estimated').label).toBe('ESTIMADO')
    expect(provenanceMeta('manual').label).toBe('MANUAL')
    expect(provenanceMeta('derived').label).toBe('DERIVADO')
  })

  it('maps simulation tokens to SIMULADO/PAPER', () => {
    expect(provenanceMeta('simulated').label).toBe('SIMULADO')
    expect(provenanceMeta('dry_run').label).toBe('SIMULADO')
    expect(provenanceMeta('paper_trading').label).toBe('PAPER')
    expect(provenanceMeta('paper').label).toBe('PAPER')
  })

  it('maps projection/forecasting to PROYECCIÓN', () => {
    expect(provenanceMeta('projection').label).toBe('PROYECCIÓN')
  })

  it('never upgrades unknown tokens — falls back honestly', () => {
    const meta = provenanceMeta('some_new_backend_state')
    expect(meta.label).toBe('SOME_NEW_BACKEND_STATE')
    expect(meta.variant).toBe('default')
    expect(provenanceMeta(null).label).toBe('DESCONOCIDO')
    expect(provenanceMeta('').label).toBe('DESCONOCIDO')
    expect(provenanceMeta('unknown').label).toBe('DESCONOCIDO')
  })
})

describe('normalizeProvenanceToken / tradingModeToken', () => {
  it('normalizes case and separators', () => {
    expect(normalizeProvenanceToken('Paper Trading')).toBe('paper_trading')
    expect(normalizeProvenanceToken('DRY-RUN')).toBe('dry_run')
  })

  it('maps trading modes to badge tokens', () => {
    expect(tradingModeToken('real')).toBe('real')
    expect(tradingModeToken('paper_trading')).toBe('paper')
    expect(tradingModeToken('dry_run')).toBe('simulated')
    expect(tradingModeToken(null)).toBe('unknown')
  })
})
