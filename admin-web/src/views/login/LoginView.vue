<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, type FormInstance, type FormRules } from '@/plugins/element-plus'
import {
  checkEmailPolicy,
  resetPasswordByEmail,
  sendEmailCode,
  type CaptchaScene,
  type EmailAnalysisResult,
} from '@/api/auth'
import BrandLogo from '@/components/BrandLogo.vue'
import SliderCaptcha from '@/components/SliderCaptcha.vue'
import wordmarkDark from '@/assets/nb-brand/wordmark-dark.png'
import wordmarkLight from '@/assets/nb-brand/wordmark-light.png'
import { useAppStore } from '@/stores/app'
import { useAuthStore } from '@/stores/auth'

const route = useRoute()
const router = useRouter()
const appStore = useAppStore()
const authStore = useAuthStore()

const publicCfg = computed(() => appStore.publicConfig)
const showDemoAdminHint = import.meta.env.DEV
const demoAdminUser = import.meta.env.DEV ? 'admin' : ''
const demoAdminPass = import.meta.env.DEV ? 'Admin123456' : ''
const passwordMinLength = computed(() => Math.max(6, publicCfg.value.password_min_length || 8))
const registrationAllowed = computed(
  () => publicCfg.value.registration_enabled && !publicCfg.value.maintenance_mode,
)

const activeTab = ref<'login' | 'register' | 'reset'>('login')
const submitting = ref(false)
const sendingCode = ref(false)

// 弹窗滑动验证
const captchaDialogVisible = ref(false)
const captchaScene = ref<CaptchaScene>('login')
const captchaAction = ref<'login' | 'register' | 'send_register_code' | 'send_reset_code'>('login')

const captchaDialogTitle = computed(() => {
  if (captchaAction.value === 'login') return '登录安全验证'
  if (captchaAction.value === 'send_reset_code') return '找回密码安全验证'
  if (captchaAction.value === 'send_register_code') return '发送验证码安全验证'
  return '注册安全验证'
})

// 倒计时状态
const regCooldown = ref(0)
const resetCooldown = ref(0)
let regTimer: number | null = null
let resetTimer: number | null = null

function startCooldown(kind: 'register' | 'reset_password', seconds = 60) {
  if (kind === 'register') {
    if (regTimer !== null) window.clearInterval(regTimer)
    regCooldown.value = seconds
    regTimer = window.setInterval(() => {
      regCooldown.value = Math.max(0, regCooldown.value - 1)
      if (regCooldown.value === 0 && regTimer !== null) {
        window.clearInterval(regTimer)
        regTimer = null
      }
    }, 1000)
  } else {
    if (resetTimer !== null) window.clearInterval(resetTimer)
    resetCooldown.value = seconds
    resetTimer = window.setInterval(() => {
      resetCooldown.value = Math.max(0, resetCooldown.value - 1)
      if (resetCooldown.value === 0 && resetTimer !== null) {
        window.clearInterval(resetTimer)
        resetTimer = null
      }
    }, 1000)
  }
}

// 登录表单
const loginFormRef = ref<FormInstance>()
const loginForm = reactive({
  account: '',
  password: '',
})

const loginRules: FormRules = {
  account: [{ required: true, message: '请输入邮箱或管理员用户名', trigger: 'blur' }],
  password: [{ required: true, message: '请输入登录密码', trigger: 'blur' }],
}

// 注册表单
const registerFormRef = ref<FormInstance>()
const emailChecking = ref(false)
const emailCheckResult = ref<EmailAnalysisResult | null>(null)
const registerForm = reactive({
  email: '',
  email_code: '',
  invite_code: '',
  nickname: '',
  password: '',
  confirmPassword: '',
})

