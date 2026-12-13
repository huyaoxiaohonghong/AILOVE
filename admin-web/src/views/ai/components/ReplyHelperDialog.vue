<script setup lang="ts">
import { ref } from 'vue'
import { ElMessage } from '@/plugins/element-plus'
import type { ReplyHelperPresets, ReplyHelperScene, ReplyHelperTone } from '@/api/ai'

export interface ReplyHelperFormModel {
  partner_message: string
  scene: ReplyHelperScene
  tone: ReplyHelperTone
  context: string
  my_intent: string
}

const visible = defineModel<boolean>('visible', { required: true })
const images = defineModel<string[]>('images', { required: true })

defineProps<{
  presets: ReplyHelperPresets
  form: ReplyHelperFormModel
  loveProfileActive: boolean
  sending: boolean
}>()

const emit = defineEmits<{
  submit: []
}>()

const replyFileInputRef = ref<HTMLInputElement | null>(null)

function compressImageToDataUrl(file: File, maxDim = 1280): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onerror = () => reject(new Error('读取图片失败'))
    reader.onload = () => {
      const img = new Image()
      img.onerror = () => reject(new Error('解析图片失败'))
      img.onload = () => {
        const scale = Math.min(1, maxDim / Math.max(img.width, img.height))
        const w = Math.max(1, Math.round(img.width * scale))
        const h = Math.max(1, Math.round(img.height * scale))
        const canvas = document.createElement('canvas')
        canvas.width = w
        canvas.height = h
        const ctx = canvas.getContext('2d')
        if (!ctx) {
          resolve(String(reader.result || ''))
          return
        }
        ctx.drawImage(img, 0, 0, w, h)
        resolve(canvas.toDataURL('image/jpeg', 0.82))
      }
      img.src = String(reader.result || '')
    }
    reader.readAsDataURL(file)
  })
}

async function handleReplyImageChange(evt: Event) {
  const input = evt.target as HTMLInputElement | null
  const files = Array.from(input?.files || [])
  if (!files.length) return
  const remain = Math.max(0, 3 - images.value.length)
  for (const file of files.slice(0, remain)) {
    try {
      const dataUrl = await compressImageToDataUrl(file)
      images.value.push(dataUrl)
    } catch {
      ElMessage.warning(`截图 ${file.name} 处理失败`)
    }
  }
  if (input) input.value = ''
}

function removeReplyImage(idx: number) {
  images.value.splice(idx, 1)
}
</script>

<template>
  <el-dialog
    v-model="visible"
    title="💬 帮我回消息 2.0 · 识图拆解与高情商备选"
    width="600px"
    destroy-on-close
  >
    <el-form label-position="top">
      <el-form-item label="微信聊天截图（可选，最多 3 张，自动识别双方发言与潜台词）">
        <div class="upload-shot-row">
          <div v-for="(imgUrl, i) in images" :key="i" class="shot-thumb-box">
            <img :src="imgUrl" class="shot-thumb-img" alt="聊天截图预览" />
            <button type="button" class="shot-del-btn" @click="removeReplyImage(i)">×</button>
          </div>
          <button
            v-if="images.length < 3"
            type="button"
            class="shot-add-btn"
            @click="replyFileInputRef?.click()"
          >
            <span>＋ 上传截图</span>
            <small>{{ images.length }}/3</small>
          </button>
          <input
            ref="replyFileInputRef"
            type="file"
            accept="image/jpeg,image/png,image/webp"
            multiple
            style="display: none"
            @change="handleReplyImageChange"
          />
        </div>
        <div class="vision-status-hint">
          {{
            presets.has_vision_model
              ? `👁️ 已就绪识图引擎：${presets.vision_model_label}`
              : '💡 上传截图需先在「AI 模型配置」启用 deepseek-flash 或通义千问 VL（未填 Key 时为演示模式）'
          }}
        </div>
      </el-form-item>

      <el-form-item label="粘贴对方发来的原话 / 补充说明（上传截图时可选）">
        <el-input
          v-model="form.partner_message"
          type="textarea"
          :rows="3"
          maxlength="2000"
          show-word-limit
          placeholder="例如：最近项目真的太忙了，改天有空再约你吧"
        />
      </el-form-item>

      <el-form-item label="当前互动场景">
        <div class="chip-grid">
          <button
            v-for="sc in presets.scenes"
            :key="sc.code"
            type="button"
            class="persona-chip"
            :class="{ 'is-active': form.scene === sc.code }"
            :title="sc.desc"
            @click="form.scene = sc.code"
          >
            {{ sc.label }}
          </button>
        </div>
      </el-form-item>

      <el-form-item label="期望回复语气">
        <div class="tone-grid">
          <button
            v-for="tn in presets.tones"
            :key="tn.code"
            type="button"
            class="tone-card"
            :class="{ 'is-active': form.tone === tn.code }"
            @click="form.tone = tn.code"
          >
            <span class="tone-name">{{ tn.label }}</span>
            <span class="tone-desc">{{ tn.desc }}</span>
          </button>
        </div>
      </el-form-item>

      <el-form-item label="我真实想表达的核心意思（可选）">
        <el-input
          v-model="form.my_intent"
          maxlength="400"
          placeholder="例如：想体面收尾不显得粘人，同时留个轻松小钩子"
          clearable
        />
      </el-form-item>

      <el-form-item label="前文背景补充（可选）">
        <el-input
          v-model="form.context"
          maxlength="800"
          placeholder="例如：之前聊得很热络，这两天回复间隔突然拉长"
          clearable
        />
      </el-form-item>
    </el-form>

    <template #footer>
      <div class="reply-dialog-footer">
        <span class="reply-dialog-hint">
          {{
            loveProfileActive
              ? '💞 将自动结合你的情感档案记忆卡生成建议'
              : '💡 搭配「情感档案」记忆卡效果更贴合'
          }}
        </span>
        <div>
          <el-button @click="visible = false">取消</el-button>
          <el-button type="primary" :loading="sending" @click="emit('submit')">
            立即拆解并生成 3 条回复
          </el-button>
        </div>
      </div>
    </template>
  </el-dialog>
