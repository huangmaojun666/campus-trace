import {defineConfig, loadEnv} from 'vite'
import vue from '@vitejs/plugin-vue'
import {fileURLToPath} from 'node:url'
export default defineConfig(({mode}) => {
  const env = loadEnv(mode, fileURLToPath(new URL('.', import.meta.url)), '')
  return {
    plugins: [vue()],
    resolve: {alias: {'@': fileURLToPath(new URL('./src', import.meta.url))}},
    server: {proxy: {'/api': env.VITE_API_TARGET || 'http://127.0.0.1:8080'}},
    build: {rollupOptions: {output: {manualChunks: {vue: ['vue','vue-router','pinia']}}}},
  }
})