const registerRules = computed<FormRules>(() => ({
  email: [{ required: true, message: '请输入正规公共邮箱地址', trigger: 'blur' }],
  email_code: publicCfg.value.email_verify_required
    ? [
        { required: true, message: '请输入 6 位邮箱验证码', trigger: 'blur' },
        { pattern: /^\d{6}$/, message: '验证码应为 6 位数字', trigger: 'blur' },
      ]
    : [],
  invite_code: publicCfg.value.invite_code_required
    ? [{ required: true, message: '请输入小圈子邀请码', trigger: 'blur' }]
    : [],
  password: [
    { required: true, message: '请设置登录密码', trigger: 'blur' },
    {
      min: passwordMinLength.value,
      message: `密码长度至少为 ${passwordMinLength.value} 位`,
      trigger: 'blur',
    },
    {
      validator: (_rule, value: string, callback) => {
        if (value && (!/[A-Za-z]/.test(value) || !/\d/.test(value))) {
          callback(new Error('密码需同时包含字母和数字'))
        } else {
          callback()
        }
      },
      trigger: 'blur',
    },
  ],
  confirmPassword: [
    { required: true, message: '请再次输入密码', trigger: 'blur' },
    {
      validator: (_rule, value: string, callback) => {
        if (value !== registerForm.password) {
          callback(new Error('两次输入的密码不一致'))
        } else {
          callback()
        }
      },
      trigger: 'blur',
    },
  ],
}))

// 找回密码表单
const resetFormRef = ref<FormInstance>()
const resetForm = reactive({
  email: '',
  email_code: '',
  new_password: '',
  confirmPassword: '',
})

const resetRules = computed<FormRules>(() => ({
  email: [{ required: true, message: '请输入注册邮箱地址', trigger: 'blur' }],
  email_code: [
    { required: true, message: '请输入 6 位邮箱验证码', trigger: 'blur' },
    { pattern: /^\d{6}$/, message: '验证码应为 6 位数字', trigger: 'blur' },
  ],
  new_password: [
    { required: true, message: '请设置新登录密码', trigger: 'blur' },
    {
      min: passwordMinLength.value,
      message: `密码长度至少为 ${passwordMinLength.value} 位`,
      trigger: 'blur',
    },
    {
      validator: (_rule, value: string, callback) => {
        if (value && (!/[A-Za-z]/.test(value) || !/\d/.test(value))) {
          callback(new Error('密码需同时包含字母和数字'))
        } else {
          callback()
        }
      },
      trigger: 'blur',
    },
  ],
  confirmPassword: [
    { required: true, message: '请再次输入新密码', trigger: 'blur' },
    {
      validator: (_rule, value: string, callback) => {
        if (value !== resetForm.new_password) {
          callback(new Error('两次输入的密码不一致'))
        } else {
          callback()
        }
      },
      trigger: 'blur',
    },
  ],
}))

const trustPillars = [
  {
    title: '六层正规邮箱风控算法',
    desc: '实时 DNS MX 企业域名邮识别、编辑距离防仿冒与香农熵反批量注册。',
    tag: 'Email Trust',
  },
  {
    title: '7 维行为轨迹防机器人滑块',
    desc: '动态拼图渲染 + 费茨定律速度曲线 + Redis 一次性原子防重放票据。',
    tag: 'Anti-Bot',
  },
  {
    title: '多点在线 & 24 小时自动过期',
    desc: '支持最多 5 端并发在线管理、远程踢下线、登录审计与防爆破锁定。',
    tag: 'Session Guard',
  },
]

async function handleCheckEmail() {
  const email = registerForm.email.trim()
  if (!email || !email.includes('@')) {
    emailCheckResult.value = null
    return
  }
  emailChecking.value = true
  try {
    emailCheckResult.value = await checkEmailPolicy(email)
  } catch {
    emailCheckResult.value = null
  } finally {
    emailChecking.value = false
  }
}

const NON_ADMIN_ALLOWED_PREFIXES = ['/profile', '/ai-playground', '/knowledge-wiki']

function sanitizeRedirectPath(raw: unknown, isAdmin: boolean): string {
  const fallback = isAdmin ? '/dashboard' : '/profile'
  if (typeof raw !== 'string') return fallback
  const trimmed = raw.trim()
  if (
    !trimmed.startsWith('/') ||
    trimmed.startsWith('//') ||
    trimmed.startsWith('/\\') ||
    trimmed.startsWith('/login')
  ) {
    return fallback
  }
  if (!isAdmin) {
    const allowed = NON_ADMIN_ALLOWED_PREFIXES.some(
      (prefix) => trimmed === prefix || trimmed.startsWith(`${prefix}?`) || trimmed.startsWith(`${prefix}/`),
    )
    return allowed ? trimmed : '/profile'
  }
  return trimmed
}

