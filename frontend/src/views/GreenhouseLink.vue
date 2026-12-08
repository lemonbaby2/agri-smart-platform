<template>
  <div class="gh-page">
    <!-- ── 顶部：两条通道各自的状态，一眼看清谁在线 ── -->
    <div class="gh-hero">
      <div class="gh-hero-left">
        <div class="gh-ico">🌿</div>
        <div>
          <h1>大棚硬件直连接入</h1>
          <p>STM32F103 大棚控制器 · 近场蓝牙 / 农场远程双通道</p>
        </div>
      </div>
      <div class="gh-hero-right">
        <div class="chip" :class="sppConnected ? 'on' : 'off'">
          <i></i> BT04A 串口 {{ sppConnected ? '已连接' : '未连接' }}
        </div>
        <div class="chip" :class="bleConnected ? 'on' : 'off'">
          <i></i> 本地蓝牙 {{ bleConnected ? '已连接' : '未连接' }}
        </div>
        <div class="chip" :class="remoteOnline ? 'on' : 'off'">
          <i></i> 远程网关 {{ remoteOnline ? '在线' : '离线' }}
        </div>
      </div>
    </div>

    <!-- ── 环境自检：Web Bluetooth 有硬门槛，先说清楚而不是连不上再解释 ── -->
    <el-alert
      v-if="!btSupported"
      type="warning"
      :closable="false"
      show-icon
      class="gh-alert"
      title="当前页面环境无法使用 Web Bluetooth"
    >
      <div class="gh-alert-body">
        浏览器蓝牙要求<b>安全上下文</b>：必须是 <code>https://</code> 或 <code>localhost</code>。
        你现在访问的是 <code>{{ pageOrigin }}</code>，所以「本地蓝牙直连」按钮会被禁用——
        <b>远程网关通道不受影响，照常可用</b>。<br />
        想在局域网内测试本地蓝牙，用 Chrome 加参数启动：
        <code>--unsafely-treat-insecure-origin-as-secure={{ pageOrigin }}</code>
      </div>
    </el-alert>

    <el-alert
      v-else-if="!isBleModule"
      type="info"
      :closable="false"
      show-icon
      class="gh-alert"
      title="关于原厂 BT04A 模块的说明"
    >
      <div class="gh-alert-body">
        压缩包里的 <b>BT04A 是经典蓝牙（SPP）</b>，而 Web Bluetooth 只支持 <b>BLE GATT</b>，
        两者协议栈不互通，网页<b>无法</b>直连 BT04A。本页面走的是 ESP32 网关
        （BLE 名以 <code>AGRI-</code> 开头），接线与烧录见 <code>firmware/esp32_gateway/README.md</code>。
      </div>
    </el-alert>

    <!-- ── 通道选择 ── -->
    <div class="gh-channels">
      <!-- 通道 0：经典蓝牙 SPP —— 唯一能直连压缩包里 BT04A 的路 -->
      <div class="gh-card ch" :class="{ active: channel === 'spp' }" @click="channel = 'spp'">
        <div class="ch-top">
          <span class="ch-ico">🔌</span>
          <span class="ch-tag" :class="sppConnected ? 'live' : ''">{{ sppConnected ? 'LIVE' : '待连接' }}</span>
        </div>
        <h3>BT04A 经典蓝牙（SPP）</h3>
        <p>压缩包原装模块。先在手机系统蓝牙里配对 BT04A（PIN 1234），再在这里点连接。</p>
        <el-button
          v-if="!sppAvailable"
          type="info"
          disabled
          class="ch-btn"
        >网页不支持，请用 APK</el-button>
        <el-button
          v-else-if="!sppEnabled"
          type="warning"
          :loading="sppBusy"
          class="ch-btn"
          @click="enableSpp"
        >开启蓝牙 / 授权</el-button>
        <el-button
          v-else
          type="primary"
          :loading="sppBusy"
          class="ch-btn"
          @click="openSppPicker"
        >{{ sppConnected ? '断开连接' : '选择已配对设备' }}</el-button>
        <div v-if="sppName" class="ch-meta">已连：{{ sppName }}</div>
        <div v-else class="ch-meta">仅 APK 内置此通道</div>
      </div>

      <div class="gh-card ch" :class="{ active: channel === 'ble' }" @click="channel = 'ble'">
        <div class="ch-top">
          <span class="ch-ico">📶</span>
          <span class="ch-tag" :class="bleConnected ? 'live' : ''">{{ bleConnected ? 'LIVE' : '待连接' }}</span>
        </div>
        <h3>本地蓝牙直连</h3>
        <p>人在棚里，手机/笔记本贴着板子 10 m 内。零配对，点一下就连。</p>
        <el-button
          type="primary"
          :disabled="!btSupported || bleBusy"
          :loading="bleBusy"
          class="ch-btn"
          @click="bleConnected ? disconnectBle() : connectBle()"
        >
          {{ bleConnected ? '断开连接' : '搜索并连接' }}
        </el-button>
        <div v-if="bleDeviceName" class="ch-meta">已连：{{ bleDeviceName }}</div>
      </div>

      <div class="gh-card ch" :class="{ active: channel === 'remote' }" @click="channel = 'remote'">
        <div class="ch-top">
          <span class="ch-ico">🛰️</span>
          <span class="ch-tag" :class="remoteOnline ? 'live' : ''">{{ remoteOnline ? 'ONLINE' : '离线' }}</span>
        </div>
        <h3>农场远程网关</h3>
        <p>板子在农场自己联网上报，人在城里也能看能控。与蓝牙是否连接无关。</p>
        <el-select
          v-model="selectedDevice"
          placeholder="选择设备"
          size="default"
          class="ch-btn"
          :disabled="!devices.length"
          @change="loadRemote"
        >
          <el-option
            v-for="d in devices"
            :key="d.deviceId"
            :label="`${d.deviceName || d.deviceId}${d.online ? '' : '（离线）'}`"
            :value="d.deviceId"
          />
        </el-select>
        <div class="ch-meta">
          {{ devices.length ? `共 ${devices.length} 台设备` : '还没有设备上报过' }}
          <el-button link type="primary" size="small" @click="refreshDevices">刷新</el-button>
        </div>
      </div>

      <div class="gh-card tip">
        <h3>接的哪个协议</h3>
        <ul class="tip-list">
          <li><b>v2 行协议</b>：<code>S,lux,temp,humi,mode,led,fan,pump,jdq,beep,...</code></li>
          <li><b>兼容 v1 中文帧</b>：<code>光照：123Lux</code>（原厂固件也能显示）</li>
          <li><b>下行命令</b>：<code>L1</code> 灯开 / <code>P0</code> 水泵关 / <code>Tlux,80</code></li>
        </ul>
        <div class="tip-foot">协议全文：docs/04_蓝牙底层与大棚网关接入.md</div>
      </div>
    </div>

    <!-- ── 实时指标 ── -->
    <div class="gh-metrics">
      <div class="gm" v-for="m in metrics" :key="m.key">
        <div class="gm-head"><span>{{ m.icon }}</span>{{ m.label }}</div>
        <div class="gm-val">
          {{ m.value }}<small>{{ m.unit }}</small>
        </div>
        <div class="gm-bar"><i :style="{ width: m.pct + '%', background: m.color }"></i></div>
        <div class="gm-note">{{ m.note }}</div>
      </div>
    </div>

    <!-- ── 执行器控制 ── -->
    <div class="gh-card">
      <div class="card-head">
        <h3>执行器控制</h3>
        <div class="head-right">
          <el-radio-group v-model="workMode" size="small" @change="setMode">
            <el-radio-button label="1">自动</el-radio-button>
            <el-radio-button label="2">手动</el-radio-button>
          </el-radio-group>
          <span class="mode-hint">
            {{ workMode === '1' ? '按阈值自动控制，下发的开关会被板端覆盖' : '手动模式，网页下发的开关保持生效' }}
          </span>
        </div>
      </div>

      <div class="act-grid">
        <div
          v-for="a in actuators"
          :key="a.cmd"
          class="act"
          :class="{ on: state[a.field] === 1 }"
        >
          <div class="act-top">
            <span class="act-ico">{{ a.icon }}</span>
            <span class="act-name">{{ a.name }}</span>
          </div>
          <div class="act-state">{{ state[a.field] === 1 ? '运行中' : '已停止' }}</div>
          <div class="act-btns">
            <el-button size="small" :type="state[a.field] === 1 ? 'success' : 'default'"
                       :disabled="!canControl" @click="send(a.cmd + '1')">开</el-button>
            <el-button size="small" :type="state[a.field] === 1 ? 'default' : 'danger'"
                       :disabled="!canControl" @click="send(a.cmd + '0')">关</el-button>
          </div>
          <div class="act-pin">{{ a.pin }}</div>
        </div>
      </div>

      <div v-if="!canControl" class="gh-empty">
        两条通道都没连上。先连本地蓝牙，或在左侧选一台在线设备。
      </div>
    </div>

    <!-- ── 阈值 ── -->
    <div class="gh-card">
      <div class="card-head">
        <h3>阈值设置</h3>
        <span class="mode-hint">写进板子 RAM，掉电回默认值（原厂固件就是这样）</span>
      </div>
      <div class="th-grid">
        <div class="th" v-for="t in thresholds" :key="t.name">
          <label>{{ t.label }}</label>
          <el-input-number
            v-model="thresholdDraft[t.name]"
            :min="t.min" :max="t.max" :step="t.step"
            size="small" controls-position="right"
          />
          <el-button size="small" :disabled="!canControl" @click="send(`T${t.name},${thresholdDraft[t.name]}`)">写入</el-button>
          <span class="th-now">当前 {{ state[t.field] ?? '--' }}{{ t.unit }}</span>
        </div>
      </div>
    </div>

    <!-- ── 曲线 ── -->
    <div class="gh-card">
      <div class="card-head">
        <h3>环境曲线</h3>
        <div class="head-right">
          <span class="mode-hint">数据源：{{ channel === 'spp' ? 'BT04A 串口实时帧' : (channel === 'ble' ? '本地蓝牙实时帧' : '网关上报历史（/ble-field/history）') }}</span>
          <el-button size="small" @click="clearChart">清空</el-button>
        </div>
      </div>
      <div ref="chartEl" class="gh-chart"></div>
      <div v-if="!series.temp.length" class="gh-empty small">还没有数据点。连上板子后每 1.5–3 秒来一帧。</div>
    </div>

    <!-- ── 帧日志：现场排障最需要的部分 ── -->
    <div class="gh-card">
      <div class="card-head">
        <h3>原始帧日志</h3>
        <div class="head-right">
          <el-tag size="small" type="info">{{ logs.length }} 条</el-tag>
          <el-button size="small" @click="logs = []">清空</el-button>
        </div>
      </div>
      <div class="gh-logs">
        <div v-for="(l, i) in logs" :key="i" class="log" :class="l.kind">
          <span class="t">{{ l.time }}</span>
          <span class="dir">{{ l.dir }}</span>
          <span class="txt">{{ l.text }}</span>
        </div>
        <div v-if="!logs.length" class="gh-empty small">暂无通信。连上后这里会显示每一帧的原文与解析结果。</div>
      </div>
    </div>

    <!-- SPP 设备选择弹窗 -->
    <el-dialog v-model="sppPickerOpen" title="选择已配对的蓝牙设备" width="420px">
      <div v-if="!pairedDevices.length" class="gh-empty small">
        没有已配对设备。请先在手机「设置 → 蓝牙」里搜索并配对 BT04A（PIN 多为 1234 或 0000），再回来刷新。
      </div>
      <div v-for="d in pairedDevices" :key="d.address" class="spp-dev">
        <div>
          <b>{{ d.name }}</b>
          <small>{{ d.address }}</small>
        </div>
        <el-tag v-if="d.likelySpp" size="small" type="success">疑似模块</el-tag>
        <el-button size="small" type="primary" :loading="sppBusy"
                   @click="connectSpp(d.address, d.name)">连接</el-button>
      </div>
      <template #footer>
        <el-button @click="refreshPaired">刷新列表</el-button>
        <el-button @click="sppPickerOpen = false">关闭</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script>
