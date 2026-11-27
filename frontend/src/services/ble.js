/**
 * 蓝牙（BLE）能力封装
 *
 * 设计原则：
 * 1. 插件用动态 import——网页版不装壳时不能让整个应用因为缺插件而崩掉；
 * 2. 所有失败都转成「可读的中文提示」，页面层不需要判断平台差异；
 * 3. 传感器读数优先走蓝牙标准环境感知服务（ESS），
 *    非标模块保留原始字节，方便现场按厂商协议对表。
 */
import { IS_NATIVE_APP } from '@/utils/request'

const PLUGIN_NAME = '@capacitor-community/bluetooth-le'

// 蓝牙 SIG 标准 UUID（所有合规传感器都长这样，只是后面的 12 位固定）
const UUID = {
  ESS_SERVICE: '0000181a-0000-1000-8000-00805f9b34fb',
  TEMPERATURE: '00002a6e-0000-1000-8000-00805f9b34fb',
  HUMIDITY: '00002a6f-0000-1000-8000-00805f9b34fb',
  PRESSURE: '00002a6d-0000-1000-8000-00805f9b34fb',
  BATTERY_SERVICE: '0000180f-0000-1000-8000-00805f9b34fb',
  BATTERY_LEVEL: '00002a19-0000-1000-8000-00805f9b34fb'
}

let pluginModule = null
let initialized = false
let scanning = false

async function loadPlugin() {
  if (pluginModule) return pluginModule
  try {
    pluginModule = await import(/* @vite-ignore */ PLUGIN_NAME)
    return pluginModule
  } catch (e) {
    throw new Error('当前环境没有蓝牙插件。请用打包后的 App 打开，网页版无法调用蓝牙。')
  }
}

function toUint8(dataView) {
  if (!dataView) return new Uint8Array(0)
  if (dataView instanceof Uint8Array) return dataView
  if (dataView instanceof DataView) {
    return new Uint8Array(dataView.buffer, dataView.byteOffset, dataView.byteLength)
  }
  if (Array.isArray(dataView)) return new Uint8Array(dataView)
  return new Uint8Array(0)
}

function toHex(bytes) {
  return Array.from(bytes)
    .map(b => b.toString(16).padStart(2, '0'))
    .join(' ')
}

/** 当前设备是否可能支持蓝牙（用于页面提前给提示，不保证一定可用） */
export function isBlePlatform() {
  return IS_NATIVE_APP
}

/**
 * 初始化蓝牙栈。必须在扫描/连接前调用一次。
 * androidNeverForLocation=true 表示不把蓝牙用于定位，可少申请定位权限；
 * 但部分老机型（Android 11 及以下）扫描仍然强制要定位权限，所以默认 false 更稳。
 */
export async function initBle() {
  if (initialized) return true
  const { BleClient } = await loadPlugin()
  await BleClient.initialize({ androidNeverForLocation: false })
  initialized = true
  return true
}

/**
 * 扫描周边 BLE 设备。
 * @param {(device) => void} onDevice 每发现一个设备回调一次（已去重，同设备刷新 RSSI）
 * @param {(err) => void} onError
 * @param {number} durationMs 扫描时长，到点自动停
 * @returns {Promise<Array>} 扫描结束后的完整设备列表
 */
export async function scanDevices({ onDevice, onError, durationMs = 12000 } = {}) {
  if (scanning) {
    throw new Error('正在扫描中，请稍候')
  }
  await initBle()
  const { BleClient } = await loadPlugin()

  const found = new Map()
  scanning = true

  try {
    await BleClient.requestLEScan(
      {
        // 空 services 表示扫全部；某些机型扫全部会漏包，可改成只扫已知服务
        services: [],
        allowDuplicates: true
      },
      result => {
        const device = result.device || {}
        const id = device.deviceId
        if (!id) return

        const beacon = parseIBeacon(result.manufacturerData)
        const item = {
          deviceId: id,
          name: device.name || result.localName || beacon?.name || '未命名设备',
          rssi: typeof result.rssi === 'number' ? result.rssi : null,
          uuids: device.uuids || [],
          beacon,
          lastSeen: Date.now()
        }
        found.set(id, item)
        if (typeof onDevice === 'function') {
          try {
            onDevice(item)
          } catch (e) {
            // 回调里的异常不能打断扫描
          }
        }
      }
    )

    await new Promise(resolve => setTimeout(resolve, durationMs))
    await BleClient.stopLEScan()
    scanning = false
    return Array.from(found.values()).sort((a, b) => (b.rssi ?? -999) - (a.rssi ?? -999))
  } catch (err) {
    scanning = false
    try {
      await BleClient.stopLEScan()
    } catch (e) {
      // ignore
    }
    const msg = normalizeBleError(err)
    if (typeof onError === 'function') onError(msg)
    throw new Error(msg)
  }
}

export async function stopScan() {
  if (!scanning) return
  const { BleClient } = await loadPlugin()
  try {
    await BleClient.stopLEScan()
  } finally {
    scanning = false
  }
}

