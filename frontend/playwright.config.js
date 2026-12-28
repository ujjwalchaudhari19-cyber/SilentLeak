import {defineConfig, devices} from '@playwright/test'
import {existsSync} from 'node:fs'
import {resolve} from 'node:path'

const python = process.platform === 'win32' ? '../backend/ujjwal/.venv/Scripts/python.exe' : '../backend/ujjwal/.venv/bin/python'
const interpreter = process.env.SILENTLEAK_TEST_PYTHON || (existsSync(python) ? resolve(python) : 'python')
const baseURL = 'http://127.0.0.1:5190'
export default defineConfig({
  testDir: './tests/browser',
  workers: 1,
  timeout: 45000,
  use: {
    baseURL,
    channel: process.env.SILENTLEAK_TEST_BROWSER || 'chromium',
    screenshot: 'only-on-failure'
  },
  projects: [
    {name:'desktop', use:{viewport:{width:1366,height:768}}},
    {name:'mobile', use:{...devices['Pixel 5']}},
    {name:'small-phone', use:{...devices['Pixel 5'], viewport:{width:320,height:568}}}
  ],
  webServer: [
    {
      command: '"' + interpreter + '" -B frontend/tests/browser/api.py',
      cwd: '..',
      url: 'http://127.0.0.1:8029/openapi.json',
      reuseExistingServer: false
    },
    {
      command: 'node node_modules/vite/bin/vite.js --host 127.0.0.1 --port 5190 --strictPort',
      env: {API_PROXY_TARGET:'http://127.0.0.1:8029', VITE_API_BASE_URL:'', VITE_DEMO_CSV_URL:'', VITE_FIREBASE_API_KEY:''},
      url: baseURL,
      reuseExistingServer: false
    }
  ]
})