async function submitAuthWithToken(scene: CaptchaScene, captchaToken: string) {
  submitting.value = true
  try {
    if (scene === 'login') {
      const res = await authStore.login(
        loginForm.account.trim(),
        loginForm.password,
        captchaToken,
      )
      captchaDialogVisible.value = false
      ElMessage.success(`欢迎回来，${res.user.nickname}`)
      const isAdmin =
        Boolean(res.user.is_admin_portal) ||
        res.user.role === 'super_admin' ||
        res.user.role === 'admin' ||
        res.user.role === 'operator'
      const redirect = sanitizeRedirectPath(route.query.redirect, isAdmin)
      await router.replace(redirect)
    } else {
      const res = await authStore.register({
        email: registerForm.email.trim(),
        password: registerForm.password,
        nickname: registerForm.nickname.trim() || undefined,
        captcha_token: captchaToken,
        email_code: registerForm.email_code.trim() || undefined,
        invite_code: registerForm.invite_code.trim() || undefined,
      })
      captchaDialogVisible.value = false
      ElMessage.success(`注册成功，欢迎加入 ${publicCfg.value.site_name || 'AILOVE'}，${res.user.nickname}`)
      await router.replace('/profile')
    }
  } catch {
    captchaDialogVisible.value = false
  } finally {
    submitting.value = false
  }
}

async function executeSendEmailCode(scene: 'register' | 'reset_password', captchaToken: string) {
  const email = (scene === 'register' ? registerForm.email : resetForm.email).trim()
  sendingCode.value = true
  try {
    const res = await sendEmailCode({ email, scene, captcha_token: captchaToken })
    captchaDialogVisible.value = false
    startCooldown(scene, res.cooldown_seconds || 60)
    ElMessage.success(`验证码已发往 ${res.email}，${res.expire_minutes} 分钟内有效`)
  } catch {
    captchaDialogVisible.value = false
  } finally {
    sendingCode.value = false
  }
}

async function handleSendRegisterCode() {
  if (!registrationAllowed.value) {
    ElMessage.warning('当前未开放自助注册，请联系管理员分配账号')
    return
  }
  const emailOk = await registerFormRef.value
    ?.validateField('email')
    .then(() => true)
    .catch(() => false)
  if (!emailOk) return

  const normalized = registerForm.email.trim().toLowerCase()
  if (!emailCheckResult.value || emailCheckResult.value.email !== normalized) {
    await handleCheckEmail()
  }
  if (emailCheckResult.value && !emailCheckResult.value.allowed) {
    ElMessage.error(emailCheckResult.value.summary)
    return
  }

  if (!publicCfg.value.slider_captcha_enabled) {
    await executeSendEmailCode('register', '')
    return
  }
  captchaAction.value = 'send_register_code'
  captchaScene.value = 'register'
  captchaDialogVisible.value = true
}

async function handleSendResetCode() {
  const emailOk = await resetFormRef.value
    ?.validateField('email')
    .then(() => true)
    .catch(() => false)
  if (!emailOk) return

  if (!publicCfg.value.slider_captcha_enabled) {
    await executeSendEmailCode('reset_password', '')
    return
  }
  captchaAction.value = 'send_reset_code'
  captchaScene.value = 'reset_password'
  captchaDialogVisible.value = true
}

async function handleResetPasswordSubmit() {
  const valid = await resetFormRef.value?.validate().catch(() => false)
  if (!valid) return

  submitting.value = true
  try {
    const email = resetForm.email.trim()
    await resetPasswordByEmail({
      email,
      email_code: resetForm.email_code.trim(),
      new_password: resetForm.new_password,
    })
    ElMessage.success('密码重置成功，请使用新密码登录')
    loginForm.account = email
    loginForm.password = ''
    resetForm.email_code = ''
    resetForm.new_password = ''
    resetForm.confirmPassword = ''
    activeTab.value = 'login'
  } finally {
    submitting.value = false
  }
}

async function handleOpenLoginCaptcha() {
  const valid = await loginFormRef.value?.validate().catch(() => false)
  if (!valid) return
  if (!publicCfg.value.slider_captcha_enabled) {
    await submitAuthWithToken('login', '')
    return
  }
  captchaAction.value = 'login'
  captchaScene.value = 'login'
  captchaDialogVisible.value = true
}

