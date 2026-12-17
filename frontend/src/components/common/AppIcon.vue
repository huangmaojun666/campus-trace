<script setup lang="ts">
import { MessageSquare, Library, History, ShieldCheck, ArrowUpRight, ArrowRight, Plus, Search, FileText, Link, ChevronRight, LogOut, Menu, X, Copy, Check, ExternalLink, RefreshCw, AlertTriangle, BookOpen, Layers, Trash2, Clock, Send, CircleHelp, LayoutDashboard, Network } from 'lucide-vue-next'
withDefaults(defineProps<{ name: string; size?: number }>(), { size: 20 })
const icons: Record<string, unknown> = { ask: MessageSquare, library: Library, history: History, shield: ShieldCheck, up: ArrowUpRight, arrow: ArrowRight, plus: Plus, search: Search, file: FileText, link: Link, chevron: ChevronRight, logout: LogOut, menu: Menu, close: X, copy: Copy, check: Check, external: ExternalLink, refresh: RefreshCw, warning: AlertTriangle, book: BookOpen, layers: Layers, trash: Trash2, clock: Clock, send: Send, help: CircleHelp, dashboard: LayoutDashboard, network: Network }
</script>
<template><component :is="icons[name] || FileText" :size="size" :stroke-width="1.7" aria-hidden="true" /></template>
