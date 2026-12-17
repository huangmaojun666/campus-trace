<script setup lang="ts">
import type { Version } from '@/types/api'
import StatusPill from '@/components/common/StatusPill.vue'
defineProps<{ version: Pick<Version, 'v' | 'status' | 'sync'> }>()
</script>
<template>V{{ version.v }} <StatusPill :status="version.status" :sync="version.sync" /></template>
