<template>
  <div class="sl-page">
    <div class="sl-hero">
      <div class="sl-hero-main">
        <h2 class="sl-title">卫星实景 · 最近过境 <span class="sl-tag">0.27 m 级 + CNN 超分重建</span></h2>
        <p class="sl-sub">
          以 {{ doc.campus?.name || '广州现代信息工程职业技术学院' }} 为原点，检索最近一次 Sentinel-2 过境，
          抓取 Esri 0.27–0.55 m 高清影像放大到能分辨畦垄与果树行距；细节用 CNN 超分重建（全图 FSRCNN、精品区 EDSR），不是插值放大。
        </p>
        <div class="sl-meta">
          <span v-if="latestPass">最近过境：{{ latestPass.datetime }} · {{ latestPass.platform }} · 云量 {{ latestPass.cloudCover }}%</span>
          <span v-if="latestPass">距今 {{ Math.round(latestPass.ageDays) }} 天（重访 5 天）</span>
          <span>生成：{{ doc.generatedAt || '—' }}</span>
          <span>影像：Esri World Imagery / Sentinel-2 L2A</span>
        </div>
      </div>
      <div class="sl-hero-side">
        <el-button size="small" type="primary" @click="reload">刷新</el-button>
        <el-button size="small" @click="noteVisible = true">数据说明</el-button>
      </div>
    </div>

    <div class="sl-kpis">
      <div class="sl-kpi"><div class="n">{{ samples.length }}</div><div class="l">实测样点</div></div>
      <div class="sl-kpi"><div class="n">{{ bestRes }}<small>m</small></div><div class="l">最高原始分辨率</div></div>
      <div class="sl-kpi"><div class="n">{{ srGain }}<small>×</small></div><div class="l">超分清晰度增益</div></div>
      <div class="sl-kpi"><div class="n">{{ nearestKm }}<small>km</small></div><div class="l">最近农地距校园</div></div>
      <div class="sl-kpi"><div class="n">30<small>km</small></div><div class="l">同源瓦片覆盖圈</div></div>
    </div>

    <div class="sl-body">
      <div class="sl-map-wrap">
        <div class="sl-basemaps">
          <button v-for="b in doc.basemaps || []" :key="b.id"
                  :class="['sl-bm', { on: baseId === b.id }]" @click="switchBase(b)">
            {{ b.name }}
          </button>
        </div>
        <div ref="mapEl" class="sl-map"></div>
        <div class="sl-map-foot">
          <span>{{ currentBase?.attribution }}</span>
          <span>z={{ mapZoom }} · 约 {{ mapRes }} m/px</span>
        </div>
      </div>

      <div class="sl-list">
        <div v-for="s in samples" :key="s.id"
             :class="['sl-card', { on: activeId === s.id }]" @click="focusSample(s)">
          <div class="sl-card-thumb">
            <img :src="res(s.enhance?.url || s.imagery?.url)" :alt="s.title" loading="lazy"/>
            <span class="sl-badge">{{ s.imagery?.mPerPx }} m/px</span>
          </div>
          <div class="sl-card-info">
            <div class="sl-card-title">{{ s.title }}</div>
            <div class="sl-card-crop">{{ s.crop }}</div>
            <div class="sl-card-row">
              <span>{{ s.lat.toFixed(4) }}, {{ s.lon.toFixed(4) }}</span>
              <span class="sl-dist">{{ s.distanceKm }} km</span>
            </div>
            <div class="sl-card-row sl-dim">
              <span>覆盖 {{ s.imagery?.groundWidthM }} m</span>
              <span v-if="s.sentinel2?.datetime">S2 {{ s.sentinel2.datetime }}</span>
            </div>
            <div v-if="s.enhance?.gain" class="sl-card-row sl-gain">
              超分 ×{{ s.enhance.gain.laplacianVsBicubic }} 清晰度 / ×{{ s.enhance.gain.tenengradVsBicubic }} 梯度
            </div>
          </div>
        </div>
      </div>
    </div>

    <div v-if="active" class="sl-view">
      <div class="sl-view-head">
        <div>
          <b>{{ active.title }}</b>
          <span class="sl-view-sub">{{ active.crop }} · {{ active.imagery.mPerPx }} m/px · 覆盖 {{ active.imagery.groundWidthM }} m · {{ active.note }}</span>
        </div>
        <div class="sl-view-tabs">
          <button :class="{ on: viewMode === 'raw' }" @click="viewMode = 'raw'">原图</button>
          <button :class="{ on: viewMode === 'sr' }" @click="viewMode = 'sr'">CNN 超分 4×</button>
          <button :class="{ on: viewMode === 'slider' }" @click="viewMode = 'slider'">左右对比</button>
          <button v-if="active.enhance?.compareUrl" :class="{ on: viewMode === 'cmp' }"
                  @click="viewMode = 'cmp'">三联对比</button>
          <button v-if="active.s2?.classesUrl" :class="{ on: viewMode === 's2' }"
                  @click="viewMode = 's2'">作物/水体分类</button>
          <button v-if="active.s2?.falseColorUrl" :class="{ on: viewMode === 's2raw' }"
                  @click="viewMode = 's2raw'">S2 假彩色</button>
        </div>
      </div>

      <div v-if="viewMode === 's2'" class="sl-view-img">
        <img :src="res(active.s2.classesUrl)" alt="Sentinel-2 地物分类"/>
        <p class="sl-view-cap">Sentinel-2 L2A 波段分类（10 m）：蓝=水体，绿=植被/作物，黄褐=裸土/稻茬，灰=建成区。
          本样点占比：<b v-for="(pct, name) in active.s2.classPercent" :key="name">{{ name }} {{ pct }}% &nbsp;</b>
          <span v-if="active.s2.sceneId">｜{{ active.s2.sceneId }} {{ active.s2.datetime }} 云 {{ active.s2.cloudCover }}%</span>
        </p>
      </div>

      <div v-else-if="viewMode === 's2raw'" class="sl-view-img">
        <img :src="res(active.s2.falseColorUrl)" alt="Sentinel-2 假彩色"/>
        <p class="sl-view-cap">假彩色合成：R=近红外、G=红光、B=绿光。植被越鲜活越红，水体近黑蓝，裸土偏青灰。
          来自 AWS Element84 STAC 检索到的 {{ active.s2.platform }} L2A 原始波段。</p>
      </div>

      <div v-else-if="viewMode === 'cmp'" class="sl-view-img">
        <img :src="res(active.enhance.compareUrl)" alt="原图 / 双三次 / CNN 超分 三联对比"/>
        <p class="sl-view-cap">左：原始 1×（{{ active.imagery.mPerPx }} m/px）｜中：双三次 4×（纯插值）｜右：CNN 超分 4×。右图细节来自模型推理，不是插值放大。</p>
      </div>

      <div v-else-if="viewMode !== 'slider'" class="sl-view-img">
        <img :src="res(viewMode === 'sr' ? active.enhance?.url : active.imagery.url)" :alt="active.title"/>
      </div>

      <div v-else class="sl-slider" @mousemove="onSlide" @touchmove="onSlide">
        <img class="sl-slider-base" :src="res(active.enhance?.url)" alt="CNN 超分"/>
        <div class="sl-slider-top" :style="{ width: slideX + '%' }">
          <img :src="res(active.imagery.url)" alt="原图"/>
        </div>
        <div class="sl-slider-bar" :style="{ left: slideX + '%' }"></div>
        <span class="sl-slider-tag left">原图</span>
        <span class="sl-slider-tag right">CNN 4×</span>
      </div>

      <div class="sl-view-foot">
        <span>引擎：{{ active.enhance?.engine || '未启用' }}</span>
        <span v-if="active.enhance?.gain">清晰度 ×{{ active.enhance.gain.laplacianVsBicubic }} · 高频占比 ×{{ active.enhance.gain.highFreqRatioVsBicubic }}</span>
        <span v-if="active.sentinel2?.sceneId">Sentinel-2：{{ active.sentinel2.sceneId }}（{{ active.sentinel2.datetime }}，云 {{ active.sentinel2.cloudCover }}%）</span>
      </div>
    </div>

    <section v-if="villages.length" class="sl-villages">
      <div class="sl-v-head">
        <h3>近村实景拼接 · {{ villages.length }} 处</h3>
        <span class="sl-v-sub">OSM 定位 farmland / orchard / water，校园 12 km 内、同类相距 ≥0.5 km，逐块抓 Esri z19（0.27 m/px）拼接</span>
      </div>
      <div class="sl-v-grid">
        <figure v-for="v in villages" :key="v.osmId" class="sl-v-card">
          <img :src="res(v.mosaic)" :alt="v.name || v.kind" loading="lazy" @click="openLightbox(v)"/>
          <figcaption>
            <b>{{ kindLabel(v.kind) }}</b>
            <span v-if="v.name">· {{ v.name }}</span>
            <span class="sl-v-meta">{{ v.distanceKm }} km · {{ v.groundWidthM }} m 幅宽 · {{ v.mPerPx }} m/px</span>
          </figcaption>
        </figure>
      </div>
    </section>

    <el-dialog v-model="noteVisible" title="数据说明" width="680px">
      <ul class="sl-notes">
        <li v-for="(n, i) in doc.notes || []" :key="i">{{ n }}</li>
        <li>Sentinel-2 由 ESA / Copernicus 提供，经 AWS Element84 STAC 检索；ESRI 影像 © Esri, Maxar, Earthstar Geographics。</li>
        <li>超分模型：全图走 FSRCNN x4（CNN 推理，非插值）；离线评估另用 EDSR（NTIRE2017 超分冠军结构）x4 做精品区对比，未随站点分发。重建后再做轻度 CLAHE 与非锐化掩膜，避免过锐。</li>
        <li>“实时”的真实含义：光学卫星存在重访周期与云量限制，本站展示的是最近一次可用过境，不是当日即时画面。</li>
      </ul>
    </el-dialog>

    <el-dialog v-model="lightbox.visible" :title="lightbox.title" width="76%">
      <img class="sl-lightbox-img" :src="res(lightbox.src)" alt="近村拼接大图"/>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref, computed, onMounted, onBeforeUnmount, nextTick } from 'vue'
