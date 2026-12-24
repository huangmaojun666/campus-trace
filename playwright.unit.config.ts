import { defineConfig } from '@playwright/test'

export default defineConfig({ testDir:'./frontend/tests', workers:1, reporter:'list' })
