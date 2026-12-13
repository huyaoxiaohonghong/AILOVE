import assert from 'node:assert/strict'
import { createRequire } from 'node:module'
import test from 'node:test'

const require = createRequire(import.meta.url)

function createMockWxEnv(initialStorage = {}) {
  const storage = { ...initialStorage }
  const appState = { globalData: { token: storage.ailove_wx_token || '', userInfo: null } }
  const requestLog = []

  globalThis.getApp = () => appState
  globalThis.wx = {
    getStorageSync(key) {
      return Object.prototype.hasOwnProperty.call(storage, key) ? storage[key] : ''
    },
    setStorageSync(key, val) {
      storage[key] = val
    },
    removeStorageSync(key) {
      delete storage[key]
    },
    vibrateShort() {},
    request(opts) {
      requestLog.push(opts)
    },
  }

  return { storage, appState, requestLog }
}

test('MiniProgram mascot-brain core algorithms work in zero-dependency runtime', () => {
  createMockWxEnv()
  const brain = require('../../miniprogram/utils/mascot-brain.js')

  assert.equal(brain.clamp(5, 0, 3), 3)
  assert.equal(brain.getCircadianBaseline(2).phase, 'late_night')
  assert.equal(brain.getCircadianBaseline(9).phase, 'morning')
  assert.equal(brain.mapPADToMood(0.78, 0.85), 'excited')

  const decayed = brain.decayPAD({ valence: 0.9, arousal: 0.9, affinity: 50 }, 500, 15)
  assert.ok(decayed.valence < 0.9)

  const emos = []
  const tools = []
  const texts = []
  const parser = new brain.StreamingChoreographyParser({
    onEmo: (e) => emos.push(e),
    onTool: (t) => tools.push(t),
    onText: (s) => texts.push(s),
  })
  parser.feed('抱抱你[[emo:comfort|act:hug|dv:0.1|da:-0.1]]\n别[')
  parser.feed('[ordinary]]慌[[tool:{"type":"open_reply_helper","label":"军师支招"}]]\n马上好')
  parser.flush()

  assert.equal(emos.length, 1)
  assert.equal(emos[0].emo, 'comfort')
  assert.equal(tools.length, 1)
  assert.equal(tools[0].type, 'open_reply_helper')
  assert.equal(texts.join(''), '抱抱你别[[ordinary]]慌马上好')
})

test('request.js single-flight relogin coalesces 4 simultaneous 401 responses cleanly', async () => {
  const { storage, requestLog } = createMockWxEnv({ ailove_wx_token: 'old-tok' })
  const reqPath = require.resolve('../../miniprogram/utils/request.js')
  delete require.cache[reqPath]
  const { request, registerUnauthorizedRelogin, TOKEN_KEY } = require(reqPath)

  let reloginCount = 0
  registerUnauthorizedRelogin(async () => {
    reloginCount += 1
    await new Promise((r) => setTimeout(r, 15))
    storage[TOKEN_KEY] = 'new-tok'
  })

  let seq = 0
  globalThis.wx.request = (opts) => {
    seq += 1
    requestLog.push(opts)
    const auth = opts.header.Authorization || ''
    setTimeout(() => {
      if (auth === 'Bearer old-tok') {
        opts.success({ statusCode: 401, data: { code: 401, message: 'expired' } })
      } else if (auth === 'Bearer new-tok') {
        opts.success({ statusCode: 200, data: { code: 0, data: { ok: new URL(opts.url).pathname.replace(/^\/api\/v1/, '') } } })
      } else {
        opts.success({ statusCode: 401, data: { code: 401, message: 'missing' } })
      }
    }, 5)
  }

  const results = await Promise.all([
    request({ url: '/a' }),
    request({ url: '/b' }),
    request({ url: '/c' }),
    request({ url: '/d' }),
  ])

  assert.equal(reloginCount, 1)
  assert.equal(storage[TOKEN_KEY], 'new-tok')
  assert.deepEqual(
    results.map((r) => r.ok),
    ['/a', '/b', '/c', '/d'],
  )
  assert.equal(requestLog.length, 8)
})

test('request.js preserves new token and skips redundant relogin when a staggered request returns late 401', async () => {
  const { storage } = createMockWxEnv({ ailove_wx_token: 'old-tok' })
  const reqPath = require.resolve('../../miniprogram/utils/request.js')
  delete require.cache[reqPath]
  const { request, registerUnauthorizedRelogin, TOKEN_KEY } = require(reqPath)

  let reloginCount = 0
  registerUnauthorizedRelogin(async () => {
    reloginCount += 1
    await new Promise((r) => setTimeout(r, 10))
    storage[TOKEN_KEY] = 'new-tok'
  })

  globalThis.wx.request = (opts) => {
    const auth = opts.header.Authorization || ''
    const path = new URL(opts.url).pathname.replace(/^\/api\/v1/, '')
    if (path === '/fast' && auth === 'Bearer old-tok') {
      setTimeout(() => {
        opts.success({ statusCode: 401, data: { code: 401, message: 'expired' } })
      }, 2)
    } else if (path === '/slow' && auth === 'Bearer old-tok') {
      // 模拟 slow 请求在 fast 已经重登并写入 new-tok 之后才姗姗来迟返回 401
      setTimeout(() => {
        opts.success({ statusCode: 401, data: { code: 401, message: 'late expired' } })
      }, 45)
    } else if (auth === 'Bearer new-tok') {
      setTimeout(() => {
        opts.success({ statusCode: 200, data: { code: 0, data: { url: path } } })
      }, 2)
    }
  }

  const [resFast, resSlow] = await Promise.all([
    request({ url: '/fast' }),
    request({ url: '/slow' }),
  ])

  assert.equal(reloginCount, 1)
  assert.equal(storage[TOKEN_KEY], 'new-tok')
  assert.deepEqual(resFast, { url: '/fast' })
  assert.deepEqual(resSlow, { url: '/slow' })
})
