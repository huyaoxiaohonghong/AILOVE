<script setup lang="ts">
import { computed, ref } from 'vue'
import type { AIPersonaItem } from '@/api/ai'

const visible = defineModel<boolean>('visible', { required: true })

const props = defineProps<{
  personas: AIPersonaItem[]
  selectedPersonaId?: number
}>()

const emit = defineEmits<{
  select: [personaId: number | undefined]
}>()

const plazaCategory = ref('all')

const plazaFilteredPersonas = computed(() =>
  plazaCategory.value === 'all'
    ? props.personas
    : props.personas.filter((p) => p.category === plazaCategory.value),
)

const categories = [
  { k: 'all', l: '全部' },
  { k: 'chat_coach', l: '话术' },
  { k: 'dating', l: '约会' },
  { k: 'relationship', l: '关系' },
  { k: 'conflict', l: '修复' },
  { k: 'healing', l: '疗愈' },
]
</script>

<template>
  <el-drawer v-model="visible" title="AI 智能体广场" size="420px">
    <div class="plaza-cats">
      <button
        v-for="cat in categories"
        :key="cat.k"
        type="button"
        class="persona-chip"
        :class="{ 'is-active': plazaCategory === cat.k }"
        @click="plazaCategory = cat.k"
      >
        {{ cat.l }}
      </button>
    </div>

    <div class="plaza-list">
      <div
        class="plaza-card"
        :class="{ 'is-active': selectedPersonaId === undefined }"
        @click="emit('select', undefined)"
      >
        <div class="plaza-card-top">
          <span class="plaza-emoji">✨</span>
          <div>
            <div class="plaza-name">默认直连对话</div>
            <div class="plaza-desc">不使用特定角色，直接采用所选大模型配置与系统提示词</div>
          </div>
        </div>
      </div>

      <div
        v-for="p in plazaFilteredPersonas"
        :key="p.id"
        class="plaza-card"
        :class="{ 'is-active': selectedPersonaId === p.id }"
        @click="emit('select', p.id)"
      >
        <div class="plaza-card-top">
          <span class="plaza-emoji">{{ p.avatar_emoji }}</span>
          <div style="flex: 1; min-width: 0">
            <div class="plaza-name-row">
              <span class="plaza-name">{{ p.name }}</span>
              <span class="plaza-usage mono-num">{{ p.usage_count }} 次</span>
            </div>
            <div class="plaza-desc">{{ p.description }}</div>
          </div>
        </div>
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

.plaza-cats {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-bottom: 14px;
}

.plaza-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.plaza-card {
  border: 1px solid var(--ailove-border);
  background: var(--ailove-surface);
  border-radius: 12px;
  padding: 12px 14px;
  cursor: pointer;
  transition: all 0.18s;
}

.plaza-card:hover,
.plaza-card.is-active {
  border-color: var(--ailove-brand-500);
  background: var(--ailove-brand-50);
}

.plaza-card-top {
  display: flex;
  align-items: flex-start;
  gap: 10px;
}

.plaza-emoji {
  font-size: 22px;
  line-height: 1.2;
}

.plaza-name-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.plaza-name {
  font-size: 14px;
  font-weight: 600;
  color: var(--ailove-ink-primary);
}

.plaza-usage {
  font-size: 11.5px;
  color: var(--ailove-ink-muted);
}

.plaza-desc {
  margin-top: 4px;
  font-size: 12.5px;
  color: var(--ailove-ink-secondary);
  line-height: 1.5;
}
</style>
