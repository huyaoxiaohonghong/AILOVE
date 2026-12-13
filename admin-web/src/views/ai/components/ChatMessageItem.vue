<script setup lang="ts">
import { computed } from 'vue'
import { renderMarkdown } from '@/utils/markdown'
import type { ChatBubble } from './types'

const props = defineProps<{
  msg: ChatBubble
  canRegenerate: boolean
  sending: boolean
}>()

const emit = defineEmits<{
  'file-insight': [msg: ChatBubble]
  favorite: [msg: ChatBubble]
  copy: [text: string]
  regenerate: []
}>()

// 按消息组件粒度 memoize Markdown HTML，流式增量仅重绘当前末条消息
const renderedHtml = computed(() =>
  props.msg.role === 'assistant' && !props.msg.isError && props.msg.content
    ? renderMarkdown(props.msg.content)
    : '',
)
</script>

<template>
  <div
    class="message-row"
    :class="msg.role === 'user' ? 'is-user' : 'is-assistant'"
  >
    <div class="bubble">
      <div class="bubble-role-row">
        <span class="bubble-role">
          {{ msg.role === 'user' ? '我' : msg.modelLabel || 'AILOVE Assistant' }}
        </span>
        <span v-if="msg.role === 'assistant' && msg.loveProfileInjected" class="profile-injected-tag">
          💞 已结合情感档案
        </span>
      </div>
      <details v-if="msg.reasoning" class="reasoning-box" open>
        <summary>深度思考过程 (Reasoning)</summary>
        <div class="reasoning-text">{{ msg.reasoning }}</div>
      </details>

      <div v-if="msg.role === 'user'" class="bubble-plain">{{ msg.content }}</div>
      <div
        v-else-if="msg.isError || !msg.content"
        class="bubble-plain"
        :class="{ 'is-error': msg.isError }"
      >
        {{ msg.content || (msg.reasoning ? '正在整理最终回答...' : '正在思考...') }}
      </div>
      <div
        v-else
        class="markdown-body"
        v-html="renderedHtml"
      />

      <!-- 情绪关怀护栏暖心提示卡 -->
      <div
        v-if="msg.role === 'assistant' && msg.emotionCare"
        class="emotion-care-card"
        :class="msg.emotionCare.level === 'crisis' ? 'is-crisis' : 'is-distress'"
      >
        <div class="emotion-care-title">
          {{ msg.emotionCare.level === 'crisis' ? '🤍' : '🌙' }} {{ msg.emotionCare.title }}
        </div>
        <p class="emotion-care-desc">{{ msg.emotionCare.message }}</p>
        <div v-if="msg.emotionCare.hotlines?.length" class="emotion-hotlines">
          <button
            v-for="h in msg.emotionCare.hotlines"
            :key="h.name"
            type="button"
            class="hotline-pill"
            @click="emit('copy', h.phone)"
          >
            <span>{{ h.name }}</span>
            <strong class="mono-num">{{ h.phone }}</strong>
          </button>
        </div>
      </div>

      <!-- 调用的知识库 Skill 与 Wiki 词条溯源 -->
      <div
        v-if="msg.role === 'assistant' && msg.invokedSkills?.length"
        class="skill-citation-box"
      >
        <div v-for="sk in msg.invokedSkills" :key="sk.id" class="skill-cite-row">
          <el-tag size="small" type="success" effect="plain">
            🧩 已调用 Skill · {{ sk.name }} (/skill:{{ sk.slug }})
          </el-tag>
          <div v-if="sk.citations?.length" class="skill-cite-chips">
            <span
              v-for="c in sk.citations"
              :key="`${c.page_path}-${c.title}`"
              class="skill-cite-chip"
              :title="c.excerpt"
            >
              📖 {{ c.title }} ({{ c.page_path }})
            </span>
          </div>
        </div>
      </div>

      <div v-if="msg.role === 'assistant' && msg.content" class="bubble-actions">
        <span v-if="msg.tokenUsage" class="bubble-token mono-num">
          Tokens · {{ msg.tokenUsage }}
        </span>
        <div class="bubble-btns">
          <button
            v-if="msg.invokedSkills?.length && !sending"
            type="button"
            class="mini-action-btn"
            @click="emit('file-insight', msg)"
          >
            {{ msg.insightFiled ? '✅ 已回流 Wiki' : '📝 沉淀回 Wiki' }}
          </button>
          <button type="button" class="mini-action-btn" @click="emit('favorite', msg)">
            ⭐ 收藏
          </button>
          <button type="button" class="mini-action-btn" @click="emit('copy', msg.content)">
            复制全文
          </button>
          <button
            v-if="canRegenerate"
            type="button"
            class="mini-action-btn"
            @click="emit('regenerate')"
          >
            重新生成
          </button>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.message-row {
  display: flex;
}

