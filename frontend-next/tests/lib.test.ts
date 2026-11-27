import { describe, expect, it } from 'vitest'
import { unwrap, ApiError, resolvePath } from '@/lib/api'
import { classifyProvenance, provenanceOf } from '@/lib/provenance'

describe('api.unwrap', () => {
  it('unwraps the {version,data} envelope', () => {
    expect(unwrap({ version: '1.0', data: { a: 1 } })).toEqual({ a: 1 })
  })
  it('unwraps data: null', () => {
    expect(unwrap({ version: '1.0', data: null })).toBeNull()
  })
  it('throws on envelope error', () => {
    expect(() => unwrap({ version: '1.0', error: 'boom' })).toThrow(ApiError)
  })
  it('passes through non-envelope payloads', () => {
    expect(unwrap([1, 2])).toEqual([1, 2])
    expect(unwrap({ plain: true })).toEqual({ plain: true })
  })
})

describe('api.resolvePath', () => {
  it('keeps absolute paths and prefixes bare ones', () => {
    expect(resolvePath('/api/health')).toBe('/api/health')
    expect(resolvePath('/direct-work/workbank')).toBe('/direct-work/workbank')
    expect(resolvePath('targets')).toBe('/api/targets')
  })
})

describe('provenance', () => {
  it('classifies the canonical badge set', () => {
    expect(classifyProvenance('paid').label).toBe('REAL')
    expect(classifyProvenance('paper_trading').label).toBe('PAPER')
    expect(classifyProvenance('dry_run').label).toBe('SIMULADO')
    expect(classifyProvenance('pending').label).toBe('PENDIENTE')
    expect(classifyProvenance('unverified').label).toBe('NO_VERIFICADO')
  })
  it('does not classify "unverified" as REAL via substring', () => {
    expect(classifyProvenance('unverified_xyz').label).toBe('NO_VERIFICADO')
  })
  it('handles compound workbank states', () => {
    expect(classifyProvenance('ready_to_deliver').label).toBe('PENDIENTE')
    expect(classifyProvenance('needs_access').label).toBe('PENDIENTE')
    expect(classifyProvenance('delivered').label).toBe('PENDIENTE')
  })
  it('reads the best field from a record — payment_state beats status', () => {
    const meta = provenanceOf({ title: 'x', payment_state: 'advertised', status: 'ready' })
    expect(meta.label).toBe('NO_VERIFICADO')
    expect(provenanceOf({ status: 'paid' }).label).toBe('REAL')
  })
  it('falls back gracefully', () => {
    expect(classifyProvenance('').label).toBe('—')
    expect(classifyProvenance(null).label).toBe('—')
    expect(classifyProvenance('something_weird').label).toBe('DESCONOCIDO')
  })
})