import L from 'leaflet'
import 'leaflet/dist/leaflet.css'

const SPA_BASE = import.meta.env.VUE_APP_SPA_BASE || '/'
const res = (p) => {
  if (!p) return ''
  if (/^https?:/.test(p)) return p
  return `${SPA_BASE}${p}`.replace(/\/{2,}/g, '/')
}

const doc = ref({})
const samples = computed(() => doc.value.samples || [])
const activeId = ref('')
const active = computed(() => samples.value.find(s => s.id === activeId.value))
const viewMode = ref('slider')
const slideX = ref(50)
const noteVisible = ref(false)
const villages = ref([])
const lightbox = ref({ visible: false, src: '', title: '' })
const KIND_CN = { farmland: '农田', orchard: '果园', water: '水体/鱼塘', river: '河道/涌' }
const kindLabel = (k) => KIND_CN[k] || k
function openLightbox(v) {
  lightbox.value = { visible: true, src: v.mosaic, title: `${kindLabel(v.kind)}${v.name ? ' · ' + v.name : ''}（${v.distanceKm} km）` }
}
const mapEl = ref(null)
const baseId = ref('')
const mapZoom = ref(15)
const mapRes = ref('2.19')
const currentBase = computed(() => (doc.value.basemaps || []).find(b => b.id === baseId.value))