async function handleOpenRegisterCaptcha() {
  if (!registrationAllowed.value) {
    ElMessage.warning('当前未开放自助注册，请联系管理员分配账号')
    return
  }
  const valid = await registerFormRef.value?.validate().catch(() => false)
  if (!valid) return

  const normalized = registerForm.email.trim().toLowerCase()
  if (!emailCheckResult.value || emailCheckResult.value.email !== normalized) {
    await handleCheckEmail()
  }
  if (emailCheckResult.value && !emailCheckResult.value.allowed) {
    ElMessage.error(emailCheckResult.value.summary)
    return
  }

  if (publicCfg.value.email_verify_required || !publicCfg.value.slider_captcha_enabled) {
    await submitAuthWithToken('register', '')
    return
  }
  captchaAction.value = 'register'
  captchaScene.value = 'register'
  captchaDialogVisible.value = true
}

async function handleCaptchaVerified(payload: { token: string; humanScore: number }) {
  if (captchaAction.value === 'send_register_code') {
    await executeSendEmailCode('register', payload.token)
    return
  }
  if (captchaAction.value === 'send_reset_code') {
    await executeSendEmailCode('reset_password', payload.token)
    return
  }
  await submitAuthWithToken(captchaAction.value, payload.token)
}

onMounted(async () => {
  await appStore.loadPublicConfig()
  if (!registrationAllowed.value && activeTab.value === 'register') {
    activeTab.value = 'login'
  }
})

onBeforeUnmount(() => {
  if (regTimer !== null) window.clearInterval(regTimer)
  if (resetTimer !== null) window.clearInterval(resetTimer)
})

function fillDefaultAdmin() {
  if (!import.meta.env.DEV) return
  activeTab.value = 'login'
  loginForm.account = demoAdminUser
  loginForm.password = demoAdminPass
}
</script>

