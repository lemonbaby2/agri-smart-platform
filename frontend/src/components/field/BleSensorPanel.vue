<template>
  <div class="bs-panel">
    <!-- 环境提示：网页里调不了蓝牙，先讲清楚，别让用户以为坏了 -->
    <div v-if="!native" class="bs-alert">
      <p class="bs-alert-t">当前在浏览器里，无法连接蓝牙</p>
      <p class="bs-alert-s">
        蓝牙需要装成 App 才能用（iPhone 的 Safari 本身不支持网页蓝牙）。
        用电脑浏览器时可以先看下面的「最近读数」。
      </p>
    </div>

    <div v-if="message" class="bs-msg" :class="messageType">{{ message }}</div>

    <!-- 扫描 -->
    <div class="bs-card">
      <div class="bs-card-h">
        <span>① 扫描附近的传感器</span>
        <span v-if="scanning" class="bs-pulse">扫描中…</span>
      </div>
      <button class="bs-btn bs-btn-main" :disabled="scanning || !native" @click="startScan">
        {{ scanning ? '正在扫描，请稍候' : '开始扫描蓝牙设备' }}
      </button>

      <div v-if="devices.length" class="bs-list">
        <div
          v-for="d in devices"
          :key="d.deviceId"
          class="bs-device"
          :class="{ active: d.deviceId === connectedId }"
          @click="connect(d)"
        >
          <div class="bs-device-main">
            <p class="bs-device-name">
              {{ d.name }}
              <span v-if="d.beacon" class="bs-tag">信标</span>
              <span v-if="d.deviceId === connectedId" class="bs-tag bs-tag-ok">已连接</span>
            </p>
            <p class="bs-device-id">{{ shortId(d.deviceId) }}</p>
          </div>
          <div class="bs-device-signal">
            <div class="bs-bar">
              <span :style="{ width: signalWidth(d.rssi), background: rssiLevel(d.rssi).color }"></span>
            </div>
            <p class="bs-rssi">{{ d.rssi == null ? '—' : d.rssi }} dBm · {{ dist(d.rssi) }}</p>
          </div>
        </div>
      </div>
      <p v-else-if="!scanning && scanned" class="bs-empty">
        没扫到设备。确认传感器已开机、在 10 米内，并且没有被别的手机连着。
      </p>
    </div>

    <!-- 读数 -->
    <div v-if="connectedId" class="bs-card">
      <div class="bs-card-h">
        <span>② 读取数据</span>
        <span class="bs-link" @click="disconnect">断开</span>
      </div>

      <div class="bs-readings">
        <div class="bs-reading">
          <p class="bs-reading-n">{{ fmt(reading.temperature, '℃') }}</p>
          <p class="bs-reading-l">温度</p>
        </div>
        <div class="bs-reading">
          <p class="bs-reading-n">{{ fmt(reading.humidity, '%') }}</p>
          <p class="bs-reading-l">空气湿度</p>
        </div>
        <div class="bs-reading">
          <p class="bs-reading-n">{{ fmt(reading.pressure, 'hPa') }}</p>
          <p class="bs-reading-l">气压</p>
        </div>
        <div class="bs-reading">
          <p class="bs-reading-n">{{ fmt(reading.battery, '%') }}</p>
          <p class="bs-reading-l">电量</p>
        </div>
      </div>

      <div class="bs-actions">
        <button class="bs-btn" :disabled="busy" @click="readNow">读一次</button>
        <button class="bs-btn" :disabled="busy || subscribing" @click="toggleSubscribe">
          {{ subscribing ? '停止实时' : '实时监听' }}
        </button>
      </div>

      <div v-if="services.length" class="bs-svcs">
        <p class="bs-svcs-h">设备暴露 {{ services.length }} 个服务（非标模块靠这个对照协议）</p>
        <p v-for="s in services" :key="s.uuid" class="bs-svc">
          {{ s.uuid.slice(0, 8) }}… · {{ s.characteristics.length }} 个特征值
          <span v-if="isEnvService(s.uuid)" class="bs-tag bs-tag-ok">标准环境服务</span>
        </p>
      </div>

      <p v-if="rawHex" class="bs-raw">原始字节：{{ rawHex }}</p>
    </div>

    <!-- 上报 -->
    <div v-if="hasValue" class="bs-card bs-card-accent">
      <div class="bs-card-h"><span>③ 用这份数据</span></div>
      <div class="bs-field">
        <label>所属棚号</label>
        <input v-model="plotCode" placeholder="例如 A1" />
      </div>
      <div class="bs-actions">
        <button class="bs-btn bs-btn-main" :disabled="busy" @click="report">上报到服务器</button>
        <button class="bs-btn" @click="$emit('use-reading', snapshot)">带入诊断页</button>
      </div>
      <p class="bs-hint">上报后，网页端和手机端都能看到这条读数。</p>
    </div>

    <!-- 最近读数（网页端也能看到 App 传上来的数据） -->
    <div class="bs-card">
      <div class="bs-card-h">
        <span>最近读数</span>
        <span class="bs-link" @click="loadLatest">刷新</span>
      </div>
      <div v-if="latest" class="bs-latest">
        <p class="bs-latest-line">
          {{ fmt(latest.temperature, '℃') }} / {{ fmt(latest.humidity, '%') }}
          <span class="bs-latest-plot" v-if="latest.plotCode">· {{ latest.plotCode }}</span>
        </p>
        <p class="bs-latest-time">{{ latest.readAt || '—' }}</p>
      </div>
      <p v-else class="bs-empty">还没有读数记录</p>
    </div>
  </div>
