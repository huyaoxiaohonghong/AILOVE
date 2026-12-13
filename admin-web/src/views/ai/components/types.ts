import type { EmotionCareNotice, InvokedSkillMeta } from '@/api/ai'

export interface ChatBubble {
  id: number
  role: 'user' | 'assistant'
  content: string
  reasoning?: string
  modelLabel?: string
  tokenUsage?: number
  loveProfileInjected?: boolean
  emotionCare?: EmotionCareNotice | null
  invokedSkills?: InvokedSkillMeta[]
  insightFiled?: boolean
  isError?: boolean
}