import * as echarts from 'echarts'
import request from '@/utils/request'

/* Nordic UART Service —— ESP32 网关用的就是这套，通用性最好 */
const NUS_SERVICE = '6e400001-b5a3-f393-e0a9-e50e24dcca9e'
const NUS_RX = '6e400002-b5a3-f393-e0a9-e50e24dcca9e' // 网页 → 板
const NUS_TX = '6e400003-b5a3-f393-e0a9-e50e24dcca9e' // 板 → 网页
const NUS_SERVICE_UUID = NUS_SERVICE

/* S 帧字段顺序，改这个常量必须同步改固件与后端 */
const S_FIELDS = ['lux', 'soil_temp', 'soil_humi', 'mode', 'led', 'fan', 'pump', 'jdq', 'beep',
  'th_lux', 'th_temp_up', 'th_temp_lo', 'th_humi']

export default {
  name: 'GreenhouseLink',
  data() {
    return {
      channel: 'ble',
      btSupported: false,
      isBleModule: true,
      pageOrigin: '',

      bleBusy: false,
      bleConnected: false,
      bleDevice: null,
      bleDeviceName: '',
      bleTxChar: null,

      /* 经典蓝牙 SPP —— APK 里由原生插件提供，网页上不可用 */
      sppAvailable: false,
      sppEnabled: false,
      sppConnected: false,
      sppBusy: false,
      sppName: '',
      pairedDevices: [],
      sppPickerOpen: false,

      devices: [],
      selectedDevice: '',
      remoteOnline: false,
      pollTimer: null,

      workMode: '1',
      state: {
        lux: null, soil_temp: null, soil_humi: null, mode: null,
        led: 0, fan: 0, pump: 0, jdq: 0, beep: 0,
        th_lux: null, th_temp_up: null, th_temp_lo: null, th_humi: null
      },
      thresholdDraft: { lux: 100, tup: 40, tlo: 20, humi: 50 },

      series: { time: [], temp: [], humi: [], lux: [] },

      logs: [],
      chart: null
    }
  },

  computed: {
    canControl() {
      return this.sppConnected || this.bleConnected || this.remoteOnline
    },

    metrics() {
      const s = this.state
      const clamp = (v, lo, hi) => Math.max(0, Math.min(100, ((v - lo) / (hi - lo)) * 100))
      return [
        {
          key: 'lux', icon: '☀️', label: '光照强度', value: s.lux ?? '--', unit: ' lux',
          pct: s.lux == null ? 0 : clamp(s.lux, 0, 200),
          color: '#f7b500',
          note: '板端封顶 999 lux，强光段无分辨率'
        },
        {
          key: 'temp', icon: '🌡️', label: '土壤温度', value: s.soil_temp ?? '--', unit: ' ℃',
          pct: s.soil_temp == null ? 0 : clamp(s.soil_temp, 0, 45),
          color: '#f56c6c',
          note: `上限 ${s.th_temp_up ?? '--'} / 下限 ${s.th_temp_lo ?? '--'} ℃`
        },
        {
          key: 'humi', icon: '💧', label: '土壤湿度', value: s.soil_humi ?? '--', unit: ' %',
          pct: s.soil_humi ?? 0,
          color: '#409eff',
          note: `低于 ${s.th_humi ?? '--'}% 自动开泵`
        },
        {
          key: 'mode', icon: '🎛️', label: '当前模式', value: ({ 1: '自动', 2: '手动', 3: '设置' })[s.mode] || '--', unit: '',
          pct: s.mode === 1 ? 100 : s.mode === 2 ? 60 : 30,
          color: '#67c23a',
          note: s.mode === 2 ? '远程托管 3 分钟无命令会自动回自动' : '按阈值本地闭环'
        }
      ]
    },

    actuators() {
      return [
        { field: 'led', cmd: 'L', name: '补光灯', icon: '💡', pin: 'PB0' },
        { field: 'fan', cmd: 'F', name: '风扇', icon: '🌀', pin: 'PB1' },
        { field: 'pump', cmd: 'P', name: '水泵', icon: '⛲', pin: 'PB3' },
        { field: 'jdq', cmd: 'H', name: '加热片', icon: '🔥', pin: 'PB4' },
        { field: 'beep', cmd: 'B', name: '蜂鸣器', icon: '🔔', pin: 'PC13' }
      ]
    },

    thresholds() {
      return [
        { name: 'lux', field: 'th_lux', label: '光照阈值', unit: ' lux', min: 1, max: 200, step: 10 },
        { name: 'tup', field: 'th_temp_up', label: '土温上限', unit: ' ℃', min: 20, max: 40, step: 1 },
        { name: 'tlo', field: 'th_temp_lo', label: '土温下限', unit: ' ℃', min: 10, max: 30, step: 1 },
        { name: 'humi', field: 'th_humi', label: '土湿阈值', unit: ' %', min: 20, max: 70, step: 1 }
      ]
    }
  },

  async mounted() {
    this.pageOrigin = window.location.origin
    this.btSupported = this.checkBtSupport()
    this.initChart()
    this.refreshDevices()
    this.pollTimer = setInterval(this.pollRemote, 3000)
    await this.initSpp()
  },

  beforeUnmount() {
    if (this.pollTimer) clearInterval(this.pollTimer)
    if (this.chart) { this.chart.dispose(); this.chart = null }
    this.disconnectBle(true)
    this.disconnectSpp(true)
  },

  methods: {
    /* ── 环境检测：Web Bluetooth 的硬门槛就在这里，提前说清 ── */
    checkBtSupport() {
      if (typeof navigator === 'undefined' || !navigator.bluetooth) return false
      const secure = window.isSecureContext ||
        location.protocol === 'https:' ||
        ['localhost', '127.0.0.1'].includes(location.hostname)
      return !!secure
    },

    /* ══════════ 通道 0：经典蓝牙 SPP（仅 APK 内可用）══════════
       坑：Web 端 registerPlugin('BtSpp') 不会抛错，而是返回一个代理对象——
       所有方法"都存在"（typeof p.connect === 'function' 为真），但一调用就
       抛 "BtSpp plugin is not implemented on web" 的 pageerror。
       必须先判 isNativePlatform()，不能只看方法是否存在。 */
    async getSpp() {
      try {
        const mod = await import('@capacitor/core')
        if (!mod.Capacitor || !mod.Capacitor.isNativePlatform()) return null
        const p = mod.registerPlugin ? mod.registerPlugin('BtSpp') : null
        return p && typeof p.connect === 'function' ? p : null
      } catch (e) {
        return null
      }
    },

    async initSpp() {
      const p = await this.getSpp()
      this.sppPlugin = p
      this.sppAvailable = !!p
      if (!p) return
      try {
        const st = await p.isAvailable()
        this.sppEnabled = !!(st.enabled && st.permission)
        p.addListener('data', (ev) => {
          const line = (ev && ev.line) || ''
          this.pushLog('SPP', line, 'in')
          this.handleLine(line)
        })
        p.addListener('connected', (ev) => {
          this.sppConnected = true
          this.sppName = (ev && ev.name) || 'BT04A'
          this.channel = 'spp'
          this.pushLog('SPP', `已连接 ${this.sppName}`, 'ok')
          this.$message.success('BT04A 已连接，可以读写了')
        })
        p.addListener('disconnected', (ev) => {
          this.sppConnected = false
          this.sppName = ''
          this.pushLog('SPP', `断开：${(ev && ev.reason) || '未知'}`, 'err')
        })
        p.addListener('log', (ev) => this.pushLog((ev && ev.tag) || 'SPP', (ev && ev.text) || '', 'out'))
      } catch (e) {
        this.pushLog('SPP', `插件初始化失败：${e.message || e}`, 'err')
      }
    },

    async enableSpp() {
      const p = await this.getSpp()
      if (!p) return
      this.sppBusy = true
      try {
        await p.requestPermission()
        const st = await p.isAvailable()
        this.sppEnabled = !!(st.enabled && st.permission)
        if (!st.enabled) {
          await p.openSettings()
          this.$message.warning('请在系统设置里打开蓝牙，然后回来重试')
        } else if (!st.permission) {
          this.$message.error('蓝牙权限被拒绝，请在系统设置里允许')
        }
      } catch (e) {
        this.$message.error(`蓝牙开启失败：${e.message || e}`)
      } finally {
        this.sppBusy = false
      }
    },

    async openSppPicker() {
      if (this.sppConnected) {
        await this.disconnectSpp()
        return
      }
      await this.refreshPaired()
      this.sppPickerOpen = true
    },

    async refreshPaired() {
      const p = await this.getSpp()
      if (!p) return
      try {
        const r = await p.listPaired()
        this.pairedDevices = (r && r.devices) || []
        this.pushLog('SPP', `已配对设备 ${this.pairedDevices.length} 台`, 'info')
      } catch (e) {
        this.$message.error(`读取已配对设备失败：${e.message || e}`)
      }
    },

    async connectSpp(address, name) {
      const p = await this.getSpp()
      if (!p) return
      this.sppBusy = true
      try {
        await p.connect({ address })
        this.sppPickerOpen = false
        this.pushLog('SPP', `正在连接 ${name} (${address})`, 'info')
        await p.send({ cmd: '?' }) // 原厂固件不会应答，v2 固件会立刻回一帧
      } catch (e) {
        this.$message.error(`连接失败：${e.message || e}`)
        this.pushLog('ERR', String(e.message || e), 'err')
      } finally {
        this.sppBusy = false
      }
    },

    async disconnectSpp(silent) {
      const p = this.sppPlugin || await this.getSpp()
      if (!p) return
      try { await p.disconnect() } catch (e) { /* 已断开就忽略 */ }
      this.sppConnected = false
      this.sppName = ''
      if (!silent) this.pushLog('SPP', '手动断开', 'info')
    },

    pushLog(dir, text, kind = 'info') {
      const d = new Date()
      const pad = (n) => String(n).padStart(2, '0')
      this.logs.unshift({
        time: `${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`,
        dir,
        text,
        kind
      })
      if (this.logs.length > 300) this.logs.length = 300
    },

    /* ══════════ 通道 A：本地 BLE ══════════ */
    async connectBle() {
      if (!this.btSupported) return
      this.bleBusy = true
      try {
        const device = await navigator.bluetooth.requestDevice({
          filters: [{ namePrefix: 'AGRI-' }],
          optionalServices: [NUS_SERVICE_UUID]
        })
        this.bleDevice = device
        this.bleDeviceName = device.name || '(未命名)'
        device.addEventListener('gattserverdisconnected', this.onBleDisconnect)

        const server = await device.gatt.connect()
        const service = await server.getPrimaryService(NUS_SERVICE_UUID)

        const tx = await service.getCharacteristic(NUS_TX) // notify
        await tx.startNotifications()
        tx.addEventListener('characteristicvaluechanged', this.onBleNotify)

        this.bleTxChar = await service.getCharacteristic(NUS_RX) // write
        this.bleConnected = true
        this.channel = 'ble'
        this.pushLog('BLE', `已连接 ${this.bleDeviceName}`, 'ok')

        await this.send('?') // 立刻要一帧
      } catch (e) {
        if (e && e.name === 'NotFoundError') {
          this.$message.warning('没有选择设备')
        } else {
          this.$message.error(`蓝牙连接失败：${e.message || e}`)
          this.pushLog('ERR', String(e.message || e), 'err')
        }
      } finally {
        this.bleBusy = false
      }
    },

    onBleDisconnect() {
      this.bleConnected = false
      this.bleTxChar = null
      this.pushLog('BLE', '连接已断开', 'err')
      this.$message.warning('蓝牙已断开')
    },

    disconnectBle(silent) {
      try {
        if (this.bleDevice && this.bleDevice.gatt.connected) this.bleDevice.gatt.disconnect()
      } catch (e) { /* 已断开就忽略 */ }
      this.bleConnected = false
      this.bleTxChar = null
      if (!silent) this.pushLog('BLE', '手动断开', 'info')
    },

    onBleNotify(event) {
      const dv = event.target.value
      let text = ''
      try {
        /* 板端 v1 中文帧是 GB2312，按 UTF-8 解会得到 �。先试 UTF-8，
           出现替换字符再退回 gbk —— 这是实测踩过的坑。 */
        text = new TextDecoder('utf-8', { fatal: false }).decode(dv)
        if (text.includes('\uFFFD')) {
          text = new TextDecoder('gbk').decode(dv)
        }
      } catch (e) {
        text = new TextDecoder('gbk').decode(dv)
      }
      text.split(/\r?\n/).filter(Boolean).forEach((line) => this.handleLine(line))
    },

    /* ══════════ 帧解析：同时吃 v2 的 S 帧和 v1 的中文帧 ══════════ */
    handleLine(line) {
      this.pushLog('←', line, line.startsWith('E,') ? 'err' : 'in')

      if (line.indexOf('S,') === 0) {
        const parts = line.split(',')
        if (parts.length >= 14) {
          const v = {}
          S_FIELDS.forEach((k, i) => { v[k] = parseInt(parts[i + 1], 10) })
          this.applyState(v)
          this.recordSeries(v)
        }
        return
      }

      if (line.indexOf('OK,') === 0) {
        this.pushLog('OK', line, 'ok')
        if (line.indexOf('MODE') > -1) this.send('?')
        return
      }

      if (line.indexOf('E,') === 0) {
        this.$message.warning(`板端返回错误 ${line.slice(2)}`)
        return
      }

      /* v1 中文帧兜底：原厂固件也能在这里正常显示 */
      const lux = line.match(/光照[：:]\s*(\d+)/)
      const tmp = line.match(/温度[：:]\s*(-?\d+)/)
      const hum = line.match(/湿度[：:]\s*(\d+)/)
      if (lux || tmp || hum) {
        const v = { ...this.state }
        if (lux) v.lux = +lux[1]
        if (tmp) v.soil_temp = +tmp[1]
        if (hum) v.soil_humi = +hum[1]
        this.applyState(v)
        this.recordSeries(v)
      }
    },

    applyState(v) {
      Object.keys(v).forEach((k) => {
        if (v[k] !== undefined && !Number.isNaN(v[k])) this.state[k] = v[k]
      })
      /* 阈值以板子为准，但用户正在编辑输入框时不要抢输入值 */
      if (v.th_lux != null) this.thresholdDraft.lux = v.th_lux
      if (v.th_temp_up != null) this.thresholdDraft.tup = v.th_temp_up
      if (v.th_temp_lo != null) this.thresholdDraft.tlo = v.th_temp_lo
      if (v.th_humi != null) this.thresholdDraft.humi = v.th_humi
      if (v.mode != null) this.workMode = String(v.mode === 2 ? 2 : 1)
    },

    recordSeries(v) {
      const d = new Date()
      const pad = (n) => String(n).padStart(2, '0')
      const t = `${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`
      const push = (arr, val, cap = 120) => {
        if (val == null) return
        arr.push(val)
        if (arr.length > cap) arr.shift()
      }
      push(this.series.time, t)
      push(this.series.temp, v.soil_temp)
      push(this.series.humi, v.soil_humi)
      push(this.series.lux, v.lux)
      this.updateChart()
    },

    /* ══════════ 通道 B：远程网关 ══════════ */
    /* 字段归一：云端 Flask 版返回驼峰（deviceId），Java 稳定版早期返回数据库列名
       （device_id）。两种都兜住，否则换一台机器就"设备下拉框空白但不报错"，
       这种静默失败最难查。 */
    normalizeDevice(d) {
      if (!d || typeof d !== 'object') return null
      const id = d.deviceId || d.device_id
      if (!id) return null
      return {
        deviceId: id,
        deviceName: d.deviceName || d.device_name || id,
        plotCode: d.plotCode || d.plot_code || null,
        transport: d.transport || null,
        online: d.online === true,
        lastSeenAgo: d.lastSeenAgo != null ? d.lastSeenAgo : null
      }
    },

    async refreshDevices() {
      try {
        const res = await request.get('/ble-field/devices')
        const raw = res.data && res.data.data ? res.data.data : (res.data || [])
        this.devices = (Array.isArray(raw) ? raw : []).map(this.normalizeDevice).filter(Boolean)
        if (!this.selectedDevice && this.devices.length) {
          this.selectedDevice = this.devices[0].deviceId
          await this.loadRemote()
        }
      } catch (e) {
        /* 后端没起时不要弹一堆错，界面上「暂无设备」已经说明问题 */
        this.devices = []
      }
    },

    async loadRemote() {
      await this.pollRemote()
      await this.loadHistory()
    },

    async pollRemote() {
      try {
        const q = this.selectedDevice ? `?deviceId=${encodeURIComponent(this.selectedDevice)}` : ''
        const res = await request.get(`/ble-field/status${q}`)
        const d = res.data && res.data.data ? res.data.data : res.data
        if (!d || !d.linked) {
          this.remoteOnline = false
          return
        }
        this.remoteOnline = !!d.online
        if (d.deviceId && !this.selectedDevice) this.selectedDevice = d.deviceId
        const l = d.latest
        if (l) {
          this.applyState({
            lux: l.lux, soil_temp: l.temperature, soil_humi: l.humidity,
            mode: l.mode, led: l.led, fan: l.fan, pump: l.pump, jdq: l.jdq, beep: l.beep,
            th_lux: l.thLux, th_temp_up: l.thTempUp, th_temp_lo: l.thTempLo, th_humi: l.thHumi
          })
        }
      } catch (e) {
        this.remoteOnline = false
      }
    },

    async loadHistory() {
      if (!this.selectedDevice) return
      try {
        const res = await request.get(`/ble-field/history?deviceId=${encodeURIComponent(this.selectedDevice)}&limit=120`)
        const list = res.data && res.data.data ? res.data.data : (res.data || [])
        if (!Array.isArray(list) || !list.length) return
        this.series = {
          time: list.map((r) => (r.readAt || '').slice(11, 19)),
          temp: list.map((r) => r.temperature),
          humi: list.map((r) => r.humidity),
          lux: list.map((r) => r.lux)
        }
        this.updateChart()
      } catch (e) { /* 忽略，曲线上保留当前数据 */ }
    },

    /* ══════════ 下发命令：两条通道走不同路径 ══════════ */
    async send(cmd) {
      /* 通道 0：SPP 直写 BT04A（只有烧了 v2 固件才解析命令） */
      if (this.sppConnected) {
        const p = this.sppPlugin || await this.getSpp()
        if (!p) return
        try {
          await p.send({ cmd })
          this.pushLog('→', `${cmd} (BT04A SPP)`, 'out')
          if (!this.sppCommandWarned) {
            this.sppCommandWarned = true
            this.$message.info('原厂固件不解析下行命令；要能控制必须烧 firmware/stm32_v2')
          }
        } catch (e) {
          this.pushLog('ERR', `SPP 写入失败 ${e.message || e}`, 'err')
          this.$message.error('命令发送失败')
        }
        return
      }

      if (this.channel === 'ble' && this.bleConnected && this.bleTxChar) {
        try {
          const enc = new TextEncoder().encode(cmd.endsWith('\n') ? cmd : cmd + '\n')
          await this.bleTxChar.writeValue(enc)
          this.pushLog('→', cmd, 'out')
        } catch (e) {
          this.pushLog('ERR', `写入失败 ${e.message || e}`, 'err')
          this.$message.error('命令发送失败')
        }
        return
      }

      if (this.selectedDevice) {
        try {
          const res = await request.post('/ble-field/command', { deviceId: this.selectedDevice, cmd })
          const okFlag = res.data && String(res.data.code) === '200'
          this.pushLog('→', `${cmd} (排队${okFlag ? '成功' : '失败'})`, okFlag ? 'out' : 'err')
          if (!okFlag) this.$message.error((res.data && res.data.msg) || '命令入队失败')
          else this.$message.success('已入队，网关 2 秒内取走')
        } catch (e) {
          this.pushLog('ERR', String(e.message || e), 'err')
          this.$message.error('后端不通，命令没发出去')
        }
        return
      }

      this.$message.warning('两条通道都没连上')
    },

    setMode(val) {
      this.send(val === '2' ? 'M' : 'A')
    },

    /* ══════════ 曲线 ══════════ */
    initChart() {
      this.$nextTick(() => {
        const el = this.$refs.chartEl
        if (!el) return
        this.chart = echarts.init(el)
        this.updateChart()
        window.addEventListener('resize', this.onResize)
      })
    },

    onResize() { if (this.chart) this.chart.resize() },

    clearChart() {
      this.series = { time: [], temp: [], humi: [], lux: [] }
      this.updateChart()
    },

    updateChart() {
      if (!this.chart) return
      this.chart.setOption({
        grid: { left: 48, right: 48, top: 40, bottom: 32 },
        tooltip: { trigger: 'axis' },
        legend: { data: ['土温 ℃', '土湿 %', '光照 lux'], top: 6, textStyle: { fontSize: 12 } },
        xAxis: {
          type: 'category',
          data: this.series.time,
          axisLabel: { fontSize: 11, color: '#909399' },
          axisLine: { lineStyle: { color: '#dcdfe6' } }
        },
        yAxis: [
          { type: 'value', name: '℃ / %', nameTextStyle: { fontSize: 11 }, splitLine: { lineStyle: { color: '#f0f2f5' } } },
          { type: 'value', name: 'lux', nameTextStyle: { fontSize: 11 }, splitLine: { show: false } }
        ],
        series: [
          { name: '土温 ℃', type: 'line', smooth: true, showSymbol: false, data: this.series.temp, itemStyle: { color: '#f56c6c' }, areaStyle: { opacity: 0.08 } },
          { name: '土湿 %', type: 'line', smooth: true, showSymbol: false, data: this.series.humi, itemStyle: { color: '#409eff' }, areaStyle: { opacity: 0.08 } },
          { name: '光照 lux', type: 'line', smooth: true, showSymbol: false, yAxisIndex: 1, data: this.series.lux, itemStyle: { color: '#e6a23c' } }
        ]
      }, true)
    }
  }
}
</script>