</template>

<script setup>
import { ref, computed, onBeforeUnmount, onMounted } from 'vue'
import request from '@/utils/request'
import {
  scanDevices,
  connectDevice,
  disconnectDevice,
  readEnvironment,
  subscribeEnvironment,
  listServices,
  rssiLevel,
  rssiToDistance,
  normalizeBleError,
  isBlePlatform,
  BLE_UUID
} from '@/services/ble'

const emit = defineEmits(['use-reading'])

const native = isBlePlatform()
const scanning = ref(false)
const scanned = ref(false)
const busy = ref(false)
const subscribing = ref(false)
const devices = ref([])
const connectedId = ref('')
const reading = ref({ temperature: null, humidity: null, pressure: null, battery: null })
const services = ref([])
const rawHex = ref('')
const message = ref('')
const messageType = ref('info')
const plotCode = ref('')
const latest = ref(null)
let unsubscribeFn = null

const hasValue = computed(() =>
  reading.value.temperature != null || reading.value.humidity != null || reading.value.pressure != null
)

const snapshot = computed(() => ({
  temperature: reading.value.temperature,
  humidity: reading.value.humidity,
  pressure: reading.value.pressure,
  deviceId: connectedId.value,
  plotCode: plotCode.value || ''
}))

function fmt(v, unit) {
  if (v == null || v === '') return '—'
  return `${v}${unit}`
}

function shortId(id) {
  if (!id) return ''
  return id.length > 22 ? `${id.slice(0, 8)}…${id.slice(-6)}` : id
}

function signalWidth(rssi) {
  if (typeof rssi !== 'number') return '0%'
  const pct = Math.max(4, Math.min(100, ((rssi + 100) / 60) * 100))
  return `${pct}%`
}

function dist(rssi) {
  const d = rssiToDistance(rssi)
  if (d == null) return '—'
  return d < 1 ? '1 米内' : `约 ${d} 米`
}

function isEnvService(uuid) {
  return String(uuid).toLowerCase().startsWith('0000181a')
}

function say(text, type = 'info') {
  message.value = text
  messageType.value = type
  if (type === 'ok') {
    setTimeout(() => {
      if (message.value === text) message.value = ''
    }, 3000)
  }
}

async function startScan() {
  devices.value = []
  scanning.value = true
  scanned.value = false
  message.value = ''
  try {
    await scanDevices({
      durationMs: 12000,
      onDevice(d) {
        const idx = devices.value.findIndex(x => x.deviceId === d.deviceId)
        if (idx >= 0) {
          devices.value[idx] = d
        } else {
          devices.value.push(d)
        }
        // 保持信号强的排前面，方便一眼看到最近的设备
        devices.value.sort((a, b) => (b.rssi ?? -999) - (a.rssi ?? -999))
      }
    })
  } catch (e) {
    say(normalizeBleError(e), 'err')
  } finally {
    scanning.value = false
    scanned.value = true
  }
}

