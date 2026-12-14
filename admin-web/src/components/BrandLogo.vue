<script setup lang="ts">
import brandEmblem from '@/assets/nb-brand/brand-emblem.png'

withDefaults(
  defineProps<{
    size?: number
  }>(),
  {
    size: 36,
  },
)
</script>

<template>
  <div
    class="brand-mark"
    :style="{ width: `${size}px`, height: `${size}px`, borderRadius: `${Math.round(size * 0.26)}px` }"
    aria-hidden="true"
  >
    <img :src="brandEmblem" alt="" class="brand-emblem-img" draggable="false" />
  </div>
</template>

<style scoped>
.brand-mark {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
  overflow: hidden;
  box-shadow: 0 6px 18px -4px rgba(162, 15, 57, 0.36);
}

.brand-emblem-img {
  width: 100%;
  height: 100%;
  display: block;
  object-fit: contain;
  user-select: none;
}
</style>
