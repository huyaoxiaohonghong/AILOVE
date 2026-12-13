<script setup lang="ts">
import { ref } from 'vue'
import { ElMessage } from '@/plugins/element-plus'
import type { FavoriteReplyItem } from '@/api/ai'

const visible = defineModel<boolean>('visible', { required: true })
const filter = defineModel<string>('filter', { required: true })

defineProps<{
  items: FavoriteReplyItem[]
  loading: boolean
}>()

const emit = defineEmits<{
  'filter-change': []
  'add-manual': [payload: { content: string; note: string }]
  copy: [content: string]
  delete: [id: number]
}>()

const newFavContent = ref('')
const newFavNote = ref('')

const categories = [
  { k: 'all', l: '全部' },
  { k: 'reply_helper', l: '回消息' },
  { k: 'soften', l: '先别发' },
  { k: 'chat', l: '对话' },
  { k: 'custom', l: '自定义' },
]

function selectCategory(key: string) {
  filter.value = key
  emit('filter-change')
}

function submitManual() {
  const content = newFavContent.value.trim()
  if (!content) {
    ElMessage.warning('请输入要收藏的话术')
    return
  }
  emit('add-manual', {
    content,
    note: newFavNote.value.trim(),
  })
  newFavContent.value = ''
  newFavNote.value = ''
}
</script>

<template>
  <el-drawer v-model="visible" title="⭐ 高情商话术收藏夹" size="440px">
    <div class="plaza-cats" style="margin-bottom: 12px">
      <button
        v-for="cat in categories"
        :key="cat.k"
        type="button"
        class="persona-chip"
        :class="{ 'is-active': filter === cat.k }"
        @click="selectCategory(cat.k)"
      >
        {{ cat.l }}
      </button>
    </div>

    <div class="fav-add-box">
      <el-input
        v-model="newFavContent"
        type="textarea"
        :rows="2"
        placeholder="手动存入一句高情商话术/破冰金句..."
        maxlength="1200"
      />
      <div class="fav-add-row">
        <el-input v-model="newFavNote" size="small" placeholder="适用备注（可选）" clearable />
        <el-button size="small" type="primary" plain @click="submitManual">保存</el-button>
      </div>
    </div>

    <div v-loading="loading" class="fav-list">
      <el-empty v-if="items.length === 0" description="暂无收藏话术，可在对话或工具结果中点击「⭐ 收藏」" />
      <div v-for="fav in items" :key="fav.id" class="fav-card">
        <div class="fav-head">
          <el-tag size="small" effect="plain">{{ fav.scene_label || fav.category }}</el-tag>
          <div>
            <el-button link size="small" type="primary" @click="emit('copy', fav.content)">复制</el-button>
            <el-button link size="small" type="danger" @click="emit('delete', fav.id)">删除</el-button>
          </div>
        </div>
        <div class="fav-content">{{ fav.content }}</div>
        <div v-if="fav.note" class="fav-note">备注：{{ fav.note }}</div>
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

.fav-add-box {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin-bottom: 14px;
  padding: 10px;
  border-radius: 10px;
  background: var(--ailove-subtle);
  border: 1px solid var(--ailove-border);
}

.fav-add-row {
  display: flex;
  gap: 8px;
}

.fav-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.fav-card {
  padding: 12px;
  border-radius: 10px;
  border: 1px solid var(--ailove-border);
  background: #fff;
}

.fav-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 6px;
}

.fav-content {
  font-size: 13.5px;
  line-height: 1.6;
  color: var(--ailove-ink-primary);
  white-space: pre-wrap;
}

.fav-note {
  margin-top: 6px;
  font-size: 12px;
  color: var(--ailove-ink-muted);
}
</style>