<template>
  <div class="auth-shell">
    <div class="auth-frame">
      <!-- 左侧：温润叙事品牌与风控理念面板 -->
      <section class="brand-panel">
        <div class="ambient-glow glow-rose" />
        <div class="ambient-glow glow-amber" />

        <div class="brand-panel-inner">
          <div class="brand-top">
            <BrandLogo :size="44" />
            <div>
              <img :src="wordmarkLight" alt="AILOVE" class="wordmark-img" />
              <div class="wordmark-sub">Warm Intelligence · Precision Trust</div>
            </div>
          </div>

          <div class="editorial-copy">
            <span class="eyebrow">AI 协同与可信账号中台</span>
            <h1>
              有温度的智能连接，<br />
              从每一次<em>可信验证</em>开始。
            </h1>
            <p class="lead">
              融合情感化交互设计与精密安全风控体系，让真实用户丝滑触达 AI 能力，让异常流量止步门外。
            </p>
          </div>

          <div class="pillar-list">
            <div v-for="item in trustPillars" :key="item.title" class="pillar-card">
              <div class="pillar-head">
                <span class="pillar-title">{{ item.title }}</span>
                <span class="pillar-badge">{{ item.tag }}</span>
              </div>
              <p class="pillar-desc">{{ item.desc }}</p>
            </div>
          </div>
        </div>
      </section>

      <!-- 右侧：极净交互登录 / 注册表单区 -->
      <section class="form-panel">
        <div class="mobile-brand">
          <BrandLogo :size="36" />
          <img :src="wordmarkDark" alt="AILOVE" class="mobile-wordmark-img" />
        </div>

        <div class="form-head">
          <h2>
            {{
              activeTab === 'login'
                ? `欢迎回到 ${publicCfg.site_name || 'AILOVE'}`
                : activeTab === 'register'
                  ? `创建你的 ${publicCfg.site_name || 'AILOVE'} 账号`
                  : '找回登录密码'
            }}
          </h2>
          <p>
            {{
              activeTab === 'login'
                ? '使用注册邮箱或管理员账号登录，支持多点会话与安全审计守护'
                : activeTab === 'register'
                  ? publicCfg.email_verify_required
                    ? '仅支持正规公共邮箱注册，须完成邮箱 6 位验证码核验'
                    : '仅支持正规公共邮箱注册，点击提交后完成拼图滑动验证'
                  : '通过已绑定邮箱接收一次性验证码重置密码并刷新旧设备会话'
            }}
          </p>
        </div>

        <el-alert
          v-if="publicCfg.maintenance_mode"
          title="系统当前正处于维护模式，暂仅限管理角色登录，已暂停新用户注册。"
          type="warning"
          show-icon
          :closable="false"
          style="margin-bottom: 16px"
        />

        <!-- 精致胶囊分段切换器 -->
        <div v-if="activeTab !== 'reset'" class="segmented-switch" role="tablist">
          <button
            type="button"
            role="tab"
            :aria-selected="activeTab === 'login'"
            class="seg-btn"
            :class="{ 'is-active': activeTab === 'login' }"
            @click="activeTab = 'login'"
          >
            账号登录
          </button>
          <button
            v-if="registrationAllowed"
            type="button"
            role="tab"
            :aria-selected="activeTab === 'register'"
            class="seg-btn"
            :class="{ 'is-active': activeTab === 'register' }"
            @click="activeTab = 'register'"
          >
            邮箱注册
          </button>
        </div>
        <div v-else class="reset-nav-bar">
          <span class="reset-nav-title">邮箱自助找回密码</span>
          <el-button link type="primary" size="small" @click="activeTab = 'login'">
            返回账号登录
          </el-button>
        </div>

        <!-- 登录表单 -->
        <el-form
          v-if="activeTab === 'login'"
          ref="loginFormRef"
          :model="loginForm"
          :rules="loginRules"
          label-position="top"
          size="large"
          class="auth-form"
          @submit.prevent="handleOpenLoginCaptcha"
        >
          <el-form-item label="邮箱 / 用户名" prop="account">
            <el-input
              v-model="loginForm.account"
              placeholder="请输入注册邮箱或管理员用户名"
              prefix-icon="User"
              clearable
            />
          </el-form-item>

          <el-form-item label="登录密码" prop="password">
            <el-input
              v-model="loginForm.password"
              type="password"
              show-password
              placeholder="请输入登录密码"
              prefix-icon="Lock"
            />
          </el-form-item>

          <div class="login-aux-row">
            <el-button link type="primary" size="small" @click="activeTab = 'reset'">
              忘记密码？通过邮箱重置
            </el-button>
          </div>

          <el-button
            type="primary"
            native-type="submit"
            :loading="submitting"
            class="submit-btn"
          >
            立即登录
          </el-button>

          <div v-if="showDemoAdminHint" class="auth-footer-hint">
            <span>管理员演示账号：<code>{{ demoAdminUser }}</code> / <code>{{ demoAdminPass }}</code></span>
            <el-button link type="primary" size="small" @click="fillDefaultAdmin">
              一键填充
            </el-button>
          </div>
        </el-form>

        <!-- 邮箱注册表单 -->
        <el-form
          v-else-if="activeTab === 'register'"
          ref="registerFormRef"
          :model="registerForm"
          :rules="registerRules"
          label-position="top"
          size="default"
          class="auth-form"
          @submit.prevent="handleOpenRegisterCaptcha"
        >
          <el-form-item label="正规个人邮箱" prop="email">
            <el-input
              v-model="registerForm.email"
              placeholder="支持 QQ / 163 / 126 / Gmail / Outlook / iCloud"
              prefix-icon="Message"
              clearable
              @blur="handleCheckEmail"
            >
              <template #append>
                <el-button :loading="emailChecking" @click="handleCheckEmail">检测</el-button>
              </template>
            </el-input>
          </el-form-item>

          <div
            v-if="emailCheckResult"
            class="email-check-card"
            :class="emailCheckResult.allowed ? 'is-ok' : 'is-blocked'"
          >
            <div class="check-row">
              <span class="check-status">
                {{ emailCheckResult.allowed ? '正规邮箱验证通过' : '已被邮箱风控算法拦截' }}
              </span>
              <span class="check-score mono-num">
                {{ emailCheckResult.provider }} · {{ emailCheckResult.trust_score }}分
              </span>
            </div>
            <div class="check-desc">{{ emailCheckResult.summary }}</div>
          </div>

          <el-form-item v-if="publicCfg.email_verify_required" label="6 位邮箱验证码" prop="email_code">
            <el-input
              v-model="registerForm.email_code"
              placeholder="请输入邮件收到的 6 位数字验证码"
              maxlength="6"
              clearable
            >
              <template #append>
                <el-button
                  :loading="sendingCode"
                  :disabled="regCooldown > 0 || sendingCode"
                  @click="handleSendRegisterCode"
                >
                  {{ regCooldown > 0 ? `${regCooldown}s 后重发` : '获取验证码' }}
                </el-button>
              </template>
            </el-input>
          </el-form-item>

          <el-form-item v-if="publicCfg.invite_code_required" label="小圈子邀请码" prop="invite_code">
            <el-input
              v-model="registerForm.invite_code"
              placeholder="请输入内测邀请码（如 LOVE-XXXXXX）"
              prefix-icon="Key"
              maxlength="32"
              clearable
            />
          </el-form-item>

          <el-form-item label="显示昵称（可选）" prop="nickname">
            <el-input
              v-model="registerForm.nickname"
              placeholder="留空默认使用邮箱前缀"
              prefix-icon="User"
              maxlength="32"
            />
          </el-form-item>

          <el-row :gutter="12">
            <el-col :span="12">
              <el-form-item label="设置密码" prop="password">
                <el-input
                  v-model="registerForm.password"
                  type="password"
                  show-password
                  :placeholder="`至少 ${passwordMinLength} 位含字母数字`"
                  prefix-icon="Lock"
                />
              </el-form-item>
            </el-col>
            <el-col :span="12">
              <el-form-item label="确认密码" prop="confirmPassword">
                <el-input
                  v-model="registerForm.confirmPassword"
                  type="password"
                  show-password
                  placeholder="再次输入密码"
                  prefix-icon="Lock"
                />
              </el-form-item>
            </el-col>
          </el-row>

          <el-button
            type="primary"
            native-type="submit"
            :loading="submitting || emailChecking"
            :disabled="emailCheckResult !== null && !emailCheckResult.allowed"
            class="submit-btn"
          >
            立即注册
          </el-button>
        </el-form>

        <!-- 忘记密码找回表单 -->
        <el-form
          v-else
          ref="resetFormRef"
          :model="resetForm"
          :rules="resetRules"
          label-position="top"
          size="default"
          class="auth-form"
          @submit.prevent="handleResetPasswordSubmit"
        >
          <el-alert
            v-if="!publicCfg.email_service_enabled"
            title="管理员尚未开启 SMTP 邮件服务，暂无法自助下发重置验证码（可在「系统配置 -> SMTP 邮件服务」启用）。"
            type="warning"
            show-icon
            :closable="false"
            style="margin-bottom: 14px"
          />

          <el-form-item label="绑定注册邮箱" prop="email">
            <el-input
              v-model="resetForm.email"
              placeholder="请输入账号绑定的邮箱地址"
              prefix-icon="Message"
              clearable
            />
          </el-form-item>

          <el-form-item label="6 位邮箱验证码" prop="email_code">
            <el-input
              v-model="resetForm.email_code"
              placeholder="请输入 6 位数字验证码"
              maxlength="6"
              clearable
            >
              <template #append>
                <el-button
                  :loading="sendingCode"
                  :disabled="resetCooldown > 0 || sendingCode || !publicCfg.email_service_enabled"
                  @click="handleSendResetCode"
                >
                  {{ resetCooldown > 0 ? `${resetCooldown}s 后重发` : '获取验证码' }}
                </el-button>
              </template>
            </el-input>
          </el-form-item>

          <el-row :gutter="12">
            <el-col :span="12">
              <el-form-item label="设置新密码" prop="new_password">
                <el-input
                  v-model="resetForm.new_password"
                  type="password"
                  show-password
                  :placeholder="`至少 ${passwordMinLength} 位含字母数字`"
                  prefix-icon="Lock"
                />
              </el-form-item>
            </el-col>
            <el-col :span="12">
              <el-form-item label="确认新密码" prop="confirmPassword">
                <el-input
                  v-model="resetForm.confirmPassword"
                  type="password"
                  show-password
                  placeholder="再次输入新密码"
                  prefix-icon="Lock"
                />
              </el-form-item>
            </el-col>
          </el-row>

          <el-button
            type="primary"
            native-type="submit"
            :loading="submitting"
            :disabled="!publicCfg.email_service_enabled"
            class="submit-btn"
          >
            验证并重置密码
          </el-button>
        </el-form>
      </section>
    </div>

    <!-- 点击登录/注册/发送验证码后触发的拼图滑块验证弹窗 -->
    <el-dialog
      v-model="captchaDialogVisible"
      :title="captchaDialogTitle"
      width="376px"
      align-center
      destroy-on-close
      :close-on-click-modal="false"
    >
      <div
        v-loading="submitting || sendingCode"
        element-loading-text="人机验证通过，正在安全提交..."
        class="dialog-captcha"
      >
        <p class="dialog-tip">拖动拼图对齐缺口，通过行为轨迹检测后自动继续</p>
        <SliderCaptcha
          v-if="captchaDialogVisible"
          :scene="captchaScene"
          @verified="handleCaptchaVerified"
        />
      </div>
    </el-dialog>
  </div>
