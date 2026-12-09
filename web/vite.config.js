import { resolve } from 'node:path'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'
import { defineConfig, loadEnv } from 'vite'

const LOCAL_PROXY_TARGET_PATTERN =
  /^https?:\/\/(?:127(?:\.\d{1,3}){3}|localhost|\[::1\])(?::\d+)?(?:\/|$)/i

// https://vite.dev/config/
export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, import.meta.dirname, '')
  const apiProxyTarget = (env.VITE_API_PROXY_TARGET || 'http://127.0.0.1:9999').trim()
  // Keep browser Host header for local proxies so backend Origin/Host CSRF checks on /refresh_token succeed.
  const changeOrigin = !LOCAL_PROXY_TARGET_PATTERN.test(apiProxyTarget)

  return {
    plugins: [react(), tailwindcss()],
    resolve: {
      alias: {
        '@': resolve(import.meta.dirname, 'src'),
      },
    },
    server: {
      host: '127.0.0.1',
      // Vite 8 browser console forwarding to terminal.
      forwardConsole: true,
      // Vite 8.4 hardened allow-list file serving check.
      fs: {
        strict: 'extended',
      },
      warmup: {
        clientFiles: ['./src/main.jsx', './src/App.jsx', './src/router/index.jsx'],
      },
      proxy: {
        '/api': {
          target: apiProxyTarget, // Use 127.0.0.1 by default to avoid IPv6 issues.
          changeOrigin,
        },
        '/static': {
          target: apiProxyTarget,
          changeOrigin,
        },
      },
    },
    build: {
      // Vite 8 Rust toolchain minifiers (Oxc for JS, Lightning CSS for CSS).
      minify: 'oxc',
      cssMinify: 'lightningcss',
      rolldownOptions: {
        output: {
          // Vite 8 / Rolldown declarative chunk splitting (replaces legacy Rollup manualChunks).
          codeSplitting: {
            groups: [
              {
                name: 'vendor-react',
                test: /node_modules[\\/](?:react|react-dom|react-router|react-router-dom|scheduler)[\\/]/,
                priority: 40,
              },
              {
                name: 'vendor-echarts',
                test: /node_modules[\\/]echarts[\\/]/,
                priority: 32,
              },
              {
                name: 'vendor-zrender',
                test: /node_modules[\\/]zrender[\\/]/,
                priority: 30,
              },
              {
                name: 'vendor-radix',
                test: /node_modules[\\/](?:radix-ui|@radix-ui|@floating-ui)[\\/]/,
                priority: 25,
              },
              {
                name: 'vendor-calendar',
                test: /node_modules[\\/](?:react-day-picker|date-fns|@date-fns)[\\/]/,
                priority: 20,
              },
              {
                name: 'vendor-icons',
                test: /node_modules[\\/]lucide-react[\\/]/,
                priority: 15,
              },
              {
                name: 'vendor',
                test: /node_modules[\\/]/,
                minShareCount: 2,
                priority: 10,
              },
            ],
          },
        },
      },
    },
  }
})
