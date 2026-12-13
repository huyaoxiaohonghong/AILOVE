import assert from 'node:assert/strict'
import test from 'node:test'

import {
  analyzeDraftSignal,
  clamp,
  decayPAD,
  getCircadianBaseline,
  mapPADToMood,
  StreamingChoreographyParser,
  UtilityBehaviorScheduler,
  type MascotEmoDirective,
  type MascotToolDirective,
} from '../src/utils/mascotBrain.ts'

test('clamp and circadian baseline handle all day phases accurately', () => {
  assert.equal(clamp(1.8, 0, 1), 1)
  assert.equal(clamp(-2, -1, 1), -1)
  assert.equal(clamp(0.4, 0, 1), 0.4)

  assert.equal(getCircadianBaseline(1).phase, 'late_night')
  assert.equal(getCircadianBaseline(8).phase, 'morning')
  assert.equal(getCircadianBaseline(13).phase, 'noon')
  assert.equal(getCircadianBaseline(16).phase, 'daytime')
  assert.equal(getCircadianBaseline(20).phase, 'evening')
})

test('decayPAD converges toward circadian baseline and mapPADToMood maps prototypes', () => {
  const decayed = decayPAD({ valence: 0.9, arousal: 0.95, affinity: 65 }, 600, 16)
  assert.ok(decayed.valence < 0.9 && decayed.valence > 0.24)
  assert.ok(decayed.arousal < 0.95 && decayed.arousal > 0.36)
  assert.equal(decayed.affinity, 65)

  assert.equal(mapPADToMood(0.78, 0.85), 'excited')
  assert.equal(mapPADToMood(0.65, 0.6), 'happy')
  assert.equal(mapPADToMood(0.1, 0.12), 'sleepy')
  assert.equal(mapPADToMood(-0.58, 0.28), 'comfort')
})

test('analyzeDraftSignal flags heated drafts while ignoring calm or short text', () => {
  assert.equal(analyzeDraftSignal('算了随便你吧，别联系了'), 'heated')
  assert.equal(analyzeDraftSignal('你忙完记得吃饭呀'), null)
  assert.equal(analyzeDraftSignal('算了'), null)
})

test('StreamingChoreographyParser parses split tags cleanly and ignores malformed brackets', () => {
  const emos: MascotEmoDirective[] = []
  const tools: MascotToolDirective[] = []
  const chunks: string[] = []

  const parser = new StreamingChoreographyParser({
    onEmo: (dir) => emos.push(dir),
    onTool: (tool) => tools.push(tool),
    onText: (txt) => chunks.push(txt),
  })

  parser.feed('你好呀[')
  parser.feed('[emo:happy|act:tail_turbo|dv:0.25|da:0.15')
  parser.feed(']]\n先深呼吸一[')
  parser.feed('[普通注释]]，然后再看[[tool:{"type":"open_soften_draft","label":"柔和改写","intensity":"heated"}]]\n建议。')
  parser.feed('[[tool:{bad_json}]]收尾')
  parser.flush()

  assert.equal(emos.length, 1)
  assert.deepEqual(emos[0], { emo: 'happy', act: 'tail_turbo', dv: 0.25, da: 0.15 })
  assert.equal(tools.length, 1)
  assert.equal(tools[0]?.type, 'open_soften_draft')
  assert.equal(tools[0]?.label, '柔和改写')
  assert.equal(chunks.join(''), '你好呀先深呼吸一[[普通注释]]，然后再看建议。收尾')
})

test('UtilityBehaviorScheduler honors drawer suppression and selects idle autonomous behaviors', () => {
  const scheduler = new UtilityBehaviorScheduler()
  assert.equal(
    scheduler.tick({
      idleSec: 30,
      drawerOpen: true,
      minimized: false,
      hour: 1,
      pad: { valence: 0.2, arousal: 0.2, affinity: 40 },
      routePath: '/ai-playground',
    }),
    null,
  )

  const lateNight = scheduler.tick({
    idleSec: 30,
    drawerOpen: false,
    minimized: false,
    hour: 1,
    pad: { valence: 0.14, arousal: 0.14, affinity: 40 },
    routePath: '/dashboard',
  })
  assert.ok(lateNight)
  assert.equal(lateNight.actionId, 'late_night_sleepy')
})