.message-row.is-user {
  justify-content: flex-end;
}

.bubble {
  max-width: 84%;
  padding: 18px 22px;
  border-radius: 18px;
  background: #ffffff;
  border: 1px solid var(--ailove-border);
  box-shadow: var(--ailove-shadow-card);
}

.message-row.is-user .bubble {
  max-width: 74%;
  padding: 14px 18px;
  background: #fdf2f4;
  color: var(--ailove-ink-primary);
  border: 1px solid #f4cdd5;
  border-bottom-right-radius: 6px;
  box-shadow: 0 2px 10px rgba(162, 15, 57, 0.05);
}

.bubble-role {
  font-size: 12px;
  font-weight: 600;
  color: var(--ailove-ink-secondary);
  margin-bottom: 6px;
}

.bubble-role-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 6px;
}

.bubble-role-row .bubble-role {
  margin-bottom: 0;
}

.profile-injected-tag {
  font-size: 11px;
  padding: 1px 7px;
  border-radius: 999px;
  background: var(--ailove-brand-50);
  color: var(--ailove-brand-600);
  border: 1px solid var(--ailove-brand-200);
  white-space: nowrap;
}

.reasoning-box {
  margin: 8px 0 12px;
  padding: 10px 14px;
  border-radius: 12px;
  background: var(--ailove-subtle);
  border-left: 3px solid var(--ailove-brand-600);
  font-size: 12.5px;
  color: var(--ailove-ink-secondary);
}

.reasoning-box summary {
  cursor: pointer;
  font-weight: 600;
  color: var(--ailove-ink-muted);
  margin-bottom: 4px;
}

.reasoning-text {
  white-space: pre-wrap;
  line-height: 1.6;
}

.bubble-plain {
  font-size: 14px;
  line-height: 1.65;
  white-space: pre-wrap;
  word-break: break-word;
}

.bubble-plain.is-error {
  color: var(--el-color-danger);
}

.bubble-actions {
  margin-top: 8px;
  padding-top: 6px;
  border-top: 1px dashed var(--ailove-border);
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}

.bubble-token {
  font-size: 11px;
  color: var(--ailove-ink-muted);
}

.bubble-btns {
  margin-left: auto;
  display: flex;
  gap: 8px;
}

.mini-action-btn {
  border: none;
  background: transparent;
  padding: 2px 6px;
  border-radius: 6px;
  font-size: 11.5px;
  color: var(--ailove-ink-muted);
  cursor: pointer;
  transition: all 0.14s;
}

.mini-action-btn:hover {
  background: var(--ailove-subtle);
  color: var(--ailove-brand-600);
}

/* Markdown 富文本排版样式 */
.markdown-body {
  font-size: 14px;
  line-height: 1.7;
  color: var(--ailove-ink-primary);
  word-break: break-word;
}

.markdown-body :deep(.md-p) {
  margin: 0 0 8px;
}

.markdown-body :deep(.md-p:last-child) {
  margin-bottom: 0;
}

.markdown-body :deep(.md-h) {
  margin: 12px 0 6px;
  font-family: var(--ailove-font-display);
  font-weight: 700;
  color: var(--ailove-ink-primary);
}

.markdown-body :deep(.md-h1) {
  font-size: 18px;
}
.markdown-body :deep(.md-h2) {
  font-size: 16px;
}
.markdown-body :deep(.md-h3),
.markdown-body :deep(.md-h4) {
  font-size: 14.5px;
}

.markdown-body :deep(.md-list) {
  margin: 6px 0 8px;
  padding-left: 20px;
}

.markdown-body :deep(.md-list li) {
  margin: 3px 0;
}

