import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
import { existsSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

const localConfig = fileURLToPath(
  new URL('./src/config/appConfig.js', import.meta.url),
);
const exampleConfig = fileURLToPath(
  new URL('./src/config/appConfig.example.js', import.meta.url),
);
const resolvedAppConfig = existsSync(localConfig) ? localConfig : exampleConfig;

export default defineConfig({
  plugins: [react()],
  resolve: {
    alias: [
      {
        find: /^(?:\.\/|\.\.\/)config\/appConfig\.js$/,
        replacement: resolvedAppConfig,
      },
    ],
  },
  server: {
    proxy: {
      '/api': {
        target: 'http://127.0.0.1:8000',
        changeOrigin: true,
      },
    },
  },
});