</template>

<style scoped>
.auth-shell {
  min-height: 100vh;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 32px 20px;
  background:
    radial-gradient(circle at 12% 16%, rgba(196, 46, 79, 0.07), transparent 42%),
    radial-gradient(circle at 88% 84%, rgba(201, 122, 22, 0.07), transparent 44%),
    var(--ailove-canvas);
}

.auth-frame {
  width: 100%;
  max-width: 1040px;
  min-height: 620px;
  display: grid;
  grid-template-columns: 1.05fr 1fr;
  background: var(--ailove-surface);
  border-radius: var(--ailove-radius-xl);
  border: 1px solid var(--ailove-border);
  box-shadow: var(--ailove-shadow-elevated);
  overflow: hidden;
}

/* 左侧暖黑曜石品牌叙事面板（对齐 Stitch Nocturne Editorial） */
.brand-panel {
  position: relative;
  background: linear-gradient(155deg, #21151b 0%, #161114 58%, #201417 100%);
  color: #faf7f5;
  padding: 44px 40px;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  overflow: hidden;
}

.ambient-glow {
  position: absolute;
  border-radius: 50%;
  filter: blur(74px);
  pointer-events: none;
}

.glow-rose {
  width: 300px;
  height: 300px;
  background: rgba(162, 15, 57, 0.34);
  top: -70px;
  right: -60px;
}

.glow-amber {
  width: 250px;
  height: 250px;
  background: rgba(201, 122, 22, 0.18);
  bottom: -60px;
  left: -40px;
}

.brand-panel-inner {
  position: relative;
  z-index: 1;
  display: flex;
  flex-direction: column;
  height: 100%;
  justify-content: space-between;
  gap: 28px;
}

.brand-top {
  display: flex;
  align-items: center;
  gap: 14px;
}

.wordmark-img {
  height: 24px;
  width: auto;
  display: block;
  object-fit: contain;
}

.wordmark-sub {
  font-family: var(--ailove-font-mono);
  font-size: 11px;
  color: rgba(250, 247, 245, 0.62);
  letter-spacing: 0.04em;
  margin-top: 2px;
}

.eyebrow {
  display: inline-block;
  font-size: 11.5px;
  font-weight: 500;
  color: #ffdadc;
  background: rgba(255, 255, 255, 0.07);
  border: 1px solid rgba(255, 218, 220, 0.18);
  padding: 5px 13px;
  border-radius: 999px;
  margin-bottom: 18px;
}

.editorial-copy h1 {
  margin: 0 0 14px;
  font-family: var(--ailove-font-editorial);
  font-size: 31px;
  font-weight: 700;
  line-height: 1.32;
  letter-spacing: -0.02em;
  color: #ffffff;
}

.editorial-copy h1 em {
  font-style: italic;
  background: linear-gradient(95deg, #ffb2be 0%, #ffd0b0 100%);
  -webkit-background-clip: text;
  background-clip: text;
  color: transparent;
}

.lead {
  margin: 0;
  font-size: 13.5px;
  line-height: 1.7;
  color: rgba(250, 247, 245, 0.72);
}

.pillar-list {
  display: flex;
  flex-direction: column;
  gap: 11px;
}

.pillar-card {
  background: rgba(255, 255, 255, 0.05);
  border: 1px solid rgba(255, 255, 255, 0.09);
  border-radius: 12px;
  padding: 12px 14px;
  backdrop-filter: blur(8px);
}

.pillar-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 4px;
}

.pillar-title {
  font-size: 13px;
  font-weight: 600;
  color: #ffffff;
}

.pillar-badge {
  font-family: var(--ailove-font-mono);
  font-size: 10.5px;
  color: #fec3d2;
  background: rgba(225, 75, 104, 0.18);
  padding: 2px 8px;
  border-radius: 999px;
}

.pillar-desc {
  margin: 0;
  font-size: 12px;
  line-height: 1.55;
  color: rgba(250, 247, 245, 0.65);
}

/* 右侧表单区 */
.form-panel {
  padding: 42px 44px;
  display: flex;
  flex-direction: column;
  justify-content: center;
}

.mobile-brand {
  display: none;
  align-items: center;
  gap: 10px;
  margin-bottom: 20px;
}

.mobile-wordmark-img {
  height: 20px;
  width: auto;
  display: block;
  object-fit: contain;
}

.form-head h2 {
  margin: 0;
  font-family: var(--ailove-font-editorial);
  font-size: 26px;
  font-weight: 700;
  letter-spacing: -0.02em;
  color: var(--ailove-ink-primary);
}

.form-head p {
  margin: 8px 0 24px;
  font-size: 13px;
  line-height: 1.58;
  color: var(--ailove-ink-muted);
}

.segmented-switch {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 4px;
  padding: 4px;
  background: var(--ailove-well);
  border: 1px solid var(--ailove-border);
  border-radius: 14px;
  margin-bottom: 24px;
}

.seg-btn {
  border: none;
  background: transparent;
  padding: 10px 12px;
  border-radius: 10px;
  font-size: 13.5px;
  font-weight: 500;
  color: var(--ailove-ink-secondary);
  cursor: pointer;
  transition: all 0.18s var(--ailove-ease);
}

.seg-btn.is-active {
  background: #ffffff;
  color: var(--ailove-ink-primary);
  font-weight: 600;
  box-shadow: 0 2px 8px rgba(28, 28, 26, 0.08);
}

.auth-form :deep(.el-form-item__label) {
  font-weight: 500;
  font-size: 13px;
  color: var(--ailove-ink-secondary);
  padding-bottom: 6px;
}

.email-check-card {
  margin: -6px 0 14px;
  padding: 10px 12px;
  border-radius: 10px;
  font-size: 12px;
  line-height: 1.5;
}

.email-check-card.is-ok {
  background: var(--ailove-success-bg);
  border: 1px solid var(--ailove-success-border);
  color: #065f46;
}

.email-check-card.is-blocked {
  background: var(--ailove-danger-bg);
  border: 1px solid var(--ailove-danger-border);
  color: var(--ailove-danger);
}

.check-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 3px;
}