</template>

<style scoped>
.persona-chip {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 6px 14px;
  border-radius: 999px;
  border: 1px solid var(--ailove-border);
  background: #ffffff;
  color: var(--ailove-ink-secondary);
  font-size: 12.5px;
  font-weight: 500;
  cursor: pointer;
  transition: all 0.16s var(--ailove-ease);
}

.persona-chip:hover {
  border-color: var(--ailove-brand-400);
  color: var(--ailove-brand-600);
}

.persona-chip.is-active {
  background: var(--ailove-brand-50);
  border-color: var(--ailove-brand-400);
  color: var(--ailove-brand-600);
  font-weight: 600;
}

.chip-grid {
  display: flex;
  flex-wrap: wrap;
  gap: 7px;
}

.tone-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px;
  width: 100%;
}

.tone-card {
  text-align: left;
  padding: 9px 11px;
  border-radius: 10px;
  border: 1px solid var(--ailove-border);
  background: var(--ailove-subtle);
  cursor: pointer;
  display: flex;
  flex-direction: column;
  gap: 2px;
  transition: all 0.15s;
}

.tone-card:hover,
.tone-card.is-active {
  border-color: var(--ailove-brand-500);
  background: var(--ailove-brand-50);
}

.tone-name {
  font-size: 13px;
  font-weight: 600;
  color: var(--ailove-ink-primary);
}

.tone-desc {
  font-size: 11.5px;
  color: var(--ailove-ink-secondary);
  line-height: 1.4;
}

.reply-dialog-footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}

.reply-dialog-hint {
  font-size: 12px;
  color: var(--ailove-ink-muted);
}

.upload-shot-row {
  display: flex;
  gap: 10px;
  flex-wrap: wrap;
}

.shot-thumb-box {
  position: relative;
  width: 78px;
  height: 78px;
  border-radius: 10px;
  overflow: hidden;
  border: 1px solid var(--ailove-border);
}

.shot-thumb-img {
  width: 100%;
  height: 100%;
  object-fit: cover;
}

.shot-del-btn {
  position: absolute;
  top: 2px;
  right: 2px;
  width: 20px;
  height: 20px;
  border-radius: 50%;
  border: none;
  background: rgba(0, 0, 0, 0.55);
  color: #fff;
  cursor: pointer;
  line-height: 1;
}

.shot-add-btn {
  width: 78px;
  height: 78px;
  border-radius: 10px;
  border: 1px dashed var(--ailove-brand-400);
  background: var(--ailove-brand-50);
  color: var(--ailove-brand-600);
  cursor: pointer;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 4px;
  font-size: 12px;
}

.vision-status-hint {
  margin-top: 6px;
  font-size: 12px;
  color: var(--ailove-ink-muted);
}
</style>