<style scoped>
.gh-page {
  padding: 18px 22px 40px;
  background: #f5f7fa;
  min-height: 100%;
  font-family: -apple-system, BlinkMacSystemFont, 'PingFang SC', 'Microsoft YaHei', sans-serif;
}

/* 顶部 */
.gh-hero {
  display: flex; justify-content: space-between; align-items: center;
  background: linear-gradient(120deg, #0f4c3a 0%, #17694e 55%, #1f8a63 100%);
  border-radius: 14px; padding: 18px 22px; color: #fff;
  box-shadow: 0 6px 22px rgba(15, 76, 58, .22);
}
.gh-hero-left { display: flex; align-items: center; gap: 14px; }
.gh-ico {
  width: 44px; height: 44px; border-radius: 12px; display: grid; place-items: center;
  font-size: 24px; background: rgba(255, 255, 255, .14);
}
.gh-hero h1 { margin: 0; font-size: 19px; font-weight: 600; letter-spacing: .5px; }
.gh-hero p { margin: 4px 0 0; font-size: 12.5px; opacity: .82; }
.gh-hero-right { display: flex; gap: 10px; }
.chip {
  display: inline-flex; align-items: center; gap: 7px;
  padding: 7px 13px; border-radius: 20px; font-size: 12.5px;
  background: rgba(255, 255, 255, .13);
}
.chip i { width: 7px; height: 7px; border-radius: 50%; background: #ffb4b4; }
.chip.on { background: rgba(255, 255, 255, .22); }
.chip.on i { background: #4ade80; box-shadow: 0 0 8px #4ade80; }

.gh-alert { margin-top: 14px; border-radius: 10px; }
.gh-alert-body { font-size: 12.5px; line-height: 1.75; }
.gh-alert-body code {
  background: rgba(0, 0, 0, .06); padding: 1px 5px; border-radius: 4px;
  font-family: Consolas, Monaco, monospace; font-size: 12px;
}

/* 通道卡 */
.gh-channels {
  display: grid; grid-template-columns: repeat(3, 1fr); gap: 14px; margin-top: 14px;
}
.gh-card {
  background: #fff; border-radius: 12px; padding: 16px 18px;
  box-shadow: 0 2px 10px rgba(0, 0, 0, .05);
}
.ch { cursor: pointer; border: 1.5px solid transparent; transition: all .18s; }
.ch:hover { box-shadow: 0 4px 16px rgba(0, 0, 0, .08); }
.ch.active { border-color: #1f8a63; box-shadow: 0 4px 18px rgba(31, 138, 99, .16); }
.ch-top { display: flex; justify-content: space-between; align-items: center; }
.ch-ico { font-size: 22px; }
.ch-tag {
  font-size: 11px; padding: 2px 8px; border-radius: 10px;
  background: #f0f2f5; color: #909399; letter-spacing: .5px;
}
.ch-tag.live { background: #e8f7ef; color: #1f8a63; font-weight: 600; }
.ch h3 { margin: 10px 0 6px; font-size: 14.5px; color: #303133; }
.ch p { margin: 0 0 12px; font-size: 12.5px; color: #909399; line-height: 1.62; min-height: 40px; }
.ch-btn { width: 100%; }
.ch-meta { margin-top: 8px; font-size: 12px; color: #a8abb2; display: flex; justify-content: space-between; align-items: center; }

.tip { background: #fcfdff; border: 1px dashed #d9ecff; }
.tip h3 { margin: 0 0 8px; font-size: 13.5px; color: #303133; }
.tip-list { margin: 0; padding-left: 16px; font-size: 12px; color: #606266; line-height: 1.9; }
.tip-list code {
  background: #f4f6f8; padding: 1px 5px; border-radius: 4px;
  font-family: Consolas, Monaco, monospace; font-size: 11.5px;
}
.tip-foot { margin-top: 8px; font-size: 11.5px; color: #b1b3b8; }

/* 指标 */
.gh-metrics { display: grid; grid-template-columns: repeat(4, 1fr); gap: 14px; margin-top: 14px; }
.gm { background: #fff; border-radius: 12px; padding: 14px 16px; box-shadow: 0 2px 10px rgba(0, 0, 0, .05); }
.gm-head { font-size: 12.5px; color: #909399; display: flex; align-items: center; gap: 6px; }
.gm-val { font-size: 27px; font-weight: 600; color: #303133; margin: 6px 0 8px; line-height: 1; }
.gm-val small { font-size: 12.5px; font-weight: 400; color: #a8abb2; margin-left: 2px; }
.gm-bar { height: 4px; border-radius: 3px; background: #f0f2f5; overflow: hidden; }
.gm-bar i { display: block; height: 100%; border-radius: 3px; transition: width .4s; }
.gm-note { margin-top: 7px; font-size: 11.5px; color: #b1b3b8; line-height: 1.5; }

/* 卡片头 */
.card-head { display: flex; justify-content: space-between; align-items: center; margin-bottom: 14px; }
.card-head h3 { margin: 0; font-size: 14.5px; color: #303133; }
.head-right { display: flex; align-items: center; gap: 10px; }
.mode-hint { font-size: 12px; color: #a8abb2; }
.gh-card:not(.ch):not(.tip) { margin-top: 14px; }

/* 执行器 */
.act-grid { display: grid; grid-template-columns: repeat(5, 1fr); gap: 12px; }
.act {
  border: 1.5px solid #ebeef5; border-radius: 10px; padding: 12px;
  transition: all .18s; position: relative; background: #fcfcfd;
}
.act.on { border-color: #67c23a; background: #f0f9eb; }
.act-top { display: flex; align-items: center; gap: 7px; }
.act-ico { font-size: 17px; }
.act-name { font-size: 13px; color: #303133; font-weight: 500; }
.act-state { margin: 8px 0 10px; font-size: 12px; color: #909399; }
.act.on .act-state { color: #529b2e; font-weight: 600; }
.act-btns { display: flex; gap: 6px; }
.act-btns .el-button { flex: 1; }
.act-pin {
  position: absolute; right: 10px; top: 11px; font-size: 10.5px; color: #c0c4cc;
  font-family: Consolas, Monaco, monospace;
}

/* 阈值 */
.th-grid { display: grid; grid-template-columns: repeat(2, 1fr); gap: 14px 22px; }
.th { display: flex; align-items: center; gap: 10px; }
.th label { width: 66px; font-size: 12.5px; color: #606266; }
.th .el-input-number { width: 120px; }
.th-now { font-size: 11.5px; color: #a8abb2; }

/* 曲线 */
.gh-chart { height: 260px; width: 100%; }

/* 日志 */
.gh-logs {
  max-height: 300px; overflow-y: auto; background: #1e2128; border-radius: 8px;
  padding: 10px 12px; font-family: Consolas, Monaco, 'Courier New', monospace;
}
.log { display: flex; gap: 10px; font-size: 12px; line-height: 1.9; color: #c9d1d9; }
.log .t { color: #6e7681; flex: 0 0 58px; }
.log .dir { flex: 0 0 26px; color: #58a6ff; }
.log .txt { word-break: break-all; }
.log.ok .txt { color: #7ee787; }
.log.out .txt { color: #ffd33d; }
.log.err .txt { color: #ff7b72; }
.log.in .dir { color: #79c0ff; }

.gh-empty {
  margin-top: 12px; padding: 22px; text-align: center;
  font-size: 12.5px; color: #b1b3b8; background: #fafbfc;
  border-radius: 8px; border: 1px dashed #e4e7ed;
}
.gh-empty.small { padding: 14px; margin-top: 10px; }

/* 经典蓝牙设备列表 */
.spp-dev {
  display: flex; align-items: center; gap: 10px; padding: 10px 4px;
  border-bottom: 1px solid #ebeef5;
}
.spp-dev:last-child { border-bottom: 0; }
.spp-dev > div:first-child { flex: 1; display: flex; flex-direction: column; gap: 2px; }
.spp-dev small { color: #909399; font-size: 11px; }

@media (max-width: 1100px) {
  .gh-channels { grid-template-columns: 1fr; }
  .gh-metrics { grid-template-columns: repeat(2, 1fr); }
  .act-grid { grid-template-columns: repeat(2, 1fr); }
  .th-grid { grid-template-columns: 1fr; }
}
</style>
