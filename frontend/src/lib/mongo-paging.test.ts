import { describe, expect, it } from 'vitest'
import {
  canGoNext,
  canGoPrevious,
  goNext,
  goPrevious,
  initialPage,
  reset,
  withResult,
} from './mongo-paging'

describe('mongo paging', () => {
  it('starts on the first page with nothing before or after', () => {
    const page = initialPage(20)
    expect(canGoPrevious(page)).toBe(false)
    expect(canGoNext(page)).toBe(false)
  })

  it('moves to the offset the server reports', () => {
    const first = withResult(initialPage(20), 20)
    expect(canGoNext(first)).toBe(true)
    const second = goNext(first)
    expect(second).toMatchObject({ offset: 20, nextOffset: null })
    expect(canGoPrevious(second)).toBe(true)
  })

  it('does not advance past the last page', () => {
    const last = withResult(initialPage(20), null)
    expect(goNext(last)).toBe(last)
  })

  it('goes back through the offsets actually visited', () => {
    // Pages can be shorter than the limit (oversized documents), so offset - limit is wrong.
    let state = withResult(initialPage(20), 7)
    state = withResult(goNext(state), 15)
    state = goNext(state)
    expect(state.offset).toBe(15)
    state = goPrevious(state)
    expect(state.offset).toBe(7)
    state = goPrevious(state)
    expect(state.offset).toBe(0)
    expect(canGoPrevious(state)).toBe(false)
    expect(goPrevious(state)).toBe(state)
  })

  it('resets to the first page when the query or page size changes', () => {
    const state = { offset: 60, limit: 20, nextOffset: 80, history: [0, 20, 40] }
    expect(reset(state)).toEqual({ offset: 0, limit: 20, nextOffset: null, history: [] })
    expect(reset(state, 50).limit).toBe(50)
  })
})
