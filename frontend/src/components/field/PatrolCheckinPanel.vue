<template>
  <div class="pc-panel">
    <div v-if="!native" class="pc-alert">
      <p class="pc-alert-t">巡检打卡需要在 App 里使用</p>
      <p class="pc-alert-s">
        手机 App 会扫描棚口贴的蓝牙信标，靠近即自动识别棚号。
        浏览器里看不到信标，但可以查看历史打卡记录。
      </p>
    </div>

    <div v-if="message" class="pc-msg" :class="messageType">{{ message }}</div>

    <!-- 今日概览 -->
    <div class="pc-stats">
      <div class="pc-stat">
        <p class="pc-stat-n">{{ stats.todayCheckins || 0 }}</p>
        <p class="pc-stat-l">今日打卡</p>
      </div>
      <div class="pc-stat">
        <p class="pc-stat-n">{{ stats.todayPlots || 0 }}</p>
        <p class="pc-stat-l">覆盖棚数</p>
      </div>
      <div class="pc-stat">
        <p class="pc-stat-n">{{ beacons.length }}</p>
        <p class="pc-stat-l">已登记信标</p>
      </div>
    </div>

    <!-- 扫描识别 -->
    <div class="pc-card">
      <div class="pc-card-h">
        <span>① 靠近棚口，扫描信标</span>
        <span v-if="scanning" class="pc-pulse">扫描中…</span>
      </div>
      <button class="pc-btn pc-btn-main" :disabled="scanning || !native" @click="startScan">
        {{ scanning ? '正在扫描，请稍候' : '扫描附近信标' }}
      </button>

      <!-- 识别结果 -->
      <div v-if="hit" class="pc-hit" :class="{ 'pc-hit-ok': hit.plotCode }">
        <p class="pc-hit-plot">
          {{ hit.plotName || '未登记的标签' }}
          <span v-if="hit.plotCode" class="pc-hit-code">{{ hit.plotCode }}</span>
        </p>
        <p class="pc-hit-meta">
          信号 {{ hit.rssi }} dBm · {{ distText(hit.rssi) }} ·
          <span :style="{ color: level(hit.rssi).color }">{{ level(hit.rssi).label }}</span>
        </p>
        <p v-if="!hit.plotCode" class="pc-hit-warn">
          这个信标还没绑定棚号，可以在下面登记。
        </p>
      </div>

      <div v-if="beaconList.length" class="pc-list">
        <p class="pc-list-h">扫到的信标</p>
        <div
          v-for="b in beaconList"
          :key="b.deviceId"
          class="pc-row"
          :class="{ active: hit && hit.deviceId === b.deviceId }"
          @click="selectBeacon(b)"
        >
          <div>
            <p class="pc-row-t">{{ b.name }}</p>
            <p class="pc-row-s">{{ b.beacon.uuid.slice(0, 8) }}… / {{ b.beacon.major }}-{{ b.beacon.minor }}</p>
          </div>
          <span class="pc-row-r">{{ b.rssi }} dBm</span>
        </div>
      </div>

      <p v-else-if="!scanning && scanned" class="pc-empty">
        没扫到信标。确认信标已装电池、在 5 米内；有些信标休眠后需要挥手或靠近才能唤醒。
      </p>
    </div>

    <!-- 打卡 -->
    <div v-if="hit && hit.plotCode" class="pc-card pc-card-accent">
      <div class="pc-card-h"><span>② 确认打卡</span></div>
      <div class="pc-field">
        <label>备注（可选）</label>
        <input v-model="remark" placeholder="例如：叶片有少量白粉，已拍照" />
      </div>
      <button class="pc-btn pc-btn-main" :disabled="busy" @click="submit">
        {{ busy ? '提交中…' : `在 ${hit.plotName || hit.plotCode} 打卡` }}
      </button>
    </div>

    <!-- 未登记信标 → 现场绑定 -->
    <div v-if="hit && !hit.plotCode" class="pc-card">
      <div class="pc-card-h"><span>把标签绑定到棚号</span></div>
      <div class="pc-field">
        <label>棚号</label>
        <input v-model="newPlotCode" placeholder="例如 A3" />
      </div>
      <div class="pc-field">
        <label>棚名称</label>
        <input v-model="newPlotName" placeholder="例如 4 号大棚 · 黄瓜区" />
      </div>
      <button class="pc-btn" :disabled="busy" @click="registerBeacon">登记这个信标</button>
    </div>

    <!-- 打卡记录 -->
    <div class="pc-card">
      <div class="pc-card-h">
        <span>打卡记录</span>
        <span class="pc-link" @click="loadRecords">刷新</span>
      </div>
      <div v-if="records.length">
        <div v-for="r in records" :key="r.id" class="pc-record">
          <div class="pc-record-main">
            <p class="pc-record-plot">{{ r.plotName || r.plotCode }}</p>
            <p class="pc-record-meta">
              {{ r.username || '匿名' }} · {{ r.rssi }} dBm
              <span v-if="r.temperature != null">· {{ r.temperature }}℃</span>
            </p>
            <p v-if="r.remark" class="pc-record-remark">{{ r.remark }}</p>
          </div>
          <span class="pc-record-time">{{ shortTime(r.checkTime) }}</span>
        </div>
      </div>
      <p v-else class="pc-empty">还没有打卡记录</p>
    </div>
  </div>
