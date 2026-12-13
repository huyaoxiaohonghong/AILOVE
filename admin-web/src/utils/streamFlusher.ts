export interface StreamTarget {
  content: string
  reasoning?: string
}

export interface StreamFlusher {
  pushReasoning: (chunk: string) => void
  pushDelta: (chunk: string) => void
  flush: () => void
  dispose: () => void
}

/**
 * 批量合并高频 SSE chunk 更新，按固定间隔触发单次响应式渲染，减少 Markdown 重绘开销。
 */
export function createStreamFlusher<T extends StreamTarget>(
  target: T,
  onFlushed: () => void,
  intervalMs = 40,
): StreamFlusher {
  let pendingReasoning = ''
  let pendingDelta = ''
  let timer: ReturnType<typeof setTimeout> | null = null

  const flush = () => {
    if (timer !== null) {
      clearTimeout(timer)
      timer = null
    }
    let changed = false
    if (pendingReasoning) {
      target.reasoning = (target.reasoning || '') + pendingReasoning
      pendingReasoning = ''
      changed = true
    }
    if (pendingDelta) {
      target.content += pendingDelta
      pendingDelta = ''
      changed = true
    }
    if (changed) {
      onFlushed()
    }
  }

  const schedule = () => {
    if (timer !== null) return
    timer = setTimeout(flush, intervalMs)
  }

  return {
    pushReasoning: (chunk: string) => {
      pendingReasoning += chunk
      schedule()
    },
    pushDelta: (chunk: string) => {
      pendingDelta += chunk
      schedule()
    },
    flush,
    dispose: () => {
      flush()
    },
  }
}
