<script setup lang="ts">
import type { KBVisibility } from '@/api/kb'

const visible = defineModel<boolean>('visible', { required: true })

defineProps<{
  form: {
    name: string
    slug: string
    description: string
    visibility: KBVisibility
  }
}>()

const emit = defineEmits<{
  submit: []
}>()
</script>

<template>
  <el-dialog v-model="visible" title="新建 LLM Wiki 知识库" width="480px">
    <el-form label-width="92px">
      <el-form-item label="名称" required>
        <el-input v-model="form.name" placeholder="例如：高情商恋爱实战手册" />
      </el-form-item>
      <el-form-item label="Slug">
        <el-input v-model="form.slug" placeholder="留空自动生成（如 love-manual）" />
      </el-form-item>
      <el-form-item label="简介">
        <el-input v-model="form.description" type="textarea" :rows="2" placeholder="说明知识库包含哪些主题..." />
      </el-form-item>
      <el-form-item label="可见范围">
        <el-select v-model="form.visibility" style="width: 100%">
          <el-option label="私有（仅自己账号与小程序可见）" value="private" />
          <el-option label="公开（全站与小程序用户均可调用）" value="public" />
        </el-select>
      </el-form-item>
    </el-form>
    <template #footer>
      <el-button @click="visible = false">取消</el-button>
      <el-button type="primary" @click="emit('submit')">确认创建</el-button>
    </template>
  </el-dialog>
</template>
