<script setup lang="ts">
import { computed } from 'vue'
import { MagicStick, Reading } from '@/components/icons/nbIcons'
import type { KBDetailResult, KBTestCitationItem, KBVisibility } from '@/api/kb'
import { useAuthStore } from '@/stores/auth'

const testQueryText = defineModel<string>('testQueryText', { required: true })
const authStore = useAuthStore()
const canPublishPublic = computed(() => authStore.hasPermission('kb:manage'))

defineProps<{
  detail: KBDetailResult | null
  canManage: boolean
  skillForm: {
    name: string
    slug: string
    description: string
    triggersText: string
    visibility: KBVisibility
    skill_md: string
  }
  publishingSkill: boolean
  testingQuery: boolean
  testCitations: KBTestCitationItem[]
}>()

const emit = defineEmits<{
  'toggle-enabled': [enabled: boolean]
  publish: [useAutoTemplate: boolean]
  'test-query': []
}>()
</script>

<template>
  <div class="skill-layout">
    <div class="skill-form-card">
      <div class="card-head">
        <strong>将当前知识库封装为可调用 Skill</strong>
        <el-switch
          v-if="detail?.skill && canManage"
          :model-value="detail.skill.is_enabled"
          active-text="已启用调用"
          inactive-text="已暂停"
          @change="(val: boolean) => emit('toggle-enabled', val)"
        />
      </div>
      <el-form label-width="96px" size="small">
        <el-form-item label="Skill 名称">
          <el-input v-model="skillForm.name" :disabled="!canManage" />
        </el-form-item>
        <el-form-item label="触发 Slug">
          <el-input
            v-model="skillForm.slug"
            :disabled="!canManage || Boolean(detail?.skill)"
            placeholder="支持 /skill:slug 直接呼出"
          />
        </el-form-item>
        <el-form-item label="触发关键词">
          <el-input
            v-model="skillForm.triggersText"
            :disabled="!canManage"
            placeholder="逗号分隔，如：沟通技巧, 已读不回, 约会复盘"
          />
        </el-form-item>
        <el-form-item label="场景描述">
          <el-input v-model="skillForm.description" :disabled="!canManage" />
        </el-form-item>
        <el-form-item label="可见范围">
          <el-select v-model="skillForm.visibility" :disabled="!canManage" style="width: 224px">
            <el-option label="私有（仅自己可见调用）" value="private" />
            <el-option
              :label="canPublishPublic ? '公开（全平台与小程序可用）' : '公开（需平台知识库管理权限）'"
              value="public"
              :disabled="!canPublishPublic"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="SKILL.md">
          <el-input
            v-model="skillForm.skill_md"
            type="textarea"
            :rows="11"
            :disabled="!canManage"
            class="mono-editor"
            placeholder="留空点击下方「生成并发布」将自动按 LLM Wiki 标准生成带 YAML Frontmatter 的 SKILL.md"
          />
        </el-form-item>
      </el-form>
      <div v-if="canManage" class="skill-btn-row">
        <el-button
          type="primary"
          :loading="publishingSkill"
          :icon="MagicStick"
          @click="emit('publish', false)"
        >
          保存并激活 Skill
        </el-button>
        <el-button
          plain
          :loading="publishingSkill"
          @click="emit('publish', true)"
        >
          按最新索引重建 SKILL.md
        </el-button>
      </div>
    </div>

    <!-- 在线检索测试 -->
    <div class="skill-test-card">
      <div class="card-head">
        <strong class="card-head-title"><el-icon><Reading /></el-icon><span>在线测试 Skill 命中与引用效果</span></strong>
        <el-tag v-if="detail?.skill" size="small" type="success" effect="plain">
          已调用 {{ detail.skill.usage_count }} 次
        </el-tag>
      </div>
      <div class="test-input-row">
        <el-input
          v-model="testQueryText"
          placeholder="输入业务问题，验证能精准命中哪些 Wiki 词条..."
          @keyup.enter="emit('test-query')"
        />
        <el-button type="primary" :loading="testingQuery" @click="emit('test-query')">
          检索测试
        </el-button>
      </div>
      <el-empty v-if="testCitations.length === 0" description="输入问题测试 LLM Wiki 检索排序与 1 跳互链扩展" />
      <div v-else class="citation-list">
        <div v-for="c in testCitations" :key="`${c.page_path}-${c.title}`" class="citation-card">
          <div class="cite-top">
            <strong>{{ c.title }}</strong>
            <div>
              <el-tag size="small" effect="plain">{{ c.via }}</el-tag>
              <el-tag size="small" type="info" style="margin-left: 6px">相关性 {{ c.score }}</el-tag>
            </div>
          </div>
          <div class="cite-path">{{ c.page_path }}</div>
          <p class="cite-excerpt">{{ c.excerpt }}</p>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.card-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 8px 12px;
  margin-bottom: 14px;
  color: var(--ailove-ink-primary);
}

.card-head-title {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

.mono-editor :deep(textarea) {
  font-family: var(--ailove-font-mono);
  font-size: 12.5px;
}

.skill-layout {
  display: grid;
  grid-template-columns: minmax(0, 1.12fr) minmax(0, 0.88fr);
  gap: 16px;
  align-items: start;
}

.skill-form-card,
.skill-test-card {
  padding: 16px;
  border-radius: 12px;
  border: 1px solid rgba(225, 190, 192, 0.38);
  background: #fffdfb;
  min-width: 0;
}

.skill-btn-row {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  margin-top: 8px;
}

.test-input-row {
  display: flex;
  gap: 8px;
  margin-bottom: 12px;
}

.citation-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
  max-height: 440px;
  overflow-y: auto;
}

.citation-card {
  padding: 11px 13px;
  border-radius: 10px;
  background: #ffffff;
  border: 1px solid var(--ailove-border);
}

.cite-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 6px 8px;
  color: var(--ailove-ink-primary);
}

.cite-path {
  font-family: var(--ailove-font-mono);
  font-size: 11px;
  color: var(--ailove-ink-muted);
  margin-top: 3px;
  word-break: break-all;
}

.cite-excerpt {
  margin: 6px 0 0;
  font-size: 12.5px;
  color: var(--ailove-ink-secondary);
  line-height: 1.56;
}

@media (max-width: 1120px) {
  .skill-layout {
    grid-template-columns: 1fr;
  }
}
</style>
