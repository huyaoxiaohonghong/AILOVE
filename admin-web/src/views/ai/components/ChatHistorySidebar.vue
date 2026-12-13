<script setup lang="ts">
import type { AIConversationItem } from '@/api/ai'

defineProps<{
  visible: boolean
  loading: boolean
  conversations: AIConversationItem[]
  activeSessionId: string
  exportingJournal: boolean
  purgingData: boolean
  resolvePersonaEmoji: (personaId?: number | null) => string
}>()

const emit = defineEmits<{
  refresh: []
  select: [conv: AIConversationItem]
  'toggle-pin': [conv: AIConversationItem]
  rename: [conv: AIConversationItem]
  delete: [conv: AIConversationItem]
  'export-journal': []
  'purge-all': []
}>()
</script>

<template>
  <aside v-show="visible" v-loading="loading" class="page-card history-pane">
    <div class="history-head">
      <span>历史会话 ({{ conversations.length }})</span>
      <el-button link type="primary" size="small" icon="Refresh" @click="emit('refresh')" />
    </div>
    <div v-if="conversations.length === 0" class="history-empty">
      暂无历史会话，发起第一轮对话后将自动持久保存
    </div>
    <div v-else class="history-list">
      <div
        v-for="conv in conversations"
        :key="conv.session_id"
        class="history-item"
        :class="{ 'is-active': activeSessionId === conv.session_id, 'is-pinned': conv.is_pinned }"
        @click="emit('select', conv)"
      >
        <div class="history-title-row">
          <span v-if="conv.is_pinned" class="pin-mark" title="已置顶">📌</span>
          <span class="history-title" :title="conv.title">{{ conv.title }}</span>
        </div>
        <div v-if="conv.persona_name" class="history-persona-badge">
          <span>{{ resolvePersonaEmoji(conv.persona_id) }}</span>
          <span>{{ conv.persona_name }}</span>
        </div>
        <div class="history-meta">
          <span class="mono-num history-model">{{ conv.model_name || 'AI' }}</span>
          <span class="history-ops" @click.stop>
            <el-button
              link
              size="small"
              :type="conv.is_pinned ? 'warning' : 'info'"
              :title="conv.is_pinned ? '取消置顶' : '置顶会话'"
              @click="emit('toggle-pin', conv)"
            >
              {{ conv.is_pinned ? '取消' : '置顶' }}
            </el-button>
            <el-button
              link
              size="small"
              type="primary"
              @click="emit('rename', conv)"
            >
              改名
            </el-button>
            <el-button
              link
              size="small"
              type="danger"
              @click="emit('delete', conv)"
            >
              删
            </el-button>
          </span>
        </div>
      </div>
    </div>
    <div class="history-foot-ops">
      <el-button size="small" plain :loading="exportingJournal" @click="emit('export-journal')">
        导出手账 .md
      </el-button>
      <el-button size="small" type="danger" plain :loading="purgingData" @click="emit('purge-all')">
        清空个人数据
      </el-button>
    </div>
  </aside>
</template>

<style scoped>
.history-pane {
  width: 248px;
  flex-shrink: 0;
  display: flex;
  flex-direction: column;
  padding: 14px;
  overflow: hidden;
}

.history-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-size: 13px;
  font-weight: 600;
  color: var(--ailove-ink-primary);
  margin-bottom: 10px;
}

.history-empty {
  font-size: 12.5px;
  color: var(--ailove-ink-muted);
  line-height: 1.6;
  padding: 20px 6px;
  text-align: center;
}

.history-list {
  flex: 1;
  overflow-y: auto;
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.history-item {
  padding: 10px 11px;
  border-radius: 10px;
  border: 1px solid transparent;
  background: var(--ailove-subtle);
  cursor: pointer;
  transition: all 0.15s var(--ailove-ease);
}

.history-item:hover {
  border-color: var(--ailove-brand-200);
}

.history-item.is-active {
  background: var(--ailove-brand-50);
  border-color: var(--ailove-brand-200);
}

.history-item.is-pinned {
  border-left: 3px solid var(--ailove-brand-500);
}

.history-title-row {
  display: flex;
  align-items: center;
  gap: 4px;
  min-width: 0;
}

.pin-mark {
  font-size: 12px;
  flex-shrink: 0;
}

.history-title {
  font-size: 13px;
  font-weight: 500;
  color: var(--ailove-ink-primary);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.history-persona-badge {
  margin-top: 4px;
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 1px 7px;
  border-radius: 999px;
  background: rgba(200, 53, 83, 0.08);
  color: var(--ailove-brand-600);
  font-size: 11px;
  max-width: 100%;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.history-meta {
  margin-top: 5px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
}

.history-model {
  font-size: 11px;
  color: var(--ailove-ink-muted);
}

.history-ops {
  opacity: 0;
  transition: opacity 0.14s;
}

.history-item:hover .history-ops,
.history-item.is-active .history-ops {
  opacity: 1;
}

.history-foot-ops {
  display: flex;
  gap: 8px;
  padding-top: 10px;
  margin-top: 8px;
  border-top: 1px solid var(--ailove-border);
}

@media (max-width: 900px) {
  .history-pane {
    display: none;
  }
}
</style>