export function isScanning() {
  return scanning
}

export async function connectDevice(deviceId, { timeoutMs = 12000 } = {}) {
  await initBle()
  const { BleClient } = await loadPlugin()
  try {
    await BleClient.connect(deviceId, () => {
      // 断开回调：页面通过轮询/事件感知，这里只标记状态
    }, { timeout: timeoutMs })
    return true
  } catch (err) {
    throw new Error(normalizeBleError(err))
  }
}

export async function disconnectDevice(deviceId) {
  const { BleClient } = await loadPlugin().catch(() => ({}))
  if (!BleClient) return
  try {
    await BleClient.disconnect(deviceId)
  } catch (e) {
    // 已断开时不算错误
  }
}

/**
 * 枚举设备上可用的服务和特征值。
 * 现场遇到非标传感器时，靠这个列表才能知道该读哪个 UUID。
 */
export async function listServices(deviceId) {
  const { BleClient } = await loadPlugin()
  const services = await BleClient.getServices(deviceId)
  return (services || []).map(s => ({
    uuid: s.uuid,
    characteristics: (s.characteristics || []).map(c => ({
      uuid: c.uuid,
      properties: c.properties || {}
    }))
  }))
}

/**
 * 读一次环境数据（温度 / 湿度 / 气压 / 电量）。
 * 缺哪个特征值就跳过哪个，不会因为传感器只测温湿度而整体失败。
 */
export async function readEnvironment(deviceId) {
  const { BleClient } = await loadPlugin()
  const out = {
    temperature: null,
    humidity: null,
    pressure: null,
    battery: null,
    raw: {},
    readAt: Date.now()
  }

  const services = await BleClient.getServices(deviceId)
  const flat = new Map()
  ;(services || []).forEach(s => {
    ;(s.characteristics || []).forEach(c => {
      flat.set(String(c.uuid).toLowerCase(), { service: s.uuid, characteristic: c.uuid })
    })
  })

  async function tryRead(uuid, parser) {
    const hit = flat.get(uuid.toLowerCase())
    if (!hit) return null
    try {
      const dv = await BleClient.read(deviceId, hit.service, hit.characteristic)
      const bytes = toUint8(dv)
      out.raw[uuid] = toHex(bytes)
      return parser(bytes, dv)
    } catch (e) {
      return null
    }
  }

  out.temperature = await tryRead(UUID.TEMPERATURE, (bytes, dv) => {
    // sint16，单位 0.01 ℃
    if (!dv || dv.byteLength < 2) return null
    return Math.round(dv.getInt16(0, true)) / 100
  })

  out.humidity = await tryRead(UUID.HUMIDITY, (bytes, dv) => {
    // uint16，单位 0.01 %RH
    if (!dv || dv.byteLength < 2) return null
    return Math.round(dv.getUint16(0, true)) / 100
  })

  out.pressure = await tryRead(UUID.PRESSURE, (bytes, dv) => {
    // uint32，单位 0.1 Pa → 转 hPa
    if (!dv || dv.byteLength < 4) return null
    return Math.round((dv.getUint32(0, true) / 10 / 100) * 10) / 10
  })

  out.battery = await tryRead(UUID.BATTERY_LEVEL, (bytes, dv) => {
    if (!dv || dv.byteLength < 1) return null
    return dv.getUint8(0)
  })

  return out
}

/**
 * 订阅环境数据通知，传感器主动推送时实时刷新。
 * @returns {Promise<Function>} 取消订阅的函数
 */
export async function subscribeEnvironment(deviceId, onSample) {
  const { BleClient } = await loadPlugin()
  const services = await BleClient.getServices(deviceId)
  const flat = new Map()
  ;(services || []).forEach(s => {
    ;(s.characteristics || []).forEach(c => {
      flat.set(String(c.uuid).toLowerCase(), { service: s.uuid, characteristic: c.uuid })
    })
  })

  const unsubscribers = []
  const current = { temperature: null, humidity: null, pressure: null, battery: null }

  const bind = (uuid, parser, key) => {
    const hit = flat.get(uuid.toLowerCase())
    if (!hit) return
    BleClient.startNotifications(
      deviceId,
      hit.service,
      hit.characteristic,
      dv => {
        const bytes = toUint8(dv)
        const value = parser(bytes, dv)
        if (value === null) return
        current[key] = value
        onSample({ ...current, raw: toHex(bytes), readAt: Date.now() })
      }
    ).then(() => {
      unsubscribers.push(() =>
        BleClient.stopNotifications(deviceId, hit.service, hit.characteristic).catch(() => {})
      )
    }).catch(() => {})
  }

  bind(UUID.TEMPERATURE, (b, dv) => (dv && dv.byteLength >= 2 ? dv.getInt16(0, true) / 100 : null), 'temperature')
  bind(UUID.HUMIDITY, (b, dv) => (dv && dv.byteLength >= 2 ? dv.getUint16(0, true) / 100 : null), 'humidity')
  bind(UUID.PRESSURE, (b, dv) => (dv && dv.byteLength >= 4 ? dv.getUint32(0, true) / 1000 : null), 'pressure')

  return async () => {
    for (const fn of unsubscribers) {
      await fn()
    }
  }
}

