import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
import { resolve } from 'path'

export default defineConfig(({ mode }) => {
  // mode=capacitor 是手机 App 构建：
  //   - 产物单独放 dist-app，避免覆盖网页版/安装包用的 dist
  //   - base 用相对路径，WebView 内不依赖站点根
  const isApp = mode === 'capacitor'

  return {
    plugins: [vue()],

    // App 版不打包 3D 农场的模型和贴图（public/models 38M + public/textures 60M）。
    // 手机上跑 3D 数字孪生本来就不现实，去掉后 APK 从 103M 降到十几兆。
    publicDir: isApp ? 'public-app' : 'public',

    envPrefix: ['VITE_', 'VUE_APP_'],

    resolve: {
      alias: {
        '@': resolve(__dirname, 'src')
      },
      extensions: ['.mjs', '.js', '.ts', '.jsx', '.tsx', '.json', '.vue']
    },

    server: {
      host: '0.0.0.0',
      port: 8080,
      open: true,
      proxy: {
        '/api': {
          target: 'http://localhost:9090',
          changeOrigin: true,
          rewrite: (path) => path.replace(/^\/api/, '')
        }
      }
    },

    base: isApp ? './' : (process.env.VUE_APP_ELECTRON === 'true' ? './' : '/'),

    build: {
      outDir: isApp ? 'dist-app' : 'dist',
      assetsDir: 'static',
      sourcemap: false,
      rollupOptions: {
        output: {
          manualChunks: {
            'chunk-libs': ['vue', 'vue-router', 'pinia', 'axios'],
            'chunk-element-plus': ['element-plus'],
            'chunk-echarts': ['echarts', 'echarts-gl']
          }
        }
      }
    },

    css: {
      preprocessorOptions: {
        scss: {
          api: 'modern-compiler'
        }
      }
    }
  }
})
