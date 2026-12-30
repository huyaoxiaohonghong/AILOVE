<script setup lang="ts">
import { computed, ref } from 'vue'
import { Files, FolderOpened } from '@/components/icons/nbIcons'
import type { KBVisibility } from '@/api/kb'
import { useAuthStore } from '@/stores/auth'

const visible = defineModel<boolean>('visible', { required: true })
const mode = defineModel<'zip' | 'folder'>('mode', { required: true })
const zipFile = defineModel<File | null>('zipFile', { required: true })
const folderFiles = defineModel<File[]>('folderFiles', { required: true })
const authStore = useAuthStore()
const canPublishPublic = computed(() => authStore.hasPermission('kb:manage'))

defineProps<{
  form: {
    name: string
    visibility: KBVisibility
    autoCompile: boolean
    useLlm: boolean
  }
  importing: boolean
  formatSize: (bytes: number) => string
}>()

const emit = defineEmits<{
  submit: []
}>()

const bundleZipInputRef = ref<HTMLInputElement | null>(null)
const bundleFolderInputRef = ref<HTMLInputElement | null>(null)

function onBundleZipChange(e: Event) {
  const input = e.target as HTMLInputElement
  zipFile.value = input.files?.[0] || null
  input.value = ''
}

function onBundleFolderChange(e: Event) {
  const input = e.target as HTMLInputElement
  folderFiles.value = Array.from(input.files || [])
  input.value = ''
}
</script>

<template>
  <el-dialog v-model="visible" title="整包上传（本地文件 + SKILL.md）" width="540px">
    <el-alert
      type="success"
      :closable="false"
      show-icon
      title="支持整个本地文件夹或 .zip 压缩包一次上传"
      description="包内包含 SKILL.md（及可选 wiki/、raw/、SCHEMA.md、index.md、log.md），云端将自动解析目录、编译缺失词条并立刻激活为可调用 Skill。"
      style="margin-bottom: 14px"
    />
    <el-tabs v-model="mode" type="border-card" style="margin-bottom: 14px">
      <el-tab-pane label="上传 .zip 整包" name="zip">
        <input
          ref="bundleZipInputRef"
          type="file"
          accept=".zip"
          class="hidden-file-input"
          @change="onBundleZipChange"
        />
        <div class="bundle-drop">
          <el-button type="primary" plain :icon="Files" @click="bundleZipInputRef?.click()">
            选择 .zip 压缩包
          </el-button>
          <span class="bundle-picked">
            {{ zipFile ? `已选：${zipFile.name} (${formatSize(zipFile.size)})` : '未选择文件（最大 20 MB）' }}
          </span>
        </div>
      </el-tab-pane>
      <el-tab-pane label="上传整个本地目录" name="folder">
        <input
          ref="bundleFolderInputRef"
          type="file"
          webkitdirectory
          multiple
          class="hidden-file-input"
          @change="onBundleFolderChange"
        />
        <div class="bundle-drop">
          <el-button type="primary" plain :icon="FolderOpened" @click="bundleFolderInputRef?.click()">
            选择本地知识库文件夹
          </el-button>
          <span class="bundle-picked">
            {{ folderFiles.length ? `已选目录内共 ${folderFiles.length} 个文件` : '将自动识别 SKILL.md、wiki/ 与 raw/ 文件' }}
          </span>
        </div>
      </el-tab-pane>
    </el-tabs>

    <el-form label-width="110px" size="small">
      <el-form-item label="自定义名称">
        <el-input v-model="form.name" placeholder="留空自动读取 SKILL.md 中的 name" />
      </el-form-item>
      <el-form-item label="可见性">
        <el-select v-model="form.visibility" style="width: 100%">
          <el-option label="私有（仅自己可调用）" value="private" />
          <el-option
            :label="canPublishPublic ? '公开（团队与小程序可调用）' : '公开（需平台知识库管理权限）'"
            value="public"
            :disabled="!canPublishPublic"
          />
        </el-select>
      </el-form-item>
      <el-form-item label="未编译文档处理">
        <el-checkbox v-model="form.autoCompile">若无 wiki/ 则自动执行编译入库</el-checkbox>
        <el-checkbox v-model="form.useLlm">优先用 LLM 深度编排</el-checkbox>
      </el-form-item>
    </el-form>
    <template #footer>
      <el-button @click="visible = false">取消</el-button>
      <el-button type="primary" :loading="importing" @click="emit('submit')">
        上传整包并激活 Skill
      </el-button>
    </template>
  </el-dialog>
</template>

<style scoped>
.hidden-file-input {
  display: none;
}

.bundle-drop {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 10px 4px;
}

.bundle-picked {
  font-size: 12.5px;
  color: #4b5563;
}
</style>