async function connect(d) {
  if (busy.value) return
  if (connectedId.value === d.deviceId) return
  await stopSubscribe()
  busy.value = true
  say(`正在连接 ${d.name}…`)
  try {
    if (connectedId.value) {
      await disconnectDevice(connectedId.value).catch(() => {})
    }
    await connectDevice(d.deviceId)
    connectedId.value = d.deviceId
    reading.value = { temperature: null, humidity: null, pressure: null, battery: null }
    rawHex.value = ''
    say(`已连接 ${d.name}`, 'ok')
    services.value = await listServices(d.deviceId).catch(() => [])
    await readNow()
  } catch (e) {
    say(normalizeBleError(e), 'err')
  } finally {
    busy.value = false
  }
}

async function readNow() {
  if (!connectedId.value) return
  busy.value = true
  try {
    const env = await readEnvironment(connectedId.value)
    reading.value = {
      temperature: env.temperature,
      humidity: env.humidity,
      pressure: env.pressure,
      battery: env.battery
    }
    rawHex.value = Object.values(env.raw || {})[0] || ''
    if (!hasValue.value) {
      say('这个设备没有标准温湿度特征值。它可能是私有协议模块，可以点「上报」只存原始字节，或换支持环境感知服务的传感器。', 'warn')
    }
  } catch (e) {
    say(normalizeBleError(e), 'err')
  } finally {
    busy.value = false
  }
}

async function toggleSubscribe() {
  if (subscribing.value) {
    await stopSubscribe()
    return
  }
  if (!connectedId.value) return
  try {
    unsubscribeFn = await subscribeEnvironment(connectedId.value, sample => {
      reading.value = {
        temperature: sample.temperature,
        humidity: sample.humidity,
        pressure: sample.pressure,
        battery: reading.value.battery
      }
      rawHex.value = sample.raw || rawHex.value
    })
    subscribing.value = true
    say('已开启实时监听，读数会自动刷新', 'ok')
  } catch (e) {
    say(normalizeBleError(e), 'err')
  }
}

async function stopSubscribe() {
  if (unsubscribeFn) {
    try {
      await unsubscribeFn()
    } catch (e) {
      // ignore
    }
    unsubscribeFn = null
  }
  subscribing.value = false
}

async function disconnect() {
  await stopSubscribe()
  if (connectedId.value) {
    await disconnectDevice(connectedId.value).catch(() => {})
  }
  connectedId.value = ''
  services.value = []
  reading.value = { temperature: null, humidity: null, pressure: null, battery: null }
  rawHex.value = ''
  say('已断开')
}

async function report() {
  busy.value = true
  try {
    const res = await request.post('/ble-field/reading', {
      deviceId: connectedId.value || 'manual',
      deviceName: devices.value.find(d => d.deviceId === connectedId.value)?.name || '蓝牙传感器',
      plotCode: plotCode.value || null,
      temperature: reading.value.temperature,
      humidity: reading.value.humidity,
      pressure: reading.value.pressure,
      battery: reading.value.battery,
      raw: rawHex.value,
      source: 'app'
    })
    if (String(res.code) === '200') {
      say('上报成功', 'ok')
      await loadLatest()
    } else {
      say(res.msg || '上报失败', 'err')
    }
  } catch (e) {
    say(e.message || '上报失败，请检查后端地址是否正确', 'err')
  } finally {
    busy.value = false
  }
}

async function loadLatest() {
  try {
    const res = await request.get('/ble-field/reading/latest', { silentAuth: true })
    if (String(res.code) === '200') latest.value = res.data
  } catch (e) {
    // 静默失败：没登录或后端不可达时不打扰
  }
}

onMounted(() => {
  loadLatest()
})

onBeforeUnmount(() => {
  stopSubscribe()
  if (connectedId.value) {
    disconnectDevice(connectedId.value).catch(() => {})
  }
})
</script>

<style scoped>
.bs-panel { display: flex; flex-direction: column; gap: 14px; }