.check-status {
  font-weight: 600;
}

.check-score {
  font-size: 11.5px;
  font-weight: 600;
}

.submit-btn {
  width: 100%;
  height: 44px;
  font-size: 15px;
  border-radius: 10px;
  margin-top: 8px;
}

.login-aux-row {
  display: flex;
  justify-content: flex-end;
  margin: -8px 0 6px;
}

.reset-nav-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 8px 12px;
  margin-bottom: 18px;
  border-radius: 10px;
  background: var(--ailove-canvas);
  border: 1px solid var(--ailove-border);
}

.reset-nav-title {
  font-size: 13px;
  font-weight: 600;
  color: var(--ailove-ink-primary);
}

.auth-footer-hint {
  margin-top: 20px;
  padding-top: 16px;
  border-top: 1px solid var(--ailove-border);
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-size: 12px;
  color: var(--ailove-ink-muted);
}

.auth-footer-hint code {
  font-family: var(--ailove-font-mono);
  background: var(--ailove-canvas);
  padding: 2px 6px;
  border-radius: 5px;
  color: var(--ailove-ink-primary);
}

.dialog-captcha {
  display: flex;
  flex-direction: column;
  align-items: center;
  padding: 2px 0 8px;
}

.dialog-tip {
  margin: 0 0 14px;
  font-size: 13px;
  color: var(--ailove-ink-muted);
  text-align: center;
}

@media (max-width: 900px) {
  .auth-frame {
    grid-template-columns: 1fr;
    max-width: 460px;
    min-height: auto;
  }

  .brand-panel {
    display: none;
  }

  .mobile-brand {
    display: flex;
  }

  .form-panel {
    padding: 30px 24px 26px;
  }
}
</style>