const latestPass = computed(() => {
  const arr = samples.value.map(s => s.sentinel2).filter(x => x && x.datetime)
  if (!arr.length) return null
  return arr.sort((a, b) => (a.datetime < b.datetime ? 1 : -1))[0]
})
const bestRes = computed(() => {
  const m = samples.value.map(s => s.imagery?.mPerPx).filter(Boolean)
  return m.length ? Math.min(...m).toFixed(2) : '—'
})
const srGain = computed(() => {
  const g = samples.value.map(s => s.enhance?.gain?.laplacianVsBicubic).filter(Boolean)
  return g.length ? (g.reduce((a, b) => a + b, 0) / g.length).toFixed(2) : '—'
})
const nearestKm = computed(() => {
  const d = samples.value.filter(s => s.id !== 'campus').map(s => s.distanceKm).filter(v => v > 0)
  return d.length ? Math.min(...d).toFixed(1) : '—'
})

let map = null
let layer = null

let tileErrors = 0
let fellBack = false

function switchBase(b, isFallback = false) {
  baseId.value = b.id
  if (!map) return
  if (layer) map.removeLayer(layer)
  tileErrors = 0
  // maxNativeZoom 限制真实瓦片层级，maxZoom 放开到 21：
  // 同源中转的 Esri 瓦片最细到 z19（0.27 m/px，约等于地面 4 m 高度俯瞰），
  // 再往上是像素级放大，看田垄/树冠/水面纹理已经足够，不会变模糊块。
  layer = L.tileLayer(b.url, {
    maxNativeZoom: b.maxZoom || 19,
    maxZoom: 21,
    subdomains: b.subdomains || 'abc',
    attribution: b.attribution || ''
  }).addTo(map)
  // 某些网络环境会把境外瓦片拦成 ERR_BLOCKED_BY_ORB（实测 headless Chromium 对 Esri 如此），
  // 表现是整块灰底。累计错误到阈值就自动降级到列表里的下一个源，并只降级一次。
  layer.on('tileerror', () => {
    tileErrors += 1
    if (tileErrors < 6 || isFallback || fellBack) return
    const list = doc.value.basemaps || []
    const next = list[list.findIndex(x => x.id === b.id) + 1]
    if (next) {
      fellBack = true
      switchBase(next, true)
    }
  })
}

