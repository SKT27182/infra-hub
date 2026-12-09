export interface PageState {
  offset: number
  limit: number
  /** Offset of the next page as reported by the server, or null on the last page. */
  nextOffset: number | null
  /** Offsets of the pages already visited, oldest first (pages can have uneven sizes). */
  history: number[]
}

export function initialPage(limit = 20): PageState {
  return { offset: 0, limit, nextOffset: null, history: [] }
}

/** Record a find result (the server tells us where the next page starts). */
export function withResult(state: PageState, nextOffset: number | null): PageState {
  return { ...state, nextOffset }
}

export function canGoNext(state: PageState): boolean {
  return state.nextOffset !== null
}

export function canGoPrevious(state: PageState): boolean {
  return state.history.length > 0
}

export function goNext(state: PageState): PageState {
  return state.nextOffset === null
    ? state
    : {
        ...state,
        offset: state.nextOffset,
        nextOffset: null,
        history: [...state.history, state.offset],
      }
}

export function goPrevious(state: PageState): PageState {
  if (state.history.length === 0) return state
  return {
    ...state,
    offset: state.history[state.history.length - 1],
    nextOffset: null,
    history: state.history.slice(0, -1),
  }
}

/** A new query or page size always starts from the first page. */
export function reset(state: PageState, limit = state.limit): PageState {
  return initialPage(limit)
}
