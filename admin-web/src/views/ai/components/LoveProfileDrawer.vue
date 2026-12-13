<script setup lang="ts">
import { ref } from 'vue'
import { ElMessage } from '@/plugins/element-plus'
import type { LoveProfilePresets, RelationshipStage } from '@/api/ai'

export interface LoveProfileFormModel {
  relationship_stage: RelationshipStage
  partner_nickname: string
  partner_traits: string[]
  my_traits: string[]
  relationship_goal: string
  communication_taboos: string
  background_notes: string
  auto_inject: boolean
}

const visible = defineModel<boolean>('visible', { required: true })

const props = defineProps<{
  presets: LoveProfilePresets
  form: LoveProfileFormModel
  saving: boolean
}>()

const emit = defineEmits<{
  save: []
  clear: []
}>()

const customPartnerTrait = ref('')

function toggleTraitTag(list: string[], tag: string) {
  const idx = list.indexOf(tag)
  if (idx >= 0) {
    list.splice(idx, 1)
  } else if (list.length < 8) {
    list.push(tag)
  } else {
    ElMessage.warning('最多选择 8 个标签')
  }
}

function addCustomPartnerTrait() {
  const val = customPartnerTrait.value.trim()
  if (!val) return
  if (props.form.partner_traits.includes(val)) {
    customPartnerTrait.value = ''
    return
  }
  if (props.form.partner_traits.length >= 8) {
    ElMessage.warning('对方标签最多添加 8 个')
    return
  }
  props.form.partner_traits.push(val.slice(0, 24))
  customPartnerTrait.value = ''
}
</script>

<template>
  <el-drawer v-model="visible" title="💞 我的情感背景记忆卡" size="460px">
    <div class="love-drawer-body">
      <div class="love-switch-banner">
        <div>
          <div class="love-switch-title">自动注入 AI 对话上下文</div>
          <div class="love-switch-desc">
            开启后，5 大情感智能体将自动结合你的真实处境，无需每次重复交代前情
          </div>
        </div>
        <el-switch v-model="form.auto_inject" />
      </div>

      <el-form label-position="top" class="love-form">
        <el-form-item label="当前所处的情感阶段">
          <div class="chip-grid">
            <button
              v-for="st in presets.stages"
              :key="st.code"
              type="button"
              class="persona-chip"
              :class="{ 'is-active': form.relationship_stage === st.code }"
              @click="
                form.relationship_stage =
                  form.relationship_stage === st.code ? '' : st.code
              "
            >
              <span>{{ st.emoji }}</span>
              <span>{{ st.label }}</span>
            </button>
          </div>
        </el-form-item>

        <el-form-item label="对方称呼（可选，用于个性化称呼）">
          <el-input
            v-model="form.partner_nickname"
            maxlength="32"
            placeholder="例如：TA、小林、学姐、男朋友"
            clearable
          />
        </el-form-item>

        <el-form-item label="对方性格 / 依恋特点（可多选，最多 8 个）">
          <div class="chip-grid">
            <button
              v-for="tag in presets.partner_trait_presets"
              :key="tag"
              type="button"
              class="persona-chip"
              :class="{ 'is-active': form.partner_traits.includes(tag) }"
              @click="toggleTraitTag(form.partner_traits, tag)"
            >
              {{ tag }}
            </button>
          </div>
          <div v-if="form.partner_traits.length" class="selected-tags-row">
            <el-tag
              v-for="t in form.partner_traits"
              :key="t"
              size="small"
              closable
              effect="plain"
              @close="toggleTraitTag(form.partner_traits, t)"
            >
              {{ t }}
            </el-tag>
          </div>
          <div class="custom-tag-row">
            <el-input
              v-model="customPartnerTrait"
              size="small"
              maxlength="24"
              placeholder="补充自定义标签，回车添加"
              @keydown.enter.prevent="addCustomPartnerTrait"
            />
            <el-button size="small" plain @click="addCustomPartnerTrait">添加</el-button>
          </div>
        </el-form-item>

        <el-form-item label="我自己的沟通特点（帮助 AI 避免制造内耗）">
          <div class="chip-grid">
            <button
              v-for="tag in presets.my_trait_presets"
              :key="tag"
              type="button"
              class="persona-chip"
              :class="{ 'is-active': form.my_traits.includes(tag) }"
              @click="toggleTraitTag(form.my_traits, tag)"
            >
              {{ tag }}
            </button>
          </div>
        </el-form-item>

        <el-form-item label="当前最核心的情感诉求 / 目标">
          <el-input
            v-model="form.relationship_goal"
            maxlength="160"
            placeholder="例如：自然推进确认关系 / 化解冷战僵局 / 找回恋爱新鲜感"
            clearable
          />
        </el-form-item>

        <el-form-item label="沟通雷区与注意事项">
          <el-input
            v-model="form.communication_taboos"
            maxlength="300"
            placeholder="例如：对方反感连环追问和说教；异地时差 2 小时"
            clearable
          />
        </el-form-item>

        <el-form-item label="补充背景摘要">
          <el-input
            v-model="form.background_notes"
            type="textarea"
            :rows="3"
            maxlength="1200"
            show-word-limit
            placeholder="简述你们认识多久、最近卡在哪件事上，仅保存在你个人账号下严格隔离"
          />
        </el-form-item>
      </el-form>

      <div class="love-drawer-footer">
        <el-button type="danger" plain @click="emit('clear')">清空档案</el-button>
        <el-button type="primary" :loading="saving" @click="emit('save')">
          保存并生效
        </el-button>
      </div>
    </div>
  </el-drawer>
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

.love-drawer-body {
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.love-switch-banner {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 12px 14px;
  border-radius: 12px;
  background: var(--ailove-brand-50);
  border: 1px solid var(--ailove-brand-200);
}

.love-switch-title {
  font-size: 13.5px;
  font-weight: 600;
  color: var(--ailove-ink-primary);
}

.love-switch-desc {
  margin-top: 2px;
  font-size: 12px;
  color: var(--ailove-ink-secondary);
  line-height: 1.5;
}

.chip-grid {
  display: flex;
  flex-wrap: wrap;
  gap: 7px;
}

.selected-tags-row {
  margin-top: 8px;
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.custom-tag-row {
  margin-top: 8px;
  display: flex;
  gap: 8px;
}

.love-drawer-footer {
  display: flex;
  justify-content: space-between;
  padding-top: 10px;
  border-top: 1px solid var(--ailove-border);
}
</style>