function focusSample(s) {
  activeId.value = s.id
  viewMode.value = 'slider'
  if (!map) return
  map.flyTo([s.lat, s.lon], s.zoom || 17, { duration: 0.8 })
}

function onSlide(e) {
  const el = e.currentTarget
  const r = el.getBoundingClientRect()
  const x = (e.touches ? e.touches[0].clientX : e.clientX) - r.left
  slideX.value = Math.max(2, Math.min(98, (x / r.width) * 100))
}

async function load() {
  const cands = [`${SPA_BASE}satellite/index.json`, '/satellite/index.json', '/app/satellite/index.json']
  for (const u of cands) {
    try {
      const r = await fetch(u, { cache: 'no-store' })
      if (r.ok) {
        doc.value = await r.json()
        break
      }
    } catch (e) { /* 试下一个路径 */ }
  }
  if (!activeId.value && samples.value.length) activeId.value = samples.value[0].id
  for (const u of [`${SPA_BASE}satellite/villages/index.json`, '/satellite/villages/index.json']) {
    try {
      const r = await fetch(u, { cache: 'no-store' })
      if (r.ok) {
        const j = await r.json()
        villages.value = j.sites || []
        break
      }
    } catch (e) { /* 忽略：老版本没有拼接产物 */ }
  }
  await nextTick()
  initMap()
}

function initMap() {
  if (map || !mapEl.value) return
  const c = doc.value.campus || { lat: 23.142046, lon: 113.440032 }
  map = L.map(mapEl.value, { center: [c.lat, c.lon], zoom: 15, minZoom: 11, maxZoom: 21, zoomControl: true, attributionControl: false })
  const b = currentBase.value || (doc.value.basemaps || [])[0]
  if (b) switchBase(b)

  L.circleMarker([c.lat, c.lon], {
    radius: 6, color: '#16a34a', weight: 3, fillColor: '#16a34a', fillOpacity: 0.9
  }).addTo(map).bindTooltip('校园', { direction: 'top' })

  // 本地高清拼图叠加：这是真正的 0.27–0.55 m 影像，来自服务端抓好的 Esri 瓦片，
  // 完全走同源静态资源，境外底图被拦时依然能看到农田细节。
  samples.value.forEach((s) => {
    const bb = s.imagery?.bbox
    if (!bb) return
    L.imageOverlay(res(s.imagery.url), [[bb.south, bb.west], [bb.north, bb.east]], {
      opacity: 1,
      interactive: false,
      className: 'sl-overlay',
      attribution: ''
    }).addTo(map)
  })

  samples.value.forEach((s, i) => {
    const m = L.circleMarker([s.lat, s.lon], {
      radius: 8, color: '#f59e0b', weight: 3, fillColor: '#fbbf24', fillOpacity: 0.85
    }).addTo(map)
    m.bindTooltip(`${i + 1}. ${s.title}`, { direction: 'top' })
    m.on('click', () => focusSample(s))
    if (s.id !== 'campus') {
      L.circle([s.lat, s.lon], {
        radius: (s.imagery?.groundWidthM || 400) / 2,
        color: '#f59e0b', weight: 1, fillColor: '#f59e0b', fillOpacity: 0.06
      }).addTo(map)
    }
  })

  const syncZoom = () => {
    mapZoom.value = map.getZoom()
    const lat = map.getCenter().lat
    mapRes.value = (156543.03392 * Math.cos(lat * Math.PI / 180) / Math.pow(2, map.getZoom())).toFixed(2)
  }
  map.on('zoomend', syncZoom)
  map.on('moveend', syncZoom)
  syncZoom()
  setTimeout(() => map && map.invalidateSize(), 200)
}

