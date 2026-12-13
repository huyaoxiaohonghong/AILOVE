import assert from 'node:assert/strict'
import test from 'node:test'

import { createStreamFlusher } from '../src/utils/streamFlusher.ts'

test('createStreamFlusher coalesces burst chunks into single flush per interval', async () => {
  const target = { content: '', reasoning: '' }
  let flushCount = 0
  const flusher = createStreamFlusher(target, () => {
    flushCount += 1
  }, 25)

  flusher.pushReasoning('think-1 ')
  flusher.pushReasoning('think-2')
  flusher.pushDelta('hello ')
  flusher.pushDelta('world')

  assert.equal(target.content, '')
  assert.equal(target.reasoning, '')
  assert.equal(flushCount, 0)

  await new Promise((resolve) => setTimeout(resolve, 60))

  assert.equal(target.reasoning, 'think-1 think-2')
  assert.equal(target.content, 'hello world')
  assert.equal(flushCount, 1)

  flusher.dispose()
})

test('createStreamFlusher flush and dispose deliver pending content immediately and leave no extra flush', async () => {
  const target = { content: '', reasoning: '' }
  let flushCount = 0
  const flusher = createStreamFlusher(target, () => {
    flushCount += 1
  }, 80)

  flusher.pushDelta('chunk-a')
  flusher.pushDelta('chunk-b')
  flusher.flush()

  assert.equal(target.content, 'chunk-achunk-b')
  assert.equal(flushCount, 1)

  flusher.pushReasoning('r-last')
  flusher.dispose()

  assert.equal(target.reasoning, 'r-last')
  assert.equal(flushCount, 2)

  await new Promise((resolve) => setTimeout(resolve, 100))
  assert.equal(flushCount, 2)
})