/**
 * 解析 iBeacon 广播帧（Apple 公司 ID 0x004C）。
 * 帧结构：02 15 | UUID(16) | major(2, 大端) | minor(2, 大端) | txPower(1, 有符号)
 */
export function parseIBeacon(manufacturerData) {
  if (!manufacturerData) return null

  let bytes = null
  const keys = Object.keys(manufacturerData)
  // 不同平台给的 key 可能是 "76"（0x004C 十进制）或 "0x004c"
  const appleKey = keys.find(k => {
    const n = k.toLowerCase().replace(/^0x/, '')
    return n === '76' || n === '4c' || n === '004c'
  })
  if (appleKey) {
    bytes = toUint8(manufacturerData[appleKey])
  } else {
    // 拿不到公司 ID 时，退化成在所有厂商数据里找 02 15 前缀
    for (const k of keys) {
      const b = toUint8(manufacturerData[k])
      if (b.length >= 23 && b[0] === 0x02 && b[1] === 0x15) {
        bytes = b
        break
      }
    }
  }
  if (!bytes || bytes.length < 23) return null

  // 若首字节不是 02 15，尝试在数据里定位（有的平台会带上额外前缀）
  let offset = 0
  if (!(bytes[0] === 0x02 && bytes[1] === 0x15)) {
    const idx = findSeq(bytes, [0x02, 0x15])
    if (idx < 0) return null
    offset = idx
  }
  if (bytes.length < offset + 23) return null

  const uuidBytes = bytes.slice(offset + 2, offset + 18)
  const hex = Array.from(uuidBytes).map(b => b.toString(16).padStart(2, '0')).join('')
  const uuid = [
    hex.slice(0, 8),
    hex.slice(8, 12),
    hex.slice(12, 16),
    hex.slice(16, 20),
    hex.slice(20, 32)
  ].join('-')

  const major = (bytes[offset + 18] << 8) | bytes[offset + 19]
  const minor = (bytes[offset + 20] << 8) | bytes[offset + 21]
  let txPower = bytes[offset + 22]
  if (txPower > 127) txPower -= 256

  return { uuid, major, minor, txPower }
}

function findSeq(bytes, seq) {
  for (let i = 0; i <= bytes.length - seq.length; i++) {
    let ok = true
    for (let j = 0; j < seq.length; j++) {
      if (bytes[i + j] !== seq[j]) {
        ok = false
        break
      }
    }
    if (ok) return i
  }
  return -1
}

/**
 * RSSI 粗估距离（米）。n 取 2.0 为室内典型值，只能当「很近/中等/很远」用，
 * 不要当精确测距——2.4G 受人体和作物遮挡影响极大。
 */
export function rssiToDistance(rssi, txPower = -59, n = 2.0) {
  if (typeof rssi !== 'number') return null
  const d = Math.pow(10, (txPower - rssi) / (10 * n))
  return Math.round(d * 10) / 10
}

/** 信号分档，用于巡检判定「是否已经在目标棚内」 */
export function rssiLevel(rssi) {
  if (typeof rssi !== 'number') return { level: 'unknown', label: '未知', color: '#888780' }
  if (rssi >= -60) return { level: 'near', label: '很近（1 米内）', color: '#1D9E75' }
  if (rssi >= -75) return { level: 'mid', label: '中等（3 米内）', color: '#BA7517' }
  return { level: 'far', label: '较远（5 米外）', color: '#A32D2D' }
}

/** 把插件抛出的原始异常翻译成现场人员能看懂的话 */
export function normalizeBleError(err) {
  const raw = (err && (err.message || err.errorMessage || String(err))) || ''
  const s = raw.toLowerCase()

  if (s.includes('not initialized')) return '蓝牙还没初始化，请重新进入页面'
  if (s.includes('permission') || s.includes('denied') || s.includes('unauthorized')) {
    return '蓝牙权限被拒绝。请到系统设置里打开本应用的「附近的设备」和「定位」权限'
  }
  if (s.includes('location')) return '扫描需要定位权限，请到系统设置里允许本应用使用定位'
  if (s.includes('bluetooth off') || s.includes('disabled') || s.includes('not enabled')) {
    return '手机蓝牙没有打开，请先打开蓝牙再试'
  }
  if (s.includes('not found') || s.includes('no device')) return '没有找到该设备，可能已关机或超出范围'
  if (s.includes('timeout') || s.includes('timed out')) return '连接超时，请靠近设备后重试'
  if (s.includes('gatt') || s.includes('133')) return '连接被设备拒绝（GATT 133），请关掉手机蓝牙再重开，然后重试'
  if (s.includes('already')) return '设备已连接，无需重复连接'
  if (raw) return raw
  return '蓝牙操作失败，请重试'
}

export { UUID as BLE_UUID }