function reload() { load() }

onMounted(load)
onBeforeUnmount(() => { if (map) { map.remove(); map = null } })
</script>

<style scoped>
.sl-page { padding: 16px; background: #f4f7f5; min-height: 100%; }
.sl-hero { display: flex; justify-content: space-between; gap: 16px; background: #fff; border-radius: 12px; padding: 16px 20px; box-shadow: 0 1px 3px rgba(16, 40, 24, .06); }
.sl-title { margin: 0 0 6px; font-size: 20px; color: #14331f; display: flex; align-items: center; gap: 8px; }
.sl-tag { font-size: 12px; font-weight: 500; color: #166534; background: #dcfce7; border-radius: 10px; padding: 2px 8px; }
.sl-sub { margin: 0; font-size: 13px; line-height: 1.7; color: #4b5f53; max-width: 900px; }
.sl-meta { display: flex; flex-wrap: wrap; gap: 14px; margin-top: 8px; font-size: 12px; color: #6b7f71; }
.sl-hero-side { display: flex; flex-direction: column; gap: 8px; flex-shrink: 0; }
.sl-kpis { display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 12px; margin: 12px 0; }
.sl-kpi { background: #fff; border-radius: 10px; padding: 12px 16px; box-shadow: 0 1px 3px rgba(16, 40, 24, .05); }
.sl-kpi .n { font-size: 24px; font-weight: 700; color: #166534; }
.sl-kpi .n small { font-size: 12px; color: #6b7f71; margin-left: 2px; }
.sl-kpi .l { font-size: 12px; color: #6b7f71; margin-top: 2px; }
.sl-body { display: grid; grid-template-columns: 1.35fr 1fr; gap: 12px; }
.sl-map-wrap { position: relative; background: #fff; border-radius: 12px; padding: 10px; box-shadow: 0 1px 3px rgba(16, 40, 24, .05); }
.sl-basemaps { display: flex; gap: 6px; margin-bottom: 8px; flex-wrap: wrap; }
.sl-bm { font-size: 12px; padding: 4px 10px; border-radius: 14px; border: 1px solid #d8e3dc; background: #f7faf8; color: #3f5a4a; cursor: pointer; }
.sl-bm.on { background: #16a34a; border-color: #16a34a; color: #fff; }
.sl-map { height: 520px; border-radius: 8px; overflow: hidden; }
.sl-map-foot { display: flex; justify-content: space-between; font-size: 11px; color: #8a9a90; padding: 6px 2px 0; }
.sl-list { display: flex; flex-direction: column; gap: 10px; max-height: 590px; overflow-y: auto; padding-right: 2px; }
.sl-card { display: flex; gap: 10px; background: #fff; border-radius: 10px; padding: 8px; cursor: pointer; border: 2px solid transparent; box-shadow: 0 1px 3px rgba(16, 40, 24, .05); transition: border-color .15s; }
.sl-card.on { border-color: #16a34a; }
.sl-card-thumb { position: relative; width: 104px; height: 104px; flex-shrink: 0; border-radius: 8px; overflow: hidden; background: #eef3ef; }
.sl-card-thumb img { width: 100%; height: 100%; object-fit: cover; }
.sl-badge { position: absolute; left: 4px; bottom: 4px; font-size: 10px; color: #fff; background: rgba(0, 0, 0, .55); padding: 1px 5px; border-radius: 6px; }
.sl-card-info { flex: 1; min-width: 0; }
.sl-card-title { font-size: 14px; font-weight: 600; color: #14331f; }
.sl-card-crop { font-size: 12px; color: #16a34a; margin: 2px 0 6px; }
.sl-card-row { display: flex; justify-content: space-between; font-size: 11px; color: #5d7267; }
.sl-dim { color: #8a9a90; }
.sl-dist { color: #b45309; font-weight: 600; }
.sl-gain { color: #0e7490; margin-top: 2px; }
.sl-view { margin-top: 12px; background: #fff; border-radius: 12px; padding: 14px 16px; box-shadow: 0 1px 3px rgba(16, 40, 24, .05); }
.sl-view-head { display: flex; justify-content: space-between; align-items: flex-start; gap: 12px; margin-bottom: 10px; }
.sl-view-sub { display: block; font-size: 12px; color: #6b7f71; margin-top: 4px; line-height: 1.6; }
.sl-view-tabs { display: flex; gap: 6px; flex-shrink: 0; }
.sl-view-tabs button { font-size: 12px; padding: 4px 10px; border-radius: 14px; border: 1px solid #d8e3dc; background: #f7faf8; color: #3f5a4a; cursor: pointer; }
.sl-view-tabs button.on { background: #16a34a; border-color: #16a34a; color: #fff; }
.sl-view-img img { width: 100%; border-radius: 8px; display: block; }
.sl-slider { position: relative; width: 100%; overflow: hidden; border-radius: 8px; user-select: none; cursor: ew-resize; }
.sl-slider img { width: 100%; display: block; }
.sl-slider-base { position: relative; }
.sl-slider-top { position: absolute; inset: 0; overflow: hidden; border-right: 2px solid #0ea5e9; }
.sl-slider-top img { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: cover; }
.sl-slider-bar { position: absolute; top: 0; bottom: 0; width: 2px; background: #0ea5e9; }
.sl-slider-tag { position: absolute; top: 8px; font-size: 11px; color: #fff; background: rgba(0, 0, 0, .55); padding: 2px 8px; border-radius: 8px; }
.sl-slider-tag.left { left: 8px; }
.sl-slider-tag.right { right: 8px; }
.sl-view-foot { display: flex; flex-wrap: wrap; gap: 16px; font-size: 11px; color: #7c8f84; margin-top: 8px; }
.sl-view-cap { margin: 8px 2px 0; font-size: 12px; color: #6b7f71; line-height: 1.7; }
.sl-notes { margin: 0; padding-left: 18px; font-size: 13px; line-height: 1.9; color: #3f5a4a; }

.sl-villages { margin-top: 22px; }
.sl-v-head { display: flex; align-items: baseline; gap: 12px; flex-wrap: wrap; margin-bottom: 10px; }
.sl-v-head h3 { margin: 0; font-size: 16px; color: #1f3d2b; }
.sl-v-sub { font-size: 12px; color: #7c8f84; }
.sl-v-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(220px, 1fr)); gap: 12px; }
.sl-v-card { margin: 0; border: 1px solid #e3ece6; border-radius: 10px; overflow: hidden; background: #fff; }
.sl-v-card img { width: 100%; height: 148px; object-fit: cover; display: block; cursor: zoom-in; }
.sl-v-card figcaption { padding: 8px 10px 10px; font-size: 12px; color: #3f5a4a; line-height: 1.6; }
.sl-v-card b { color: #166534; }
.sl-v-meta { display: block; color: #8aa093; font-size: 11px; }
.sl-lightbox-img { width: 100%; display: block; }

@media (max-width: 1100px) {
  .sl-body { grid-template-columns: 1fr; }
  .sl-kpis { grid-template-columns: repeat(2, 1fr); }
  .sl-map { height: 380px; }
}
</style>