.markdown-body :deep(.md-quote) {
  margin: 8px 0;
  padding: 6px 12px;
  border-left: 3px solid var(--ailove-brand-400);
  background: var(--ailove-subtle);
  border-radius: 0 8px 8px 0;
  color: var(--ailove-ink-secondary);
}

.markdown-body :deep(.md-hr) {
  border: none;
  border-top: 1px solid var(--ailove-border);
  margin: 12px 0;
}

.markdown-body :deep(.md-inline-code) {
  font-family: var(--ailove-font-mono);
  font-size: 12.5px;
  background: rgba(200, 53, 83, 0.08);
  color: #b52c49;
  padding: 1px 6px;
  border-radius: 5px;
}

.markdown-body :deep(.md-code-block) {
  margin: 8px 0;
  border-radius: 10px;
  overflow: hidden;
  border: 1px solid rgba(26, 22, 29, 0.14);
  background: #1d1922;
}

.markdown-body :deep(.md-code-head) {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 6px 12px;
  background: #27222d;
  border-bottom: 1px solid rgba(255, 255, 255, 0.08);
}

.markdown-body :deep(.md-code-lang) {
  font-family: var(--ailove-font-mono);
  font-size: 11px;
  color: #c7bfd0;
  text-transform: lowercase;
}

.markdown-body :deep(.md-copy-btn) {
  border: 1px solid rgba(255, 255, 255, 0.18);
  background: transparent;
  color: #e6e0ec;
  border-radius: 6px;
  padding: 2px 8px;
  font-size: 11px;
  cursor: pointer;
}

.markdown-body :deep(.md-copy-btn:hover) {
  background: rgba(255, 255, 255, 0.1);
}

.markdown-body :deep(.md-pre) {
  margin: 0;
  padding: 12px 14px;
  overflow-x: auto;
  font-family: var(--ailove-font-mono);
  font-size: 12.5px;
  line-height: 1.55;
  color: #f3eff7;
}

.markdown-body :deep(.md-table-wrap) {
  overflow-x: auto;
  margin: 8px 0;
}

.markdown-body :deep(.md-table) {
  width: 100%;
  border-collapse: collapse;
  font-size: 13px;
}

.markdown-body :deep(.md-table th),
.markdown-body :deep(.md-table td) {
  border: 1px solid var(--ailove-border);
  padding: 6px 10px;
  text-align: left;
}

.markdown-body :deep(.md-table th) {
  background: var(--ailove-subtle);
  font-weight: 600;
}

.markdown-body :deep(.md-link) {
  color: var(--ailove-brand-600);
  text-decoration: underline;
}

.emotion-care-card {
  margin-top: 10px;
  padding: 11px 13px;
  border-radius: 12px;
  border: 1px solid #f2c6cf;
  background: linear-gradient(135deg, #fff6f7 0%, #fffaf4 100%);
}

.emotion-care-card.is-crisis {
  border-color: #d84361;
  background: linear-gradient(135deg, #fff1f3 0%, #fff7ed 100%);
  box-shadow: 0 3px 12px rgba(200, 53, 83, 0.12);
}

.emotion-care-title {
  font-size: 13px;
  font-weight: 700;
  color: #9f1f3a;
  margin-bottom: 4px;
}

.emotion-care-desc {
  margin: 0 0 8px;
  font-size: 12.5px;
  line-height: 1.6;
  color: var(--ailove-ink-secondary);
}

.emotion-hotlines {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.hotline-pill {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 4px 10px;
  border-radius: 999px;
  border: 1px solid #efc2cb;
  background: #ffffff;
  color: #9f1f3a;
  font-size: 12px;
  cursor: pointer;
  transition: all 0.15s;
}

.hotline-pill:hover {
  background: #fff1f3;
  border-color: #c83553;
}

.skill-citation-box {
  margin-top: 12px;
  padding: 10px 12px;
  border-radius: 12px;
  background: var(--ailove-success-bg);
  border: 1px solid var(--ailove-success-border);
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.skill-cite-row {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.skill-cite-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.skill-cite-chip {
  font-size: 11.5px;
  color: var(--ailove-success);
  background: #ffffff;
  border: 1px solid var(--ailove-success-border);
  border-radius: 999px;
  padding: 3px 10px;
}
</style>