.bs-alert {
  background: #FAEEDA;
  border: 1px solid #EF9F27;
  border-radius: 12px;
  padding: 14px 16px;
}
.bs-alert-t { margin: 0 0 6px; font-size: 14px; font-weight: 500; color: #633806; }
.bs-alert-s { margin: 0; font-size: 13px; line-height: 1.6; color: #854F0B; }

.bs-msg {
  border-radius: 10px;
  padding: 10px 14px;
  font-size: 13px;
  line-height: 1.6;
}
.bs-msg.info { background: #E6F1FB; color: #0C447C; }
.bs-msg.ok { background: #E1F5EE; color: #085041; }
.bs-msg.warn { background: #FAEEDA; color: #633806; }
.bs-msg.err { background: #FCEBEB; color: #791F1F; }

.bs-card {
  background: #fff;
  border: 1px solid #E5E9E6;
  border-radius: 14px;
  padding: 16px;
}
.bs-card-accent { border-color: #9FE1CB; background: #F6FDFA; }
.bs-card-h {
  display: flex;
  justify-content: space-between;
  align-items: center;
  font-size: 14px;
  font-weight: 500;
  color: #1F2A24;
  margin-bottom: 12px;
}
.bs-link { font-size: 13px; color: #059669; font-weight: 400; cursor: pointer; }
.bs-pulse { font-size: 12px; color: #059669; font-weight: 400; }

.bs-btn {
  width: 100%;
  padding: 12px;
  border: 1px solid #D7DEDA;
  background: #fff;
  border-radius: 10px;
  font-size: 14px;
  color: #1F2A24;
  cursor: pointer;
}
.bs-btn:disabled { opacity: .5; cursor: not-allowed; }
.bs-btn-main {
  background: #059669;
  border-color: #059669;
  color: #fff;
  font-weight: 500;
}
.bs-actions { display: flex; gap: 10px; margin-top: 12px; }
.bs-actions .bs-btn { flex: 1; }

.bs-list { margin-top: 12px; display: flex; flex-direction: column; gap: 8px; }
.bs-device {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 12px;
  padding: 12px;
  border: 1px solid #EDF1EE;
  border-radius: 10px;
  background: #FAFBFA;
  cursor: pointer;
}
.bs-device.active { border-color: #1D9E75; background: #F0FAF6; }
.bs-device-main { min-width: 0; flex: 1; }
.bs-device-name {
  margin: 0 0 4px;
  font-size: 14px;
  color: #1F2A24;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.bs-device-id { margin: 0; font-size: 11px; color: #8A9490; font-family: ui-monospace, monospace; }
.bs-device-signal { width: 76px; flex-shrink: 0; }
.bs-bar { height: 6px; background: #E9EDEB; border-radius: 3px; overflow: hidden; }
.bs-bar span { display: block; height: 100%; border-radius: 3px; transition: width .2s; }
.bs-rssi { margin: 4px 0 0; font-size: 11px; color: #8A9490; text-align: right; }

.bs-tag {
  display: inline-block;
  font-size: 11px;
  padding: 1px 6px;
  border-radius: 4px;
  background: #EEEDFE;
  color: #3C3489;
  margin-left: 6px;
  vertical-align: middle;
}
.bs-tag-ok { background: #E1F5EE; color: #085041; }

.bs-readings { display: grid; grid-template-columns: repeat(4, 1fr); gap: 8px; }
.bs-reading { text-align: center; padding: 10px 4px; background: #F7FAF8; border-radius: 10px; }
.bs-reading-n { margin: 0 0 4px; font-size: 17px; font-weight: 500; color: #059669; }
.bs-reading-l { margin: 0; font-size: 11px; color: #8A9490; }

.bs-svcs { margin-top: 14px; padding-top: 12px; border-top: 1px dashed #E5E9E6; }
.bs-svcs-h { margin: 0 0 8px; font-size: 12px; color: #8A9490; }
.bs-svc { margin: 0 0 6px; font-size: 12px; color: #5F6B65; font-family: ui-monospace, monospace; }
.bs-raw {
  margin: 10px 0 0;
  font-size: 11px;
  color: #8A9490;
  font-family: ui-monospace, monospace;
  word-break: break-all;
}

.bs-field { margin-bottom: 4px; }
.bs-field label { display: block; font-size: 12px; color: #5F6B65; margin-bottom: 6px; }
.bs-field input {
  width: 100%;
  padding: 10px 12px;
  border: 1px solid #D7DEDA;
  border-radius: 10px;
  font-size: 14px;
  box-sizing: border-box;
}
.bs-hint { margin: 10px 0 0; font-size: 12px; color: #8A9490; line-height: 1.5; }

.bs-empty { margin: 12px 0 0; font-size: 13px; color: #8A9490; line-height: 1.6; }
.bs-latest-line { margin: 0 0 4px; font-size: 15px; color: #1F2A24; }
.bs-latest-plot { color: #059669; font-size: 13px; }
.bs-latest-time { margin: 0; font-size: 12px; color: #8A9490; }

@media (max-width: 420px) {
  .bs-readings { grid-template-columns: repeat(2, 1fr); }
}
</style>
