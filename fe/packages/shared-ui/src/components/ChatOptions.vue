<template>
  <div class="flex flex-wrap gap-2 my-2">
    <button
      v-for="opt in options"
      :key="opt"
      type="button"
      class="px-4 py-2 text-sm rounded-full border border-blue-300 dark:border-blue-600 text-blue-700 dark:text-blue-300 bg-blue-50 dark:bg-blue-950/40 hover:bg-blue-100 dark:hover:bg-blue-900/60 active:scale-95 transition-all cursor-pointer"
      @click="$emit('pick', opt)"
    >
      {{ opt }}
    </button>
  </div>
</template>

<script setup lang="ts">
defineProps<{ options: string[] }>();
defineEmits<{ pick: [value: string] }>();
</script>
