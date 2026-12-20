<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from '@/plugins/element-plus'
import {
  ChatDotRound,
  Collection,
  Delete,
  Document,
  Download,
  Files,
  MagicStick,
  Plus,
  Reading,
  Refresh,
  Search,
  Upload,
} from '@/components/icons/nbIcons'
import KbCreateDialog from './components/KbCreateDialog.vue'
import KbImportBundleDialog from './components/KbImportBundleDialog.vue'
import KbSkillTab from './components/KbSkillTab.vue'
import {
  compileKbWiki,
  createKbBase,
  deleteKbBase,
  deleteKbPage,
  deleteKbSource,
  exportKbSkillZip,
  fetchKbBases,
  fetchKbDetail,
  fetchKbPage,
  importKbBundle,
  lintKbWiki,
  publishKbSkill,
  testKbSkillQuery,
  updateKbBase,
  updateKbPage,
  updateKbSkill,
  uploadKbSources,
  type KBDetailResult,
  type KBLintReport,
  type KBTestCitationItem,
  type KBVisibility,
  type KBWikiBaseItem,
  type KBWikiPageItem,
} from '@/api/kb'
import { decodeUtf8Base64, renderMarkdown } from '@/utils/markdown'

const router = useRouter()

const loadingList = ref(false)
const loadingDetail = ref(false)
const compiling = ref(false)
const linting = ref(false)
const publishingSkill = ref(false)
const testingQuery = ref(false)
const uploadingSources = ref(false)
const importingBundle = ref(false)

const kbList = ref<KBWikiBaseItem[]>([])
const searchKeyword = ref('')
const activeKbId = ref<number | null>(null)
const detail = ref<KBDetailResult | null>(null)
const activeTab = ref<'raw' | 'wiki' | 'skill' | 'lint' | 'cli'>('wiki')

// raw/ 上传控制
const rawFileInputRef = ref<HTMLInputElement | null>(null)
const autoCompileOnUpload = ref(true)
const compileUseLlm = ref(true)

// wiki/ 浏览与编辑
type WikiInspectorMode = 'page' | 'schema' | 'index' | 'log'
const wikiMode = ref<WikiInspectorMode>('index')
const activePage = ref<KBWikiPageItem | null>(null)
const wikiEditing = ref(false)
const schemaEditing = ref('')
const pageEditForm = reactive({
  title: '',
  summary: '',
  content_md: '',
})

// SKILL.md 表单与检索测试
const skillForm = reactive({
  name: '',
  slug: '',
  description: '',
  triggersText: '',
  version: '1.0.0',
  visibility: 'private' as KBVisibility,
  is_enabled: true,
  skill_md: '',
})
const testQueryText = ref('')
const testCitations = ref<KBTestCitationItem[]>([])

// Lint
const lintReport = ref<KBLintReport | null>(null)

// 新建知识库弹窗
const createVisible = ref(false)
const createForm = reactive({
  name: '',
  slug: '',
  description: '',
  category: 'love_method',
  visibility: 'private' as KBVisibility,
})

// 整包导入（文件 + SKILL.md）弹窗
const importVisible = ref(false)
const importMode = ref<'zip' | 'folder'>('zip')
const selectedZipFile = ref<File | null>(null)
const selectedFolderFiles = ref<File[]>([])
const importForm = reactive({
  name: '',
  visibility: 'private' as KBVisibility,
  autoCompile: true,
  useLlm: true,
})

const filteredKbList = computed(() => {
  const kw = searchKeyword.value.trim().toLowerCase()
  if (!kw) return kbList.value
  return kbList.value.filter(
    (item) =>
      item.name.toLowerCase().includes(kw) ||
      item.slug.toLowerCase().includes(kw) ||
      item.description.toLowerCase().includes(kw),
  )
})

const activeKb = computed(() => detail.value?.kb ?? null)
const canManage = computed(() => Boolean(detail.value?.can_manage))
const pendingCount = computed(
  () => (detail.value?.sources || []).filter((s) => s.ingest_status !== 'ingested').length,
)

const renderedWikiHtml = computed(() => {
  if (wikiMode.value === 'index') return renderMarkdown(activeKb.value?.index_md || '')
  if (wikiMode.value === 'log') return renderMarkdown(activeKb.value?.log_md || '')
  if (wikiMode.value === 'schema') return renderMarkdown(activeKb.value?.schema_md || '')
  return renderMarkdown(activePage.value?.content_md || '')
})

async function loadKbList(selectId?: number) {
  loadingList.value = true
  try {
    const res = await fetchKbBases()
    kbList.value = res.items
    const targetId = selectId || activeKbId.value || res.items[0]?.id || null
    if (targetId && res.items.some((item) => item.id === targetId)) {
      await selectKb(targetId)
    } else if (res.items.length > 0) {
      await selectKb(res.items[0].id)
    } else {
      activeKbId.value = null
      detail.value = null
    }
  } finally {
    loadingList.value = false
  }
}

async function selectKb(kbId: number) {
  activeKbId.value = kbId
  loadingDetail.value = true
  try {
    const res = await fetchKbDetail(kbId)
    detail.value = res
    schemaEditing.value = res.kb.schema_md || ''
    lintReport.value = res.kb.last_lint_report || null
    syncSkillForm(res)
    testCitations.value = []
    wikiEditing.value = false
    if (res.pages.length > 0) {
      const firstNonOverview = res.pages.find((p) => p.page_type !== 'overview') || res.pages[0]
      await openWikiPage(firstNonOverview.id)
    } else {
      wikiMode.value = 'index'
      activePage.value = null
      if (activeTab.value === 'wiki' && res.sources.length > 0) {
        activeTab.value = 'raw'
      }
    }
  } finally {
    loadingDetail.value = false
  }
}

