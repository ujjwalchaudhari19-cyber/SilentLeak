import { defineConfig, loadEnv } from 'vite'
import react from '@vitejs/plugin-react'
import {readFileSync} from 'node:fs'

function engineSample() {
  const source = readFileSync(new URL('../backend/shreeyash/engine/demo_data.csv', import.meta.url))
  const fileName = 'engine-sample.csv'
  return {
    name: 'engine-sample',
    configureServer(server) {
      server.middlewares.use('/' + fileName, (_, response) => {
        response.setHeader('Content-Type', 'text/csv')
        response.end(source)
      })
    },
    generateBundle() {
      this.emitFile({type:'asset', fileName, source})
    }
  }
}

export default defineConfig(({mode}) => {
  const env = loadEnv(mode, process.cwd(), 'API_PROXY_TARGET')
  const proxy = { '/api': env.API_PROXY_TARGET || 'http://127.0.0.1:8000' }
  return {
    plugins: [react(), engineSample()],
    server: { port: 5173, strictPort: true, proxy },
    preview: { proxy }
  }
})
