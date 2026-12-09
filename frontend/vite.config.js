import { defineConfig } from 'vite';

export default defineConfig({
  server: {
    fs: {
      allow: ['.', '../shared', '../policy_docs'],
    },
    proxy: {
      '/api': 'http://127.0.0.1:8000',
    },
  },
});