function syncSkillForm(res: KBDetailResult) {
  const sk = res.skill
  if (sk) {
    skillForm.name = sk.name
    skillForm.slug = sk.slug
    skillForm.description = sk.description
    skillForm.triggersText = (sk.triggers || []).join(', ')
    skillForm.version = sk.version || '1.0.0'
    skillForm.visibility = sk.visibility
    skillForm.is_enabled = sk.is_enabled
    skillForm.skill_md = sk.skill_md || ''
  } else {
    skillForm.name = res.kb.name
    skillForm.slug = res.kb.slug
    skillForm.description = res.kb.description || `调用「${res.kb.name}」知识库回答相关问题`
    skillForm.triggersText = res.kb.name
    skillForm.version = '1.0.0'
    skillForm.visibility = res.kb.visibility
    skillForm.is_enabled = true
    skillForm.skill_md = ''
  }
}

async function openWikiPage(pageId: number) {
  if (!activeKbId.value) return
  wikiMode.value = 'page'
  wikiEditing.value = false
  const page = await fetchKbPage(activeKbId.value, pageId)
  activePage.value = page
  pageEditForm.title = page.title
  pageEditForm.summary = page.summary
  pageEditForm.content_md = page.content_md || ''
}

function extractFileStem(pathStr: string): string {
  const base = (pathStr || '').split('/').pop() || ''
  return base.replace(/\.(md|markdown)$/i, '').trim().toLowerCase()
}

function jumpByWikilink(target: string) {
  const pages = detail.value?.pages || []
  const key = target.trim().toLowerCase()
  if (!key) return
  const matched = pages.find(
    (p) =>
      p.title.trim().toLowerCase() === key ||
      p.slug.trim().toLowerCase() === key ||
      extractFileStem(p.page_path) === key,
  )
  if (matched) {
    activeTab.value = 'wiki'
    void openWikiPage(matched.id)
    return
  }
  const matchedRaw = (detail.value?.sources || []).find(
    (s) => extractFileStem(s.filename) === key || extractFileStem(s.rel_path) === key,
  )
  if (matchedRaw) {
    activeTab.value = 'raw'
    ElMessage.success(`已定位至原始资料「${matchedRaw.rel_path || matchedRaw.filename}」`)
    return
  }
  ElMessage.info(`暂未找到词条「${target}」，可在编译或编辑后补充`)
}

function handlePreviewClick(e: MouseEvent) {
  const el = e.target as HTMLElement | null
  if (!el) return
  const wlBtn = el.closest<HTMLElement>('[data-wikilink]')
  if (wlBtn?.dataset.wikilink) {
    e.preventDefault()
    jumpByWikilink(wlBtn.dataset.wikilink)
    return
  }
  const copyBtn = el.closest<HTMLElement>('[data-copy-b64]')
  if (copyBtn?.dataset.copyB64) {
    e.preventDefault()
    const code = decodeUtf8Base64(copyBtn.dataset.copyB64)
    if (code && navigator.clipboard) {
      void navigator.clipboard.writeText(code).then(() => ElMessage.success('代码已复制'))
    }
  }
}

const PAGE_TYPE_LABELS: Record<string, string> = {
  overview: '总览',
  concept: '词条',
  summary: '摘要',
  entity: '实体',
  insight: '洞察',
}

function formatPageType(pageType: string): string {
  return PAGE_TYPE_LABELS[pageType] || pageType
}

async function handleCreateKb() {
  if (!createForm.name.trim()) {
    ElMessage.warning('请填写知识库名称')
    return
  }
  const kb = await createKbBase({
    name: createForm.name.trim(),
    slug: createForm.slug.trim() || undefined,
    description: createForm.description.trim(),
    category: createForm.category,
    visibility: createForm.visibility,
  })
  createVisible.value = false
  createForm.name = ''
  createForm.slug = ''
  createForm.description = ''
  ElMessage.success('知识库创建成功，可上传本地文件编译')
  await loadKbList(kb.id)
}

async function handleDeleteKb() {
  if (!activeKb.value) return
  try {
    await ElMessageBox.confirm(
      `确认删除知识库「${activeKb.value.name}」及其所有 raw/ 资料、Wiki 词条和 Skill？`,
      '删除确认',
      { type: 'warning', confirmButtonText: '确认删除', cancelButtonText: '取消' },
    )
    const deletedId = activeKb.value.id
    await deleteKbBase(deletedId)
    ElMessage.success('知识库已删除')
    activeKbId.value = null
    await loadKbList()
  } catch {
    // 取消
  }
}

function triggerRawFilePicker() {
  rawFileInputRef.value?.click()
}

async function onRawFilesSelected(e: Event) {
  const input = e.target as HTMLInputElement
  const files = Array.from(input.files || [])
  input.value = ''
  if (!files.length || !activeKbId.value) return

  uploadingSources.value = true
  try {
    const res = await uploadKbSources(activeKbId.value, files, {
      relPaths: files.map((f) => f.webkitRelativePath || f.name),
      autoCompile: autoCompileOnUpload.value,
      useLlm: compileUseLlm.value,
    })
    ElMessage.success(
      `上传 ${res.uploaded} 份文件` +
        (res.deduplicated ? `（跳过重复 ${res.deduplicated} 份）` : '') +
        (autoCompileOnUpload.value ? '并已编译为 Wiki' : ''),
    )
    await loadKbList(activeKbId.value)
    if (autoCompileOnUpload.value) {
      activeTab.value = 'wiki'
    }
  } finally {
    uploadingSources.value = false
  }
}

async function handleDeleteSource(sourceId: number) {
  if (!activeKbId.value) return
  await deleteKbSource(activeKbId.value, sourceId)
  ElMessage.success('已移除源文件')
  await selectKb(activeKbId.value)
}

async function handleCompile(recompileAll = false) {
  if (!activeKbId.value) return
  compiling.value = true
  try {
    const res = await compileKbWiki(activeKbId.value, {
      use_llm: compileUseLlm.value,
      recompile_all: recompileAll,
    })
    ElMessage.success(
      `编译完成（${res.compile_mode === 'llm' ? 'LLM 深度编排' : '结构化入库'}）：${res.compiled_sources} 份文件 -> ${res.generated_pages} 篇词条`,
    )
    await loadKbList(activeKbId.value)
    activeTab.value = 'wiki'
  } finally {
    compiling.value = false
  }
}

async function handleSaveSchema() {
  if (!activeKbId.value) return
  await updateKbBase(activeKbId.value, { schema_md: schemaEditing.value })
  ElMessage.success('SCHEMA.md 已保存')
  await selectKb(activeKbId.value)
}

