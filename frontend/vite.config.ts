import path from 'path'
import { loadEnv } from 'vite'
import { defineConfig } from 'vitest/config'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'

const envDir = path.resolve(__dirname, '..')

function resolveAllowedHosts(env: Record<string, string>): string[] {
  const hosts = new Set(['localhost', '127.0.0.1'])
  for (const part of (env.WEB_ALLOWED_HOSTS ?? '').split(',')) {
    const host = part.trim()
    if (host) hosts.add(host)
  }
  return [...hosts]
}

function parsePort(name: string, value: string | undefined, fallback: string): number {
  const port = Number(value || fallback)
  if (!Number.isInteger(port) || port < 1 || port > 65535) {
    throw new Error(`${name} must be a valid port number`)
  }
  return port
}

// https://vite.dev/config/
export default defineConfig(({ mode }) => {
  // The repository-root .env is read for dev-server settings only. Vite exposes just
  // VITE_-prefixed variables to client code (default envPrefix), and none are used.
  // Defaults keep CI/production builds working when no .env exists.
  const env = loadEnv(mode, envDir, '')
  const port = parsePort('WEB_PORT', env.WEB_PORT, '5143')
  const apiPort = parsePort('API_PORT', env.API_PORT, '8888')
  const host = env.WEB_HOST || '127.0.0.1'
  const allowedHosts = resolveAllowedHosts(env)
  const proxy = {
    '/api': {
      target: `http://127.0.0.1:${apiPort}`,
      changeOrigin: true,
      // Forward the real client address (uvicorn trusts proxy headers from 127.0.0.1).
      xfwd: true,
    },
  }

  return {
    envDir,
    plugins: [react(), tailwindcss()],
    resolve: {
      alias: {
        '@': path.resolve(__dirname, './src'),
      },
    },
    server: {
      host,
      port,
      allowedHosts,
      proxy,
    },
    preview: {
      host,
      port,
      allowedHosts,
      proxy,
    },
    build: {
      // Production CSP has no data: in font-src, so fonts must stay separate files.
      assetsInlineLimit: (file: string) => (/\.woff2?$/.test(file) ? false : undefined),
    },
    test: {
      // Pure library tests run in node; component tests opt in with `// @vitest-environment jsdom`.
      environment: 'node',
      setupFiles: ['./src/test/setup.ts'],
      css: false,
    },
  }
})