</template>

<script setup>
import { ref, onMounted, onBeforeUnmount } from 'vue'
import request from '@/utils/request'
import {
  scanDevices,
  rssiLevel,
  rssiToDistance,
  normalizeBleError,
  isBlePlatform
} from '@/services/ble'

const native = isBlePlatform()
const scanning = ref(false)
const scanned = ref(false)
const busy = ref(false)
const beaconList = ref([])
const beacons = ref([])
const hit = ref(null)
const records = ref([])
const stats = ref({ todayCheckins: 0, todayPlots: 0 })
const remark = ref('')
const newPlotCode = ref('')
const newPlotName = ref('')
const message = ref('')
const messageType = ref('info')

function level(rssi) {
  return rssiLevel(rssi)
}

function distText(rssi) {
  const d = rssiToDistance(rssi)
  if (d == null) return '距离未知'
  return d < 1 ? '1 米内' : `约 ${d} 米`
}

function shortTime(t) {
  if (!t) return ''
  const s = String(t).replace('T', ' ')
  return s.slice(5, 16)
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

/** 用扫描帧里的 uuid/major/minor 去信标表里找对应棚号 */
function matchLocal(beacon) {
  if (!beacon) return null
  const b = beacons.value.find(
    x =>
      String(x.beaconUuid).toLowerCase() === String(beacon.uuid).toLowerCase() &&
      Number(x.major) === Number(beacon.major) &&
      Number(x.minor) === Number(beacon.minor)
  )
  if (b) return { plotCode: b.plotCode, plotName: b.plotName }
  return { plotCode: null, plotName: null }
}

function selectBeacon(b) {
  const m = matchLocal(b.beacon)
  hit.value = {
    deviceId: b.deviceId,
    name: b.name,
    rssi: b.rssi,
    beacon: b.beacon,
    plotCode: m ? m.plotCode : null,
    plotName: m ? m.plotName : null
  }
  if (!m || !m.plotCode) {
    newPlotCode.value = ''
    newPlotName.value = ''
  }
}

async function startScan() {
  beaconList.value = []
  hit.value = null
  scanning.value = true
  scanned.value = false
  message.value = ''
  try {
    await scanDevices({
      durationMs: 12000,
      onDevice(d) {
        if (!d.beacon) return
        const idx = beaconList.value.findIndex(x => x.deviceId === d.deviceId)
        if (idx >= 0) {
          beaconList.value[idx] = d
        } else {
          beaconList.value.push(d)
        }
        beaconList.value.sort((a, b) => (b.rssi ?? -999) - (a.rssi ?? -999))
      }
    })
    // 扫完自动选中信号最强的那个，少点一次
    if (beaconList.value.length) {
      selectBeacon(beaconList.value[0])
    }
  } catch (e) {
    say(normalizeBleError(e), 'err')
  } finally {
    scanning.value = false
    scanned.value = true
  }
}

async function submit() {
  if (!hit.value || !hit.value.plotCode) return
  busy.value = true
  try {
    const res = await request.post('/ble-field/checkin', {
      plotCode: hit.value.plotCode,
      plotName: hit.value.plotName,
      beaconUuid: hit.value.beacon.uuid,
      major: hit.value.beacon.major,
      minor: hit.value.beacon.minor,
      rssi: hit.value.rssi,
      distance: rssiToDistance(hit.value.rssi),
      temperature: stats.value.latestReading ? stats.value.latestReading.temperature : null,
      humidity: stats.value.latestReading ? stats.value.latestReading.humidity : null,
      remark: remark.value || null
    })
    if (String(res.code) === '200') {
      say('打卡成功', 'ok')
      remark.value = ''
      await loadRecords()
      await loadSummary()
    } else {
      say(res.msg || '打卡失败', 'err')
    }
  } catch (e) {
    say(e.message || '打卡失败，请检查后端地址', 'err')
  } finally {
    busy.value = false
  }
}

async function registerBeacon() {
  if (!hit.value) return
  if (!newPlotCode.value.trim()) {
    say('请先填写棚号', 'warn')
    return
  }
  busy.value = true
  try {
    const res = await request.post('/ble-field/beacons', {
      plotCode: newPlotCode.value.trim(),
      plotName: newPlotName.value.trim() || newPlotCode.value.trim(),
      beaconUuid: hit.value.beacon.uuid,
      major: hit.value.beacon.major,
      minor: hit.value.beacon.minor
    })
    if (String(res.code) === '200') {
      say('信标已登记，现在可以打卡了', 'ok')
      await loadBeacons()
      selectBeacon({
        deviceId: hit.value.deviceId,
        name: hit.value.name,
        rssi: hit.value.rssi,
        beacon: hit.value.beacon
      })
    } else {
      say(res.msg || '登记失败', 'err')
    }
  } catch (e) {
    say(e.message || '登记失败', 'err')
  } finally {
    busy.value = false
  }
}

async function loadBeacons() {
  try {
    const res = await request.get('/ble-field/beacons', { silentAuth: true })
    if (String(res.code) === '200' && Array.isArray(res.data)) beacons.value = res.data
  } catch (e) {
    // 后端不可达时不阻塞页面
  }
}

async function loadRecords() {
  try {
    const res = await request.get('/ble-field/checkins?limit=20', { silentAuth: true })
    if (String(res.code) === '200' && Array.isArray(res.data)) records.value = res.data
  } catch (e) {
    // ignore
  }
}

async function loadSummary() {
  try {
    const res = await request.get('/ble-field/summary', { silentAuth: true })
    if (String(res.code) === '200' && res.data) {
      stats.value = res.data
      if (Array.isArray(res.data.beacons)) beacons.value = res.data.beacons
    }
  } catch (e) {
    // ignore
  }
}

onMounted(async () => {
  await loadSummary()
  await loadRecords()
})

onBeforeUnmount(() => {
  // 扫描在 scanDevices 内部到时自动停，这里无需额外处理
})
</script>

<style scoped>
.pc-panel { display: flex; flex-direction: column; gap: 14px; }

.pc-alert {
  background: #FAEEDA;
  border: 1px solid #EF9F27;
  border-radius: 12px;
  padding: 14px 16px;
}
.pc-alert-t { margin: 0 0 6px; font-size: 14px; font-weight: 500; color: #633806; }
.pc-alert-s { margin: 0; font-size: 13px; line-height: 1.6; color: #854F0B; }

.pc-msg { border-radius: 10px; padding: 10px 14px; font-size: 13px; line-height: 1.6; }
.pc-msg.info { background: #E6F1FB; color: #0C447C; }
.pc-msg.ok { background: #E1F5EE; color: #085041; }
.pc-msg.warn { background: #FAEEDA; color: #633806; }
.pc-msg.err { background: #FCEBEB; color: #791F1F; }

.pc-stats { display: grid; grid-template-columns: repeat(3, 1fr); gap: 10px; }
.pc-stat {
  background: #fff;
  border: 1px solid #E5E9E6;
  border-radius: 14px;
  padding: 14px 8px;
  text-align: center;
}
.pc-stat-n { margin: 0 0 4px; font-size: 22px; font-weight: 500; color: #059669; }
.pc-stat-l { margin: 0; font-size: 12px; color: #8A9490; }

.pc-card { background: #fff; border: 1px solid #E5E9E6; border-radius: 14px; padding: 16px; }
.pc-card-accent { border-color: #9FE1CB; background: #F6FDFA; }
.pc-card-h {
  display: flex; justify-content: space-between; align-items: center;
  font-size: 14px; font-weight: 500; color: #1F2A24; margin-bottom: 12px;
}
.pc-link { font-size: 13px; color: #059669; font-weight: 400; cursor: pointer; }
.pc-pulse { font-size: 12px; color: #059669; font-weight: 400; }

.pc-btn {
  width: 100%; padding: 12px;
  border: 1px solid #D7DEDA; background: #fff;
  border-radius: 10px; font-size: 14px; color: #1F2A24; cursor: pointer;
}
.pc-btn:disabled { opacity: .5; cursor: not-allowed; }
.pc-btn-main { background: #059669; border-color: #059669; color: #fff; font-weight: 500; margin-top: 12px; }

.pc-hit {
  margin-top: 14px; padding: 14px;
  border-radius: 12px; background: #FAEEDA; border: 1px solid #EF9F27;
}
.pc-hit-ok { background: #E1F5EE; border-color: #5DCAA5; }
.pc-hit-plot { margin: 0 0 6px; font-size: 16px; font-weight: 500; color: #1F2A24; }
.pc-hit-code {
  font-size: 12px; padding: 2px 8px; border-radius: 4px;
  background: rgba(255, 255, 255, .7); color: #085041; margin-left: 8px;
}
.pc-hit-meta { margin: 0; font-size: 13px; color: #5F6B65; }
.pc-hit-warn { margin: 8px 0 0; font-size: 12px; color: #854F0B; }

.pc-list { margin-top: 14px; }
.pc-list-h { margin: 0 0 8px; font-size: 12px; color: #8A9490; }
.pc-row {
  display: flex; justify-content: space-between; align-items: center;
  padding: 10px 12px; border: 1px solid #EDF1EE; border-radius: 10px;
  background: #FAFBFA; margin-bottom: 8px; cursor: pointer;
}
.pc-row.active { border-color: #1D9E75; background: #F0FAF6; }
.pc-row-t { margin: 0 0 3px; font-size: 13px; color: #1F2A24; }
.pc-row-s { margin: 0; font-size: 11px; color: #8A9490; font-family: ui-monospace, monospace; }
.pc-row-r { font-size: 12px; color: #5F6B65; }

.pc-field { margin-bottom: 10px; }
.pc-field label { display: block; font-size: 12px; color: #5F6B65; margin-bottom: 6px; }
.pc-field input {
  width: 100%; padding: 10px 12px;
  border: 1px solid #D7DEDA; border-radius: 10px;
  font-size: 14px; box-sizing: border-box;
}

.pc-record {
  display: flex; justify-content: space-between; gap: 12px;
  padding: 12px 0; border-bottom: 1px solid #F0F3F1;
}
.pc-record:last-child { border-bottom: none; }
.pc-record-main { min-width: 0; }
.pc-record-plot { margin: 0 0 4px; font-size: 14px; color: #1F2A24; }
.pc-record-meta { margin: 0; font-size: 12px; color: #8A9490; }
.pc-record-remark { margin: 6px 0 0; font-size: 12px; color: #5F6B65; line-height: 1.5; }
.pc-record-time { font-size: 11px; color: #B4B2A9; flex-shrink: 0; }

.pc-empty { margin: 12px 0 0; font-size: 13px; color: #8A9490; line-height: 1.6; }

@media (max-width: 420px) {
  .pc-stat { padding: 12px 6px; }
  .pc-stat-n { font-size: 19px; }
}
</style>