async function handleSavePage() {
  if (!activeKbId.value || !activePage.value) return
  const updated = await updateKbPage(activeKbId.value, activePage.value.id, {
    title: pageEditForm.title.trim(),
    summary: pageEditForm.summary.trim(),
    content_md: pageEditForm.content_md,
  })
  activePage.value = updated
  wikiEditing.value = false
  ElMessage.success('词条已保存并更新 index.md')
  await selectKb(activeKbId.value)
  await openWikiPage(updated.id)
}

async function handleDeletePage() {
  if (!activeKbId.value || !activePage.value) return
  await deleteKbPage(activeKbId.value, activePage.value.id)
  ElMessage.success('已删除词条')
  await selectKb(activeKbId.value)
}

async function handleRunLint() {
  if (!activeKbId.value) return
  linting.value = true
  try {
    const report = await lintKbWiki(activeKbId.value)
    lintReport.value = report
    ElMessage.success(`Wiki 健康体检完成：${report.score} / 100 分`)
    await loadKbList(activeKbId.value)
  } finally {
    linting.value = false
  }
}

async function handlePublishSkill(useAutoTemplate = false) {
  if (!activeKbId.value) return
  publishingSkill.value = true
  try {
    const triggers = skillForm.triggersText
      .split(/[,，\n]+/)
      .map((s) => s.trim())
      .filter(Boolean)
    const saved = await publishKbSkill(activeKbId.value, {
      name: skillForm.name.trim() || activeKb.value?.name,
      slug: skillForm.slug.trim() || undefined,
      description: skillForm.description.trim(),
      triggers,
      skill_md: useAutoTemplate ? '' : skillForm.skill_md.trim(),
      version: skillForm.version.trim() || '1.0.0',
      visibility: skillForm.visibility,
      is_enabled: skillForm.is_enabled,
    })
    ElMessage.success(`Skill「${saved.name}」(/skill:${saved.slug}) 已发布并激活`)
    await loadKbList(activeKbId.value)
    activeTab.value = 'skill'
  } finally {
    publishingSkill.value = false
  }
}

async function handleToggleSkillEnabled(val: boolean) {
  if (!detail.value?.skill) return
  await updateKbSkill(detail.value.skill.id, { is_enabled: val })
  ElMessage.success(val ? '已开启该 Skill 调用' : '已暂停该 Skill 调用')
  await loadKbList(activeKbId.value || undefined)
}

async function handleTestSkillQuery() {
  if (!detail.value?.skill) {
    ElMessage.warning('请先点击「发布/激活 Skill」再测试检索')
    return
  }
  const q = testQueryText.value.trim()
  if (!q) {
    ElMessage.warning('请输入要测试检索的问题')
    return
  }
  testingQuery.value = true
  try {
    const res = await testKbSkillQuery(detail.value.skill.id, q, 4)
    testCitations.value = res.citations
    if (res.citations.length === 0) {
      ElMessage.info('暂未命中相关词条，建议先编译更多 raw/ 资料')
    }
  } finally {
    testingQuery.value = false
  }
}

async function handleExportZip() {
  if (!activeKb.value) return
  const slug = detail.value?.skill?.slug || activeKb.value.slug
  const fname = await exportKbSkillZip(activeKb.value.id, slug)
  ElMessage.success(`已导出完整 Skill 包：${fname}`)
}

function goPlaygroundWithSkill() {
  if (!detail.value?.skill) return
  void router.push({ path: '/ai-playground', query: { skill_id: String(detail.value.skill.id) } })
}

async function handleImportBundle() {
  if (importMode.value === 'zip' && !selectedZipFile.value) {
    ElMessage.warning('请先选择要上传的 .zip 整包压缩文件')
    return
  }
  if (importMode.value === 'folder' && selectedFolderFiles.value.length === 0) {
    ElMessage.warning('请先选择包含文档与 SKILL.md 的本地目录')
    return
  }
  importingBundle.value = true
  try {
    const res = await importKbBundle({
      bundleZip: importMode.value === 'zip' ? selectedZipFile.value : null,
      files: importMode.value === 'folder' ? selectedFolderFiles.value : undefined,
      relPaths:
        importMode.value === 'folder'
          ? selectedFolderFiles.value.map((f) => f.webkitRelativePath || f.name)
          : undefined,
      name: importForm.name.trim(),
      visibility: importForm.visibility,
      autoCompile: importForm.autoCompile,
      useLlm: importForm.useLlm,
    })
    ElMessage.success(
      `整包导入成功！Skill「${res.skill.name}」(${res.imported_raw} 份资料 / ${res.imported_wiki} 篇词条) 已可调用`,
    )
    importVisible.value = false
    selectedZipFile.value = null
    selectedFolderFiles.value = []
    importForm.name = ''
    await loadKbList(res.kb.id)
    activeTab.value = 'skill'
  } finally {
    importingBundle.value = false
  }
}

function formatSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`
}

onMounted(() => {
  void loadKbList()
})
</script>

<template>
  <div class="kb-studio-page">
    <div class="page-header">
      <div>
        <h2 class="page-title">LLM Wiki 知识库 &amp; Skill 工坊</h2>
        <p class="page-subtitle">
          遵循 raw/ → wiki/ → index.md 三层互链架构：上传本地文件编译为知识库、封装为 SKILL.md 整包上传并在对话中实时调用
        </p>
      </div>
      <div class="header-actions">
        <el-button type="primary" plain :icon="Upload" @click="importVisible = true">
          整包上传 (文件 + SKILL.md)
        </el-button>
        <el-button type="primary" :icon="Plus" @click="createVisible = true">
          新建知识库
        </el-button>
      </div>
    </div>

    <div class="studio-grid">
      <!-- 左侧知识库列表 -->
      <aside class="kb-rail">
        <div class="rail-search">
          <el-input
            v-model="searchKeyword"
            placeholder="筛选知识库 / Skill..."
            clearable
            size="small"
            :prefix-icon="Search"
          />
        </div>

        <div v-loading="loadingList" class="rail-list">
          <el-empty v-if="filteredKbList.length === 0" description="暂无知识库，点击右上角新建或整包导入" />
          <div
            v-for="item in filteredKbList"
            :key="item.id"
            class="kb-card"
            :class="{ 'is-active': item.id === activeKbId }"
            @click="selectKb(item.id)"
          >
            <div class="kb-card-top">
              <span class="kb-card-name">{{ item.name }}</span>
              <el-tag
                size="small"
                :type="item.visibility === 'public' ? 'success' : 'info'"
                effect="plain"
              >
                {{ item.visibility === 'public' ? '公开' : '私有' }}
              </el-tag>
            </div>
            <div class="kb-card-slug">/skill:{{ item.skill?.slug || item.slug }}</div>
            <div class="kb-card-meta">
              <span>{{ item.source_count }} 源文件</span>
              <span>{{ item.page_count }} Wiki</span>
              <span v-if="item.skill?.is_enabled" class="skill-on">Skill 已激活</span>
            </div>
          </div>
        </div>
      </aside>

      <!-- 右侧知识库详情工作区 -->
      <main v-loading="loadingDetail" class="kb-workspace">
        <el-empty
          v-if="!activeKb"
          description="选择左侧知识库，或点击右上角「整包上传 (文件 + SKILL.md)」快速开启"
        />

        <template v-else>
          <div class="ws-banner">
            <div class="ws-banner-info">
              <div class="ws-title-row">
                <span class="ws-title-icon">
                  <el-icon><Collection /></el-icon>
                </span>
                <h3 class="ws-name">{{ activeKb.name }}</h3>
                <div class="ws-badges">
                  <el-tag size="small" effect="plain" class="ws-slug-tag">{{ activeKb.slug }}</el-tag>
                  <el-tag
                    size="small"
                    :type="activeKb.visibility === 'public' ? 'success' : 'info'"
                    effect="plain"
                  >
                    {{ activeKb.visibility === 'public' ? '公开共享' : '私有空间' }}
                  </el-tag>
                  <el-tag
                    v-if="activeKb.last_lint_score !== null"
                    size="small"
                    :type="activeKb.last_lint_score >= 80 ? 'success' : 'warning'"
                  >
                    健康度 {{ activeKb.last_lint_score }}分
                  </el-tag>
                </div>
              </div>
              <p class="ws-desc">{{ activeKb.description || '基于 LLM Wiki 架构增量编排的互链知识库' }}</p>
            </div>

            <div class="ws-banner-ops">
              <el-button size="small" :icon="Download" @click="handleExportZip">
                导出 Skill.zip
              </el-button>
              <el-button
                v-if="detail?.skill"
                size="small"
                type="primary"
                :icon="ChatDotRound"
                @click="goPlaygroundWithSkill"
              >
                去工作台调用
              </el-button>
              <el-button
                v-if="canManage"
                size="small"
                type="danger"
                plain
                :icon="Delete"
                title="删除知识库"
                @click="handleDeleteKb"
              />
            </div>
          </div>

          <el-tabs v-model="activeTab" class="ws-tabs">
            <!-- Tab 1: raw/ 原始资料 -->
            <el-tab-pane :label="`原始资料 (${detail?.sources.length || 0})`" name="raw">
              <div class="tab-toolbar">
                <div class="toolbar-left">
                  <input
                    ref="rawFileInputRef"
                    type="file"
                    multiple
                    accept=".md,.markdown,.txt,.csv,.json,.html,.htm,.docx,.pdf"
                    class="hidden-file-input"
                    @change="onRawFilesSelected"
                  />
                  <el-button
                    v-if="canManage"
                    type="primary"
                    :loading="uploadingSources"
                    :icon="Upload"
                    @click="triggerRawFilePicker"
                  >
                    上传本地文件 (MD/TXT/PDF/DOCX/CSV)
                  </el-button>
                  <el-checkbox v-model="autoCompileOnUpload">上传后自动编译入库</el-checkbox>
                  <el-checkbox v-model="compileUseLlm">优先用 LLM 深度编排</el-checkbox>
                </div>
                <div class="toolbar-right">
                  <el-button
                    v-if="canManage"
                    type="success"
                    plain
                    :loading="compiling"
                    :disabled="pendingCount === 0"
                    :icon="MagicStick"
                    @click="handleCompile(false)"
                  >
                    编译待入库 ({{ pendingCount }})
                  </el-button>
                  <el-button
                    v-if="canManage"
                    plain
                    :loading="compiling"
                    :disabled="(detail?.sources.length || 0) === 0"
                    :icon="Refresh"
                    @click="handleCompile(true)"
                  >
                    全量重编
                  </el-button>
                </div>
              </div>

              <el-table :data="detail?.sources || []" stripe size="small" style="width: 100%">
                <el-table-column prop="rel_path" label="raw/ 相对路径" min-width="200" />
                <el-table-column prop="mime_type" label="格式" width="150" show-overflow-tooltip />
                <el-table-column label="大小 / 字符" width="140">
                  <template #default="{ row }">
                    {{ formatSize(row.file_size) }} · {{ row.char_count }} 字
                  </template>
                </el-table-column>
                <el-table-column label="LLM Wiki 状态" width="120">
                  <template #default="{ row }">
                    <el-tag
                      size="small"
                      :type="row.ingest_status === 'ingested' ? 'success' : row.ingest_status === 'failed' ? 'danger' : 'warning'"
                    >
                      {{ row.ingest_status === 'ingested' ? '已编译' : row.ingest_status === 'failed' ? '失败' : '待编译' }}
                    </el-tag>
                  </template>
                </el-table-column>
                <el-table-column v-if="canManage" label="操作" width="80" align="right">
                  <template #default="{ row }">
                    <el-button link type="danger" @click="handleDeleteSource(row.id)">移除</el-button>
                  </template>
                </el-table-column>
              </el-table>
            </el-tab-pane>

            <!-- Tab 2: wiki/ 互链浏览器 -->
            <el-tab-pane :label="`知识图谱 (${detail?.pages.length || 0})`" name="wiki">
              <div class="wiki-split">
                <div class="wiki-tree">
                  <div class="tree-group-label">系统索引层</div>
                  <button
                    type="button"
                    class="tree-node"
                    :class="{ 'is-active': wikiMode === 'index' }"
                    @click="wikiMode = 'index'"
                  >
                    <el-icon class="tree-icon"><Reading /></el-icon>
                    <span class="node-title">index.md · 全库地图</span>
                  </button>
                  <button
                    type="button"
                    class="tree-node"
                    :class="{ 'is-active': wikiMode === 'schema' }"
                    @click="wikiMode = 'schema'"
                  >
                    <el-icon class="tree-icon"><Files /></el-icon>
                    <span class="node-title">SCHEMA.md · 编译规范</span>
                  </button>
                  <button
                    type="button"
                    class="tree-node"
                    :class="{ 'is-active': wikiMode === 'log' }"
                    @click="wikiMode = 'log'"
                  >
                    <el-icon class="tree-icon"><Document /></el-icon>
                    <span class="node-title">log.md · 操作流水</span>
                  </button>

                  <div class="tree-group-label tree-group-gap">
                    <span>Wiki 词条页</span>
                    <span class="tree-count">{{ detail?.pages.length || 0 }}</span>
                  </div>
                  <button
                    v-for="p in detail?.pages || []"
                    :key="p.id"
                    type="button"
                    class="tree-node"
                    :class="{ 'is-active': wikiMode === 'page' && activePage?.id === p.id }"
                    :title="p.title"
                    @click="openWikiPage(p.id)"
                  >
                    <span class="node-type" :class="`is-${p.page_type}`">{{ formatPageType(p.page_type) }}</span>
                    <span class="node-title">{{ p.title }}</span>
                  </button>
                </div>

                <div class="wiki-reader">
                  <template v-if="wikiMode === 'schema'">
                    <div class="reader-head">
                      <div class="reader-title-group">
                        <strong class="reader-title">SCHEMA.md · LLM Wiki 编排与引用规范</strong>
                      </div>
                      <el-button v-if="canManage" type="primary" size="small" @click="handleSaveSchema">
                        保存 SCHEMA.md
                      </el-button>
                    </div>
                    <el-input
                      v-model="schemaEditing"
                      type="textarea"
                      :rows="16"
                      :readonly="!canManage"
                      class="mono-editor"
                    />
                  </template>

                  <template v-else-if="wikiMode === 'index' || wikiMode === 'log'">
                    <div class="reader-head">
                      <div class="reader-title-group">
                        <strong class="reader-title">
                          {{ wikiMode === 'index' ? 'index.md · 知识全览地图' : 'log.md · 追加式时间线日志' }}
                        </strong>
                      </div>
                    </div>
                    <div class="md-preview" @click="handlePreviewClick" v-html="renderedWikiHtml" />
                  </template>

                  <template v-else-if="activePage">
                    <div class="reader-head">
                      <div class="reader-title-group">
                        <strong class="reader-title">{{ activePage.title }}</strong>
                        <span class="reader-path-pill">
                          {{ activePage.page_path }} · v{{ activePage.version }}
                        </span>
                      </div>
                      <div v-if="canManage" class="reader-ops">
                        <el-button size="small" @click="wikiEditing = !wikiEditing">
                          {{ wikiEditing ? '取消编辑' : '编辑词条' }}
                        </el-button>
                        <el-button v-if="wikiEditing" size="small" type="primary" @click="handleSavePage">
                          保存
                        </el-button>
                        <el-button size="small" type="danger" plain @click="handleDeletePage">
                          删除
                        </el-button>
                      </div>
                    </div>

                    <div v-if="activePage.links.length > 0" class="wikilink-bar">
                      <span class="wl-label">关联图谱</span>
                      <button
                        v-for="lnk in activePage.links"
                        :key="lnk"
                        type="button"
                        class="wl-chip"
                        @click="jumpByWikilink(lnk)"
                      >
                        <span>{{ lnk }}</span>
                        <span class="wl-arrow">↗</span>
                      </button>
                    </div>

                    <template v-if="wikiEditing">
                      <el-input v-model="pageEditForm.title" placeholder="标题" style="margin-bottom: 8px" />
                      <el-input v-model="pageEditForm.summary" placeholder="一句话摘要" style="margin-bottom: 8px" />
                      <el-input
                        v-model="pageEditForm.content_md"
                        type="textarea"
                        :rows="14"
                        class="mono-editor"
                      />
                    </template>
                    <div v-else class="md-preview" @click="handlePreviewClick" v-html="renderedWikiHtml" />
                  </template>
                </div>
              </div>
            </el-tab-pane>

            <!-- Tab 3: SKILL.md 技能封装与测试 -->
            <el-tab-pane label="Skill 工坊" name="skill">
              <KbSkillTab
                v-model:test-query-text="testQueryText"
                :detail="detail"
                :can-manage="canManage"
                :skill-form="skillForm"
                :publishing-skill="publishingSkill"
                :testing-query="testingQuery"
                :test-citations="testCitations"
                @toggle-enabled="handleToggleSkillEnabled"
                @publish="handlePublishSkill"
                @test-query="handleTestSkillQuery"
              />
            </el-tab-pane>

            <!-- Tab 4: Lint 健康体检 -->
            <el-tab-pane label="健康体检" name="lint">
              <div class="tab-toolbar">
                <span>定期巡检死链、孤立词条与未编译源文件，保持知识图谱长期高质量。</span>
                <el-button v-if="canManage" type="primary" :loading="linting" @click="handleRunLint">
                  立即运行 Wiki Lint
                </el-button>
              </div>
              <el-empty v-if="!lintReport" description="尚未执行过体检，点击右上角立即巡检" />
              <div v-else class="lint-grid">
                <div class="lint-score-box">
                  <div class="score-val">{{ lintReport.score }}</div>
                  <div class="score-label">健康度 / 100</div>
                  <div class="score-time">最近检查：{{ lintReport.checked_at }}</div>
                </div>
                <el-descriptions :column="2" border class="lint-desc">
                  <el-descriptions-item label="Wiki 词条总数">{{ lintReport.total_pages }}</el-descriptions-item>
                  <el-descriptions-item label="raw/ 资料总数">{{ lintReport.total_sources }}</el-descriptions-item>
                  <el-descriptions-item label="孤立词条（0入链）">
                    {{ lintReport.orphan_pages.length ? lintReport.orphan_pages.join('、') : '无 ✅' }}
                  </el-descriptions-item>
                  <el-descriptions-item label="断链 [[wikilinks]]">
                    {{ lintReport.dangling_links.length ? lintReport.dangling_links.map(d => `${d.from}→[[${d.missing_target}]]`).join('；') : '无 ✅' }}
                  </el-descriptions-item>
                  <el-descriptions-item label="待编译源文件">
                    {{ lintReport.pending_sources.length ? lintReport.pending_sources.join('、') : '已全部入库 ✅' }}
                  </el-descriptions-item>
                  <el-descriptions-item label="过短/缺摘要页">
                    {{ [...lintReport.short_pages, ...lintReport.no_summary_pages].length || '无 ✅' }}
                  </el-descriptions-item>
                </el-descriptions>
              </div>
            </el-tab-pane>

            <!-- Tab 5: 本地整包 CLI 指南 -->
            <el-tab-pane label="CLI 指南" name="cli">
              <el-alert
                type="info"
                show-icon
                :closable="false"
                title="如何用本地文件 + SKILL.md 整包上传到云平台？"
                description="方式 A：直接点击本页右上角「整包上传 (文件 + SKILL.md)」，选中本地目录或 .zip 即可自动建库并激活。方式 B：使用仓库自带 scripts/llm_wiki_skill_cli.py 脚本在终端一键打包并推送到云端。"
                style="margin-bottom: 14px"
              />
              <pre class="cli-code"># 1. 将本地文档目录打包为标准 LLM Wiki + SKILL.md 压缩包
python3 scripts/llm_wiki_skill_cli.py build ./my_docs \
  --name "专属知识库" \
  --triggers "关键词1,关键词2" \
  --out ./my-skill.zip

# 2. 将整包直接上传到云平台并自动激活可调用 Skill
python3 scripts/llm_wiki_skill_cli.py upload ./my-skill.zip \
  --server https://你的域名或服务地址 \
  --token "你的JWT_Token"</pre>
            </el-tab-pane>
          </el-tabs>
        </template>
      </main>
    </div>

    <KbCreateDialog
      v-model:visible="createVisible"
      :form="createForm"
      @submit="handleCreateKb"
    />

    <KbImportBundleDialog
      v-model:visible="importVisible"
      v-model:mode="importMode"
      v-model:zip-file="selectedZipFile"
      v-model:folder-files="selectedFolderFiles"
      :form="importForm"
      :importing="importingBundle"
      :format-size="formatSize"
      @submit="handleImportBundle"
    />
  </div>
</template>

<style scoped>
.kb-studio-page {
  display: flex;
  flex-direction: column;
  gap: 18px;
}

.page-header {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: 14px 20px;
  flex-wrap: wrap;
  margin-bottom: 0;
}

.page-title {
  margin: 0;
  font-family: var(--ailove-font-editorial);
  font-size: 24px;
  font-weight: 700;
  letter-spacing: -0.02em;
  color: var(--ailove-ink-primary);
}

.page-subtitle {
  margin: 5px 0 0;
  font-size: 13px;
  color: var(--ailove-ink-muted);
  max-width: 720px;
}

.header-actions {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
}

.studio-grid {
  display: grid;
  grid-template-columns: 244px minmax(0, 1fr);
  gap: 16px;
  align-items: start;
}

.kb-rail {
  background: var(--ailove-surface);
  border: 1px solid var(--ailove-border);
  border-radius: var(--ailove-radius-lg);
  box-shadow: var(--ailove-shadow-card);
  padding: 14px 12px;
  display: flex;
  flex-direction: column;
  gap: 12px;
  min-width: 0;
}

.rail-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
  overflow-y: auto;
  max-height: calc(100vh - 220px);
}

.kb-card {
  padding: 11px 12px;
  border-radius: 12px;
  border: 1px solid rgba(225, 190, 192, 0.36);
  background: #ffffff;
  cursor: pointer;
  transition: all 0.18s var(--ailove-ease);
}

.kb-card:hover {
  border-color: var(--ailove-brand-200);
  background: #fffafb;
}

.kb-card.is-active {
  border-color: var(--ailove-brand-400);
  background: var(--ailove-brand-50);
  box-shadow: 0 4px 14px -6px rgba(162, 15, 57, 0.18);
}

.kb-card-top {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 8px;
}

.kb-card-name {
  font-weight: 600;
  font-size: 13.5px;
  line-height: 1.38;
  color: var(--ailove-ink-primary);
  word-break: break-word;
}

.kb-card-slug {
  font-family: var(--ailove-font-mono);
  font-size: 11px;
  color: var(--ailove-ink-muted);
  margin-top: 4px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.kb-card-meta {
  margin-top: 7px;
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 4px 10px;
  font-size: 11.5px;
  color: var(--ailove-ink-secondary);
}

.skill-on {
  color: var(--ailove-success);
  font-weight: 600;
}

.kb-workspace {
  background: var(--ailove-surface);
  border: 1px solid var(--ailove-border);
  border-radius: var(--ailove-radius-lg);
  box-shadow: var(--ailove-shadow-card);
  padding: 20px 22px;
  min-width: 0;
}

.ws-banner {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 12px 16px;
  padding-bottom: 14px;
  border-bottom: 1px solid var(--ailove-border);
  margin-bottom: 10px;
}

.ws-banner-info {
  flex: 1 1 360px;
  min-width: 0;
}

.ws-title-row {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px 10px;
}

.ws-title-icon {
  width: 30px;
  height: 30px;
  border-radius: 9px;
  background: var(--ailove-brand-50);
  border: 1px solid var(--ailove-brand-200);
  color: var(--ailove-brand-600);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  font-size: 15px;
  flex-shrink: 0;
}

.ws-name {
  margin: 0;
  font-family: var(--ailove-font-editorial);
  font-size: 19px;
  font-weight: 700;
  line-height: 1.32;
  letter-spacing: -0.015em;
  color: var(--ailove-ink-primary);
  word-break: break-word;
}

.ws-badges {
  display: inline-flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
}

.ws-slug-tag {
  font-family: var(--ailove-font-mono);
}

.ws-desc {
  margin: 7px 0 0;
  font-size: 13px;
  line-height: 1.56;
  color: var(--ailove-ink-secondary);
  max-width: 820px;
}

.ws-banner-ops {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  flex-shrink: 0;
}

.ws-tabs :deep(.el-tabs__item) {
  font-size: 13.5px;
  font-weight: 500;
  padding: 0 14px;
}

.ws-tabs :deep(.el-tabs__item.is-active) {
  font-weight: 600;
  color: var(--ailove-brand-600);
}

.ws-tabs :deep(.el-tabs__active-bar) {
  background-color: var(--ailove-brand-600);
}

.tab-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px 14px;
  flex-wrap: wrap;
  margin-bottom: 14px;
}

.toolbar-left,
.toolbar-right {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}

.hidden-file-input {
  display: none;
}

.wiki-split {
  display: grid;
  grid-template-columns: 224px minmax(0, 1fr);
  gap: 18px;
  min-height: 480px;
  align-items: start;
}

.wiki-tree {
  border: 1px solid rgba(225, 190, 192, 0.34);
  border-radius: 12px;
  background: #fcfaf8;
  padding: 10px 8px;
  max-height: 580px;
  overflow-y: auto;
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.tree-group-label {
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-size: 11px;
  font-weight: 700;
  color: var(--ailove-ink-muted);
  padding: 2px 8px 6px;
  letter-spacing: 0.04em;
}

.tree-group-gap {
  margin-top: 10px;
  padding-top: 10px;
  border-top: 1px solid rgba(225, 190, 192, 0.28);
}

.tree-count {
  font-family: var(--ailove-font-mono);
  font-size: 10.5px;
  padding: 0 6px;
  border-radius: 999px;
  background: var(--ailove-well);
  color: var(--ailove-ink-secondary);
}

.tree-node {
  width: 100%;
  border: none;
  background: transparent;
  text-align: left;
  display: flex;
  align-items: center;
  gap: 7px;
  padding: 7px 9px;
  border-radius: 8px;
  font-size: 12.5px;
  font-family: inherit;
  color: var(--ailove-ink-secondary);
  cursor: pointer;
  transition: background 0.15s, color 0.15s;
}

.tree-node:hover {
  background: rgba(162, 15, 57, 0.05);
  color: var(--ailove-ink-primary);
}

.tree-node.is-active {
  background: var(--ailove-brand-50);
  color: var(--ailove-brand-600);
  font-weight: 600;
}

.tree-icon {
  font-size: 14px;
  flex-shrink: 0;
}

.node-type {
  font-size: 10.5px;
  font-weight: 600;
  padding: 1px 6px;
  border-radius: 999px;
  background: var(--ailove-well);
  color: var(--ailove-ink-secondary);
  flex-shrink: 0;
}

.node-type.is-overview {
  background: #fff3e4;
  color: #8b5000;
}

.node-type.is-insight {
  background: #e8fbf3;
  color: #005d43;
}

.tree-node.is-active .node-type {
  background: #ffdadc;
  color: var(--ailove-brand-600);
}

.node-title {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  min-width: 0;
}

.wiki-reader {
  min-width: 0;
  display: flex;
  flex-direction: column;
}

.reader-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 8px 12px;
  padding-bottom: 10px;
  border-bottom: 1px solid rgba(225, 190, 192, 0.3);
  margin-bottom: 12px;
}

.reader-title-group {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px 10px;
  min-width: 0;
}

.reader-title {
  font-family: var(--ailove-font-editorial);
  font-size: 17px;
  font-weight: 700;
  color: var(--ailove-ink-primary);
  line-height: 1.35;
}

.reader-path-pill {
  font-family: var(--ailove-font-mono);
  font-size: 11.5px;
  color: var(--ailove-ink-muted);
  background: var(--ailove-subtle);
  border: 1px solid rgba(225, 190, 192, 0.36);
  padding: 2px 9px;
  border-radius: 999px;
  word-break: break-all;
}

.reader-ops {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  flex-shrink: 0;
}

.wikilink-bar {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px 8px;
  margin-bottom: 12px;
  padding: 9px 12px;
  border-radius: 10px;
  background: #fff7f9;
  border: 1px solid rgba(196, 46, 79, 0.18);
}

.wl-label {
  font-size: 11.5px;
  color: var(--ailove-brand-600);
  font-weight: 700;
  letter-spacing: 0.02em;
  margin-right: 2px;
}

.wl-chip {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 3px 10px;
  border-radius: 999px;
  border: 1px solid var(--ailove-brand-200);
  background: #ffffff;
  color: var(--ailove-brand-600);
  font-size: 12px;
  font-weight: 500;
  font-family: inherit;
  cursor: pointer;
  transition: all 0.15s var(--ailove-ease);
}

.wl-chip:hover {
  background: var(--ailove-brand-600);
  border-color: var(--ailove-brand-600);
  color: #ffffff;
}

.wl-arrow {
  font-size: 10.5px;
  opacity: 0.7;
}

.md-preview {
  padding: 18px 22px;
  border-radius: 14px;
  background: #fffdfb;
  border: 1px solid var(--ailove-border);
  max-height: 540px;
  overflow-y: auto;
  font-size: 14px;
  line-height: 1.72;
  color: var(--ailove-ink-primary);
}

.md-preview :deep(.md-frontmatter) {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
  margin-bottom: 14px;
  padding-bottom: 10px;
  border-bottom: 1px dashed rgba(225, 190, 192, 0.5);
}

.md-preview :deep(.md-fm-chip) {
  display: inline-flex;
  align-items: center;
  font-size: 11px;
  font-weight: 600;
  padding: 2px 9px;
  border-radius: 999px;
}

.md-preview :deep(.md-fm-chip.is-type) {
  background: var(--ailove-brand-50);
  color: var(--ailove-brand-600);
  border: 1px solid var(--ailove-brand-200);
  text-transform: uppercase;
  letter-spacing: 0.04em;
}

.md-preview :deep(.md-fm-chip.is-tag) {
  background: var(--ailove-subtle);
  color: var(--ailove-ink-secondary);
  border: 1px solid rgba(225, 190, 192, 0.35);
}

.md-preview :deep(.md-fm-chip.is-meta) {
  font-family: var(--ailove-font-mono);
  background: #fff6e8;
  color: #8b5000;
}

.md-preview :deep(.md-h) {
  color: var(--ailove-ink-primary);
  line-height: 1.35;
}

.md-preview :deep(.md-h1) {
  margin: 0 0 12px;
  padding-bottom: 10px;
  border-bottom: 1px solid rgba(225, 190, 192, 0.35);
  font-family: var(--ailove-font-editorial);
  font-size: 20px;
  font-weight: 700;
  letter-spacing: -0.015em;
}

.md-preview :deep(.md-h2) {
  margin: 20px 0 10px;
  padding-left: 10px;
  border-left: 3px solid var(--ailove-brand-400);
  font-size: 15.5px;
  font-weight: 700;
}

.md-preview :deep(.md-h3),
.md-preview :deep(.md-h4) {
  margin: 14px 0 6px;
  font-size: 14.5px;
  font-weight: 600;
}

.md-preview :deep(.md-p) {
  margin: 0 0 10px;
  color: var(--ailove-ink-primary);
}

.md-preview :deep(.md-quote) {
  margin: 10px 0 14px;
  padding: 10px 14px;
  border-left: 3px solid var(--ailove-brand-400);
  border-radius: 0 10px 10px 0;
  background: #fff6f8;
  color: var(--ailove-ink-secondary);
  font-size: 13.5px;
}

.md-preview :deep(.md-list) {
  margin: 6px 0 12px;
  padding-left: 20px;
}

.md-preview :deep(.md-list li) {
  margin-bottom: 5px;
}

.md-preview :deep(.md-hr) {
  border: none;
  border-top: 1px solid rgba(225, 190, 192, 0.42);
  margin: 16px 0;
}

.md-preview :deep(.md-inline-code) {
  font-family: var(--ailove-font-mono);
  font-size: 12.5px;
  padding: 1.5px 6px;
  border-radius: 5px;
  background: #f5eff0;
  color: #8f1434;
}

.md-preview :deep(.md-wikilink) {
  display: inline-flex;
  align-items: center;
  padding: 1px 8px;
  margin: 0 1px;
  border-radius: 999px;
  border: 1px solid var(--ailove-brand-200);
  background: var(--ailove-brand-50);
  color: var(--ailove-brand-600);
  font-size: 12.5px;
  font-weight: 600;
  font-family: inherit;
  line-height: 1.45;
  cursor: pointer;
  transition: all 0.15s var(--ailove-ease);
}

.md-preview :deep(.md-wikilink:hover) {
  background: var(--ailove-brand-600);
  border-color: var(--ailove-brand-600);
  color: #ffffff;
}

.md-preview :deep(.md-table-wrap) {
  margin: 10px 0 14px;
  overflow-x: auto;
  border: 1px solid rgba(225, 190, 192, 0.45);
  border-radius: 10px;
}

.md-preview :deep(.md-table) {
  width: 100%;
  border-collapse: collapse;
  font-size: 13px;
  background: #ffffff;
}

.md-preview :deep(.md-table th),
.md-preview :deep(.md-table td) {
  padding: 8px 12px;
  text-align: left;
  border-bottom: 1px solid rgba(225, 190, 192, 0.32);
  vertical-align: top;
}

.md-preview :deep(.md-table th) {
  background: var(--ailove-subtle);
  color: var(--ailove-ink-secondary);
  font-weight: 600;
  white-space: nowrap;
}

.md-preview :deep(.md-table tr:last-child td) {
  border-bottom: none;
}

.md-preview :deep(.md-code-block) {
  margin: 10px 0 14px;
  border-radius: 10px;
  overflow: hidden;
  border: 1px solid #2d2228;
  background: #1c1519;
}

.md-preview :deep(.md-code-head) {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 5px 12px;
  background: #281e23;
  color: #d6c3c9;
  font-size: 11.5px;
}

.md-preview :deep(.md-copy-btn) {
  border: 1px solid rgba(255, 218, 220, 0.25);
  background: transparent;
  color: #ffdadc;
  border-radius: 6px;
  padding: 2px 8px;
  font-size: 11px;
  cursor: pointer;
}

.md-preview :deep(.md-pre) {
  margin: 0;
  padding: 12px 14px;
  overflow-x: auto;
  color: #f8f1f3;
  font-family: var(--ailove-font-mono);
  font-size: 12.5px;
  line-height: 1.58;
}

.mono-editor :deep(textarea) {
  font-family: var(--ailove-font-mono);
  font-size: 12.5px;
}

.lint-grid {
  display: grid;
  grid-template-columns: 190px minmax(0, 1fr);
  gap: 16px;
  align-items: start;
}

.lint-score-box {
  padding: 20px 14px;
  border-radius: 12px;
  background: linear-gradient(135deg, #fff1f5, #fffafc);
  border: 1px solid var(--ailove-brand-200);
  text-align: center;
}

.score-val {
  font-family: var(--ailove-font-editorial);
  font-size: 38px;
  font-weight: 800;
  color: var(--ailove-brand-600);
}

.score-label {
  font-size: 12.5px;
  font-weight: 600;
  color: var(--ailove-ink-secondary);
}

.score-time {
  margin-top: 8px;
  font-size: 11px;
  color: var(--ailove-ink-muted);
}

.cli-code {
  margin: 0;
  padding: 14px 16px;
  border-radius: 12px;
  background: #1c1519;
  color: #f8f1f3;
  font-family: var(--ailove-font-mono);
  font-size: 12.5px;
  line-height: 1.62;
  overflow-x: auto;
}

@media (max-width: 1080px) {
  .studio-grid {
    grid-template-columns: 1fr;
  }

  .rail-list {
    max-height: 240px;
  }
}

@media (max-width: 860px) {
  .wiki-split,
  .lint-grid {
    grid-template-columns: 1fr;
  }

  .wiki-tree {
    max-height: 220px;
  }
}
</style>
