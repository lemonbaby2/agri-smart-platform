<template>
  <div class="fi-page">
    <div class="fi-head">
      <div>
        <h2 class="fi-title">现场巡检</h2>
        <p class="fi-sub">
          手机靠近传感器读温湿度、靠近棚口信标自动识别棚号。
          数据回传到系统，网页端与手机端看到的是同一条记录。
        </p>
      </div>
      <div class="fi-badges">
        <span class="fi-badge" :class="native ? 'on' : 'off'">
          {{ native ? 'App 模式' : '浏览器模式' }}
        </span>
      </div>
    </div>

    <!-- Tab -->
    <div class="fi-tabs">
      <button
        class="fi-tab"
        :class="{ active: tab === 'sensor' }"
        @click="tab = 'sensor'"
      >
        蓝牙传感器
      </button>
      <button
        class="fi-tab"
        :class="{ active: tab === 'patrol' }"
        @click="tab = 'patrol'"
      >
        巡检打卡
      </button>
    </div>

    <BleSensorPanel v-show="tab === 'sensor'" @use-reading="onUseReading" />
    <PatrolCheckinPanel v-show="tab === 'patrol'" />

    <!-- App 里才显示后端地址设置：换了网络/IP 时现场自己改 -->
    <div v-if="native" class="fi-card">
      <div class="fi-card-h" @click="showSettings = !showSettings">
        <span>连接设置</span>
        <span class="fi-link">{{ showSettings ? '收起' : '展开' }}</span>
      </div>
      <div v-if="showSettings" class="fi-settings">
        <p class="fi-settings-hint">
          当前后端：<code>{{ apiBase }}</code>
        </p>
        <div class="fi-field">
          <label>后端地址</label>
          <input v-model="apiInput" placeholder="https://pc-20251018bohh.tail83f79e.ts.net" />
        </div>
        <div class="fi-actions">
          <button class="fi-btn fi-btn-main" @click="saveApi">保存并重连</button>
          <button class="fi-btn" @click="resetApi">恢复默认</button>
        </div>
        <p class="fi-settings-hint">
          现场没有外网时，可以填成电脑的局域网地址，例如
          <code>http://192.168.1.100:9090</code>。
        </p>
      </div>
    </div>
  </div>
</template>

<script setup>
import { ref, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import BleSensorPanel from '@/components/field/BleSensorPanel.vue'
import PatrolCheckinPanel from '@/components/field/PatrolCheckinPanel.vue'
import {
  IS_NATIVE_APP,
  getAppApiBase,
  setAppApiBase,
  resetAppApiBase
} from '@/utils/request'

const router = useRouter()
const native = IS_NATIVE_APP
const tab = ref('sensor')
const showSettings = ref(false)
const apiBase = ref(getAppApiBase())
const apiInput = ref(getAppApiBase())

function onUseReading(payload) {
  // 把读到的温湿度带进诊断页，免去手工输入
  router.push({
    path: '/crop-diagnosis',
    query: {
      t: payload.temperature != null ? payload.temperature : undefined,
      h: payload.humidity != null ? payload.humidity : undefined,
      from: 'ble'
    }
  })
}

function saveApi() {
  try {
    setAppApiBase(apiInput.value)
    apiBase.value = getAppApiBase()
    window.location.reload()
  } catch (e) {
    alert(e.message)
  }
}

function resetApi() {
  resetAppApiBase()
  apiBase.value = getAppApiBase()
  apiInput.value = apiBase.value
  window.location.reload()
}

onMounted(() => {
  apiBase.value = getAppApiBase()
  apiInput.value = apiBase.value
})
</script>

<style scoped>
.fi-page {
  padding: 20px;
  max-width: 720px;
  margin: 0 auto;
  display: flex;
  flex-direction: column;
  gap: 16px;
}
.fi-head {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 16px;
}
.fi-title { margin: 0 0 8px; font-size: 20px; font-weight: 500; color: #1F2A24; }
.fi-sub { margin: 0; font-size: 13px; line-height: 1.7; color: #5F6B65; }
.fi-badges { flex-shrink: 0; }
.fi-badge {
  display: inline-block;
  font-size: 12px;
  padding: 4px 10px;
  border-radius: 999px;
}
.fi-badge.on { background: #E1F5EE; color: #085041; }
.fi-badge.off { background: #F1EFE8; color: #5F5E5A; }

.fi-tabs {
  display: flex;
  gap: 8px;
  background: #F1F5F2;
  padding: 4px;
  border-radius: 12px;
}
.fi-tab {
  flex: 1;
  padding: 10px;
  border: none;
  background: transparent;
  border-radius: 9px;
  font-size: 14px;
  color: #5F6B65;
  cursor: pointer;
}
.fi-tab.active {
  background: #fff;
  color: #059669;
  font-weight: 500;
  box-shadow: 0 1px 2px rgba(0, 0, 0, .04);
}

.fi-card { background: #fff; border: 1px solid #E5E9E6; border-radius: 14px; padding: 16px; }
.fi-card-h {
  display: flex; justify-content: space-between; align-items: center;
  font-size: 14px; font-weight: 500; color: #1F2A24; cursor: pointer;
}
.fi-link { font-size: 13px; color: #059669; font-weight: 400; }
.fi-settings { margin-top: 14px; }
.fi-settings-hint { margin: 0 0 12px; font-size: 12px; color: #8A9490; line-height: 1.6; word-break: break-all; }
.fi-settings-hint code { background: #F1F5F2; padding: 1px 6px; border-radius: 4px; font-size: 11px; }
.fi-field { margin-bottom: 12px; }
.fi-field label { display: block; font-size: 12px; color: #5F6B65; margin-bottom: 6px; }
.fi-field input {
  width: 100%; padding: 10px 12px;
  border: 1px solid #D7DEDA; border-radius: 10px;
  font-size: 13px; box-sizing: border-box;
}
.fi-actions { display: flex; gap: 10px; margin-bottom: 12px; }
.fi-btn {
  flex: 1; padding: 11px;
  border: 1px solid #D7DEDA; background: #fff;
  border-radius: 10px; font-size: 14px; color: #1F2A24; cursor: pointer;
}
.fi-btn-main { background: #059669; border-color: #059669; color: #fff; font-weight: 500; }

@media (max-width: 640px) {
  .fi-page { padding: 14px; }
  .fi-head { flex-direction: column; gap: 8px; }
  .fi-title { font-size: 18px; }
}
</style>
