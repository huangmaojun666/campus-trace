import { defineConfig } from 'vitest/config'
import { fileURLToPath } from 'node:url'
export default defineConfig({ resolve: { alias: { '@': fileURLToPath(new URL('./frontend/src', import.meta.url)) } }, test: { include: ['frontend/tests/**/*.test.ts'], environment: 'node' } })
