<script setup lang="ts">
import type { SoftenIntensity } from '@/api/ai'

export interface SoftenDraftFormModel {
  draft_message: string
  intensity: SoftenIntensity
  context: string
}

const visible = defineModel<boolean>('visible', { required: true })

defineProps<{
  intensities: Array<{ code: SoftenIntensity; label: string; desc: string }>
  form: SoftenDraftFormModel
  sending: boolean
}>()

const emit = defineEmits<{
  submit: []
}>()
</script>

<template>
  <el-dialog
    v-model="visible"
    title="🧊 先别发！情绪降温与话术柔化器"
    width="560px"
    destroy-on-close
  >
    <el-form label-position="top">
      <el-form-item label="把气头上/委屈时打好的草稿贴进来" required>
        <el-input
          v-model="form.draft_message"
          type="textarea"
          :rows="3"
          maxlength="2000"
          show-word-limit
          placeholder="例如：算了随便你吧，反正你从来也不在乎我的感受"
        />
      </el-form-item>

      <el-form-item label="此刻你的情绪温度">
        <div class="tone-grid">
          <button
            v-for="lv in intensities"
            :key="lv.code"
            type="button"
            class="tone-card"
            :class="{ 'is-active': form.intensity === lv.code }"
            @click="form.intensity = lv.code"
          >
            <span class="tone-name">{{ lv.label }}</span>
            <span class="tone-desc">{{ lv.desc }}</span>
          </button>
        </div>
      </el-form-item>

      <el-form-item label="前情原因（可选）">
        <el-input
          v-model="form.context"
          maxlength="800"
          placeholder="例如：约定好一起吃晚饭，对方临时放鸽子还没道歉"
          clearable
        />
      </el-form-item>
    </el-form>

    <template #footer>
      <div class="reply-dialog-footer">
        <span class="reply-dialog-hint">🌿 帮你既不委屈自己、又不把关系推向对抗</span>
        <div>
          <el-button @click="visible = false">取消</el-button>
          <el-button type="primary" :loading="sending" @click="emit('submit')">
            降温改写为 3 个版本
          </el-button>
        </div>
      </div>
    </template>
  </el-dialog>
</template>

<style scoped>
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
</style>
