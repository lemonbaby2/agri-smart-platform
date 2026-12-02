<template>
  <div class="tw-page">
    <div class="tw-hero">
      <div class="tw-hero-main">
        <h2 class="tw-title">广州乡镇农田实景 <span class="tw-tag">乡镇级 · 可溯源</span></h2>
        <p class="tw-sub">
          覆盖广州 11 区，重点下钻黄埔 / 增城 / 番禺 / 南沙四区 50 个镇街。每个镇街以公开影像绿度自动定位真实农田样点，
          配同一地点实测气象与公开检索的地面照片，并拼接 360° 实景。没有出处的面积、产量一律留空。
        </p>
        <div class="tw-meta">
          <span>抓取：{{ meta.fetchedAt ? meta.fetchedAt.replace('T', ' ').slice(0, 16) : '—' }}</span>
          <span>区 {{ districts.length }} / 镇街 {{ towns.length }} / 全景 {{ panos.length }}</span>
          <span>影像：Esri World Imagery</span>
          <span>气象：Open-Meteo (CC-BY 4.0)</span>
          <span>地名核验：百度地图</span>
          <span>地面照片：搜狗图片（逐条留源）</span>
        </div>
      </div>
      <div class="tw-hero-side">
        <el-button size="small" type="primary" @click="activeTab = 'pano'">看 360° 实景</el-button>
        <el-button size="small" @click="load">刷新数据</el-button>
        <el-button size="small" @click="sourceVisible = true">数据源说明</el-button>
      </div>
    </div>

    <div class="tw-kpis">
      <div class="tw-kpi"><div class="n">{{ towns.length }}</div><div class="l">镇街代表点</div></div>
      <div class="tw-kpi"><div class="n">{{ districts.length }}</div><div class="l">覆盖行政区</div></div>
      <div class="tw-kpi"><div class="n">{{ photoCount }}</div><div class="l">真实地面照片</div></div>
      <div class="tw-kpi"><div class="n">{{ avgGreen }}<small>%</small></div><div class="l">平均影像绿度</div></div>
      <div class="tw-kpi"><div class="n">{{ panos.length }}</div><div class="l">360° 实景</div></div>
    </div>

    <el-tabs v-model="activeTab" class="tw-tabs">
      <el-tab-pane label="镇街农田" name="towns">
        <div class="tw-toolbar">
          <el-select v-model="district" size="small" clearable placeholder="全部行政区" style="width: 150px">
            <el-option label="黄埔区" value="黄埔区" />
            <el-option label="增城区" value="增城区" />
            <el-option label="番禺区" value="番禺区" />
            <el-option label="南沙区" value="南沙区" />
          </el-select>
          <el-input v-model="keyword" size="small" clearable placeholder="搜镇街名称" style="width: 220px" />
          <el-radio-group v-model="sortBy" size="small">
            <el-radio-button label="default">默认</el-radio-button>
            <el-radio-button label="green">按绿度</el-radio-button>
            <el-radio-button label="water">按水体</el-radio-button>
          </el-radio-group>
          <span class="tw-hint">点击卡片看卫星大图、实拍照片与溯源</span>
        </div>

        <div v-loading="loading" class="tw-grid">
          <div v-for="t in shown" :key="t.id" class="tw-card" @click="openTown(t)">
            <div class="tw-thumb">
              <img :src="t.image" :alt="t.name + '农田卫星实景'" loading="lazy" />
              <span class="tw-code">{{ t.district }}</span>
              <span v-if="t.photos && t.photos.length" class="tw-photo-badge">实拍 {{ t.photos.length }}</span>
            </div>
            <div class="tw-body">
              <div class="tw-name">{{ t.name }}
                <el-tag v-if="t.nameCheck && t.nameCheck.verified" size="mini" type="success">百度已核验</el-tag>
              </div>
              <div class="tw-line">
                <span>样点 {{ fmt(t.sample.lat, 4) }}, {{ fmt(t.sample.lng, 4) }}</span>
                <span>偏离 {{ fmt(t.sample.offsetKm, 1) }} km</span>
              </div>
              <div class="tw-bars">
                <span>绿度</span><i class="bar"><b :style="{ width: pct(t.sample.green) }"></b></i><em>{{ pct(t.sample.green) }}</em>
                <span>水体</span><i class="bar blue"><b :style="{ width: pct(t.sample.water) }"></b></i><em>{{ pct(t.sample.water) }}</em>
              </div>
              <div class="tw-weather">
                <span>{{ fmt(t.weather.temperature) }}℃</span>
                <span>{{ fmt(t.weather.humidity) }}% RH</span>
                <span>{{ t.weather.weatherText || '—' }}</span>
                <span>{{ t.weather.time ? t.weather.time.slice(5, 16) : '—' }}</span>
              </div>
            </div>
          </div>
        </div>
      </el-tab-pane>

      <el-tab-pane label="360° 实景" name="pano">
        <div class="tw-pano-wrap">
          <div class="tw-pano-head">
            <div>
              <h3>{{ currentPano ? currentPano.title : '360° 实景' }}</h3>
              <p>{{ currentPano ? currentPano.note : '正在载入…' }}</p>
            </div>
            <div class="tw-pano-actions">
              <el-button v-for="p in panos" :key="p.id" size="small"
                         :type="p.id === activePano ? 'primary' : ''" @click="switchPano(p)">{{ p.title }}</el-button>
              <el-button size="small" @click="autoRotate = !autoRotate">{{ autoRotate ? '停止旋转' : '自动旋转' }}</el-button>
            </div>
          </div>
          <div ref="panoBox" class="tw-pano-box" @pointerdown="onDown" @pointermove="onMove"
               @pointerup="onUp" @pointerleave="onUp" @wheel.prevent="onWheel">
            <div v-if="panoLoading" class="tw-pano-loading">全景影像加载中…</div>
            <div class="tw-pano-tip">按住拖动环视 · 滚轮缩放 · 双指/触屏可拖动</div>
          </div>
          <div v-if="currentPano" class="tw-pano-foot">
            所属镇街：<b>{{ currentPano.district }} {{ currentPano.town }}</b>
            ｜ 样点：{{ fmt(currentPano.lat, 5) }}, {{ fmt(currentPano.lng, 5) }}
            ｜ 拼接方式：{{ currentPano.type === 'aerial-sphere' ? '81 张卫星瓦片极坐标拼接球幕' : '多张真实地面照片羽化拼接' }}
          </div>

          <div class="tw-validate">
            <div class="tw-validate-head">
              <h3>投影拼接视觉算法验证</h3>
              <p>用真实农田影像检验「多视角 / 跨分辨率能否投影对齐并还原」：SIFT 特征 + BFMatcher 比值筛选
                 + RANSAC 单应矩阵 + 羽化融合。指标为算法可复核值，不等同于土地测绘精度。</p>
            </div>
            <div v-if="!validCases.length" class="tw-empty">验证数据加载中…</div>
            <div class="tw-validate-grid">
              <div v-for="c in validCases" :key="c.id" class="tw-validate-card">
                <div class="tw-vc-title">{{ c.title }}</div>
                <div class="tw-vc-conclusion" :class="c.usableForMetric === false ? 'weak' : ''">{{ c.conclusion }}</div>
                <div class="tw-vc-metrics">
                  <span>内点率 <b>{{ pct(c.metrics.inlierRatio) }}</b></span>
                  <span>重投影 <b>{{ fmt(c.metrics.reprojectionRmsePx, 2) }} px</b></span>
                  <span>内点 <b>{{ c.metrics.inliers }}</b></span>
                  <span>匹配 <b>{{ c.metrics.goodMatches }}</b></span>
                  <span>覆盖率 <b>{{ pct(c.metrics.overlapCoverage) }}</b></span>
                </div>
                <div class="tw-vc-imgs">
                  <img v-if="c.image" :src="img(c.image)" :alt="c.title + '拼接结果'" />
                  <img v-if="c.matchesImage" :src="img(c.matchesImage)" :alt="c.title + '特征匹配'" />
                </div>
                <div class="tw-vc-source">算法：{{ c.method }}</div>
              </div>
            </div>
          </div>
        </div>
      </el-tab-pane>

      <el-tab-pane label="学校周边" name="college">
        <div class="tw-college">
          <h3>{{ college.name }}</h3>
          <p class="tw-college-note">
            以珠吉路一带为中心、半径 8 km 内用 Esri 真彩色影像逐瓦片扫描。结果为影像判读的绿地/农田候选斑块，
            不是政府耕地红线或土地确权数据；照片为公开检索到的周边实景，逐条标注来源。
          </p>
          <div class="tw-college-grid">
            <div class="tw-college-img">
              <img v-if="college.sample.image" :src="college.sample.image" alt="学校周边卫星影像" />
            </div>
            <div class="tw-college-info">
              <div class="tw-kv"><span>扫描中心</span><b>{{ college.lat }}, {{ college.lng }}</b></div>
              <div class="tw-kv"><span>绿度最高样点</span><b>{{ fmt(college.sample.lat, 5) }}, {{ fmt(college.sample.lng, 5) }}</b></div>
              <div class="tw-kv"><span>距离中心</span><b>{{ fmt(college.sample.offsetKm, 2) }} km</b></div>
              <div class="tw-kv"><span>影像绿度 / 水体 / 建筑</span><b>{{ pct(college.sample.green) }} / {{ pct(college.sample.water) }} / {{ pct(college.sample.built) }}</b></div>
              <div class="tw-kv"><span>实测天气</span><b>{{ fmt(college.sample.weather.temperature) }}℃，{{ fmt(college.sample.weather.humidity) }}% RH，{{ college.sample.weather.weatherText || '—' }}</b></div>
              <div class="tw-kv"><span>判读结论</span><b>{{ collegeConclusion }}</b></div>
              <div class="tw-college-photos" v-if="college.sample.photos && college.sample.photos.length">
                <div v-for="p in college.sample.photos" :key="p.file" class="tw-mini-photo">
                  <img :src="p.file" :alt="p.title" />
                  <span>{{ p.title }}</span>
                </div>
              </div>
            </div>
          </div>
        </div>
      </el-tab-pane>
    </el-tabs>

    <el-dialog :title="currentTown ? currentTown.district + ' · ' + currentTown.name : ''"
               :visible.sync="detailVisible" width="860px" class="tw-dialog">
      <template v-if="currentTown">
        <div class="tw-detail-grid">
          <div><img :src="currentTown.image" class="tw-detail-img" :alt="currentTown.name" /></div>
          <div class="tw-detail-kv">
            <p><b>代表点</b> {{ currentTown.repLat }}, {{ currentTown.repLng }}（人工标定，非官方边界）</p>
            <p><b>农田样点</b> {{ currentTown.sample.lat }}, {{ currentTown.sample.lng }}（影像绿度自动选取，偏离 {{ currentTown.sample.offsetKm }} km）</p>
            <p><b>影像判读</b> 绿度 {{ pct(currentTown.sample.green) }}、水体 {{ pct(currentTown.sample.water) }}、建筑 {{ pct(currentTown.sample.built) }}</p>
            <p><b>选点方法</b> {{ currentTown.sample.method }}</p>
            <p><b>实测气象</b> {{ fmt(currentTown.weather.temperature) }}℃ / {{ fmt(currentTown.weather.humidity) }}% / {{ currentTown.weather.weatherText }}（{{ currentTown.weather.time }}）</p>
            <p><b>地名核验</b> {{ currentTown.nameCheck && currentTown.nameCheck.verified ? '百度地图已核验：' + (currentTown.nameCheck.matched || []).join('；') : '未核验' }}</p>
            <p><b>面积/产量</b> 未取得官方乡镇统计，留空不编造</p>
            <div class="tw-detail-photos">
              <div v-for="p in currentTown.photos" :key="p.file" class="tw-mini-photo">
                <img :src="p.file" :alt="p.title" />
                <span>{{ p.title }}</span>
                <a :href="p.sourceUrl" target="_blank" rel="noopener">查看来源</a>
              </div>
            </div>
          </div>
        </div>
      </template>
    </el-dialog>

    <el-dialog title="数据源与免责说明" :visible.sync="sourceVisible" width="640px">
      <ul class="tw-source-list">
        <li><b>影像</b>：Esri World Imagery（Esri, Maxar, Earthstar Geographics, and the GIS User Community），非商业教学演示保留署名。</li>
        <li><b>气象</b>：Open-Meteo Forecast API，CC-BY 4.0，逐样点实时取值。</li>
        <li><b>边界与区中心</b>：DataV.GeoAtlas 440100_full.json。</li>
        <li><b>地名核验</b>：百度地图地名联想接口，确认镇街名称在地图上真实存在。</li>
        <li><b>地面照片</b>：搜狗图片开放检索，保留标题与来源页；版权归原作者，仅作教学演示。</li>
        <li><b>不可达源</b>：Google Maps / Wikimedia / OSM Overpass 在当前网络不可达，未取数、未编造。</li>
        <li><b>统计口径</b>：乡镇耕地面积、产量、权属未取得可复核官方数据，全部留空；绿度是影像判读指标，不是法定耕地认定。</li>
      </ul>
    </el-dialog>
  </div>
</template>

<script>
import * as THREE from 'three'

// Three.js 对象不能放进 Vue3 的响应式 data：代理会破坏其内部只读矩阵
const VIEW = { renderer: null, scene: null, camera: null, mesh: null, frame: null }

export default {
  name: 'TownshipFarm',
  data() {
    return {
      loading: false,
      activeTab: 'towns',
      district: '',
      keyword: '',
      sortBy: 'default',
      towns: [],
      districts: [],
      panos: [],
      validCases: [],
      college: { name: '广东现代信息工程职业学院（天河珠吉路一带）', lat: 23.1635, lng: 113.4932, sample: { weather: {} } },
      meta: {},
      validations: {},
      detailVisible: false,
      sourceVisible: false,
      currentTown: null,
      activePano: '',
      currentPano: null,
      panoLoading: false,
      autoRotate: true,
      prefix: '',
      dragging: false,
      lastX: 0,
      lastY: 0,
      yaw: 0,
      pitch: 0,
      zoom: 1
    }
  },
  computed: {
    shown() {
      const kw = this.keyword.trim()
      let arr = this.towns.slice()
      if (this.district) arr = arr.filter(t => t.district === this.district)
      if (kw) arr = arr.filter(t => (t.name || '').includes(kw) || (t.id || '').includes(kw))
      if (this.sortBy === 'green') arr.sort((a, b) => (b.sample.green || 0) - (a.sample.green || 0))
      if (this.sortBy === 'water') arr.sort((a, b) => (b.sample.water || 0) - (a.sample.water || 0))
      return arr
    },
    photoCount() {
      return this.towns.reduce((n, t) => n + ((t.photos || []).length), 0) +
        ((this.college.sample.photos || []).length)
    },
    avgGreen() {
      const vals = this.towns.map(t => Number(t.sample.green)).filter(v => !isNaN(v))
      if (!vals.length) return '—'
      return Math.round(vals.reduce((a, b) => a + b, 0) / vals.length * 100)
    },
    validCases() {
      return (this.validations.cases || []).filter(c => c.metrics)
    },
    collegeConclusion() {
      const s = this.college.sample || {}
      if (s.green >= 0.3) return `周边 ${s.offsetKm} km 处存在成片绿地/农田影像特征，需到现场核实土地性质`
      return '8 km 内以建成区为主，影像上未发现成片农田；最近绿地多为公园与道路绿化'
    }
  },
  created() {
    this.load()
  },
  beforeDestroy() {
    this.destroyViewer()
  },
  methods: {
    fmt(v, d) {
      const n = Number(v)
      if (isNaN(n) || v === null || v === undefined) return '—'
      return d ? n.toFixed(d) : (Number.isInteger(n) ? n : n.toFixed(1))
    },
    pct(v) {
      const n = Number(v)
      return isNaN(n) ? '0%' : Math.round(n * 100) + '%'
    },
    img(path) {
      if (!path) return ''
      return path.startsWith('http') ? path : this.prefix + path
    },
    async load() {
      this.loading = true
      const pick = d => (d && Array.isArray(d.townships) && d.townships.length ? d : null)
      const pickApi = d => (d && d.data && Array.isArray(d.data.townships) ? d.data : null)
      const candidates = [
        { url: '/township/township_evidence.json', pick, prefix: '' },
        { url: '/app/township/township_evidence.json', pick, prefix: '/app' },
        { url: '/township/evidence', pick: pickApi, prefix: '' }
      ]
      try {
        for (const c of candidates) {
          try {
            const resp = await fetch(c.url, { cache: 'no-store' })
            if (!resp.ok) continue
            const payload = c.pick(await resp.json())
            if (!payload) continue
            this.meta = payload.meta || {}
            this.towns = payload.townships || []
            this.districts = payload.districts || []
            this.panos = (payload.panoramas || []).map(p => ({ ...p, imageSrc: this.img(p.image) }))
            if (payload.college) this.college = payload.college
            this.prefix = c.prefix
            // 前缀确定后再统一修正图片路径
            this.towns = this.towns.map(t => ({
              ...t,
              image: t.image ? this.img(t.image) : '',
              photos: (t.photos || []).map(p => ({ ...p, file: this.img(p.file) }))
            }))
            this.districts = this.districts.map(d => ({ ...d, image: d.image ? this.img(d.image) : '' }))
            if (this.college.sample) {
              this.college.sample.image = this.college.sample.image ? this.img(this.college.sample.image) : ''
              this.college.sample.photos = (this.college.sample.photos || []).map(p => ({ ...p, file: this.img(p.file) }))
            }
            this.panos = this.panos.map(p => ({ ...p, imageSrc: p.image ? this.img(p.image) : '' }))
            if (this.panos.length) this.switchPano(this.panos[0])
            this.loadValidation()
            return
          } catch (e) { /* 试下一个源 */ }
        }
        this.$message && this.$message.warning('未取到乡镇农田数据清单')
      } finally {
        this.loading = false
      }
    },
    async loadValidation() {
      for (const u of ['/panorama/stitch_validation.json', '/app/panorama/stitch_validation.json',
                       '/township/stitch-validation']) {
        try {
          const r = await fetch(u, { cache: 'no-store' })
          if (!r.ok) continue
          const d = await r.json()
          const payload = d && d.data && d.data.cases ? d.data : d
          if (payload && payload.cases && payload.cases.length) {
            this.validations = payload
            return
          }
        } catch (e) { /* 下一个源 */ }
      }
    },
    openTown(t) {
      this.currentTown = t
      this.detailVisible = true
    },
    switchPano(p) {
      this.activePano = p.id
      this.currentPano = p
      this.$nextTick(() => this.initViewer(p))
    },
    destroyViewer() {
      if (VIEW.frame) cancelAnimationFrame(VIEW.frame)
      VIEW.frame = null
      if (VIEW.renderer) {
        VIEW.renderer.dispose()
        if (VIEW.renderer.domElement && VIEW.renderer.domElement.parentNode) {
          VIEW.renderer.domElement.parentNode.removeChild(VIEW.renderer.domElement)
        }
      }
      VIEW.renderer = null
      if (VIEW.mesh && VIEW.mesh.material && VIEW.mesh.material.map) VIEW.mesh.material.map.dispose()
      if (VIEW.mesh && VIEW.mesh.geometry) VIEW.mesh.geometry.dispose()
      VIEW.mesh = null
    },
    initViewer(pano) {
      this.destroyViewer()
      const box = this.$refs.panoBox
      if (!box || !pano || !pano.imageSrc) return
      this.panoLoading = true
      const w = box.clientWidth || 800
      const h = box.clientHeight || 460
      VIEW.scene = new THREE.Scene()
      VIEW.camera = new THREE.PerspectiveCamera(72, w / h, 0.1, 100)
      VIEW.camera.position.set(0, 0, 0.01)
      VIEW.renderer = new THREE.WebGLRenderer({ antialias: true, alpha: false })
      VIEW.renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2))
      VIEW.renderer.setSize(w, h)
      box.appendChild(VIEW.renderer.domElement)
      const loader = new THREE.TextureLoader()
      loader.setCrossOrigin('anonymous')
      loader.load(pano.imageSrc, tex => {
        tex.colorSpace = THREE.SRGBColorSpace
        const isAerial = pano.type === 'aerial-sphere'
        // 地面照片圆柱纹理默认 flipY 会把照片上下颠倒
        if (!isAerial) tex.flipY = false
        const geo = isAerial
          ? new THREE.SphereGeometry(10, 64, 40)
          : new THREE.CylinderGeometry(10, 10, 9, 96, 1, true)
        const mat = new THREE.MeshBasicMaterial({ map: tex, side: THREE.BackSide })
        VIEW.mesh = new THREE.Mesh(geo, mat)
        if (!isAerial) VIEW.mesh.rotation.y = Math.PI
        VIEW.scene.add(VIEW.mesh)
        this.panoLoading = false
        this.yaw = 0
        this.pitch = 0
        this.zoom = 1
        const animate = () => {
          VIEW.frame = requestAnimationFrame(animate)
          if (this.autoRotate && !this.dragging) this.yaw += 0.0009
          if (VIEW.mesh) {
            VIEW.mesh.rotation.y = this.yaw + (pano.type === 'aerial-sphere' ? 0 : Math.PI)
            VIEW.mesh.rotation.x = Math.max(-0.7, Math.min(0.7, this.pitch))
          }
          VIEW.camera.fov = 72 / this.zoom
          VIEW.camera.updateProjectionMatrix()
          VIEW.renderer.render(VIEW.scene, VIEW.camera)
        }
        animate()
      }, undefined, () => {
        this.panoLoading = false
        this.$message && this.$message.error('全景影像加载失败')
      })
    },
    onDown(e) {
      this.dragging = true
      this.lastX = e.clientX
      this.lastY = e.clientY
      if (this.$refs.panoBox && this.$refs.panoBox.setPointerCapture) {
        try { this.$refs.panoBox.setPointerCapture(e.pointerId) } catch (err) { /* ignore */ }
      }
    },
    onMove(e) {
      if (!this.dragging) return
      this.yaw += (e.clientX - this.lastX) * 0.005
      this.pitch += (e.clientY - this.lastY) * 0.003
      this.lastX = e.clientX
      this.lastY = e.clientY
    },
    onUp() { this.dragging = false },
    onWheel(e) {
      this.zoom = Math.max(0.7, Math.min(2.4, this.zoom + (e.deltaY > 0 ? -0.1 : 0.1)))
    }
  },
  watch: {
    activeTab(v) {
      if (v === 'pano' && this.panos.length) this.$nextTick(() => this.switchPano(this.currentPano || this.panos[0]))
      else if (v !== 'pano') this.destroyViewer()
    }
  }
}
</script>

<style scoped>
.tw-page { padding: 16px; background: #f4f7f5; min-height: 100%; }
.tw-hero { display: flex; gap: 16px; justify-content: space-between; align-items: flex-start;
  background: linear-gradient(120deg,#e9f6ef,#f7fbf8); border: 1px solid #d7e9de;
  border-radius: 14px; padding: 18px 20px; margin-bottom: 14px; }
.tw-title { margin: 0 0 6px; font-size: 21px; color: #1c5138; }
.tw-tag,.tw-photo-badge { display:inline-block; font-size: 11px; padding: 2px 8px; border-radius: 10px;
  background:#2f8f5b; color:#fff; vertical-align: middle; }
.tw-sub { margin: 0 0 10px; color: #4c6759; font-size: 13px; line-height: 1.7; max-width: 980px; }
.tw-meta { display: flex; flex-wrap: wrap; gap: 8px 14px; color: #6b8476; font-size: 12px; }
.tw-hero-side { display:flex; flex-direction:column; gap:8px; flex:none; }
.tw-kpis { display: grid; grid-template-columns: repeat(5,1fr); gap: 10px; margin-bottom: 14px; }
.tw-kpi { background:#fff; border:1px solid #e3ece6; border-radius:12px; padding: 12px 16px; }
.tw-kpi .n { font-size: 24px; font-weight: 700; color:#1d7a4a; }
.tw-kpi .n small { font-size: 12px; }
.tw-kpi .l { color:#71877a; font-size: 12px; margin-top: 3px; }
.tw-toolbar { display:flex; flex-wrap:wrap; gap:10px; align-items:center; margin-bottom:12px; }
.tw-hint { color:#8aa096; font-size:12px; }
.tw-grid { display:grid; grid-template-columns: repeat(auto-fill,minmax(268px,1fr)); gap:12px; }
.tw-card { background:#fff; border:1px solid #e3ece6; border-radius:12px; overflow:hidden; cursor:pointer;
  transition: transform .15s, box-shadow .15s; }
.tw-card:hover { transform: translateY(-2px); box-shadow: 0 8px 20px rgba(29,122,74,.12); }
.tw-thumb { position:relative; height:150px; background:#dce7e0; overflow:hidden; }
.tw-thumb img { width:100%; height:100%; object-fit:cover; display:block; }
.tw-code { position:absolute; left:8px; top:8px; background:rgba(0,0,0,.6); color:#fff;
  font-size:11px; padding:2px 7px; border-radius:8px; }
.tw-photo-badge { position:absolute; right:8px; top:8px; }
.tw-body { padding:10px 12px 12px; }
.tw-name { font-size:15px; font-weight:600; color:#234337; margin-bottom:7px; }
.tw-line { display:flex; justify-content:space-between; color:#82958a; font-size:11px; margin-bottom:8px; }
.tw-bars { display:grid; grid-template-columns: 30px 1fr 38px; gap:5px 7px; align-items:center;
  font-size:11px; color:#6f8577; }
.tw-bars .bar { display:block; height:7px; background:#e6eee9; border-radius:4px; overflow:hidden; }
.tw-bars .bar b { display:block; height:100%; background:#58b57d; }
.tw-bars .bar.blue b { background:#5a9fd4; }
.tw-bars em { font-style:normal; text-align:right; }
.tw-weather { display:flex; flex-wrap:wrap; gap:8px; margin-top:9px; color:#4f6b5b; font-size:12px; }
.tw-pano-wrap { background:#fff; border:1px solid #e3ece6; border-radius:14px; padding:14px; }
.tw-pano-head { display:flex; justify-content:space-between; gap:12px; flex-wrap:wrap; align-items:flex-start; }
.tw-pano-head h3 { margin:0 0 4px; color:#1c5138; }
.tw-pano-head p { margin:0; color:#769082; font-size:12px; }
.tw-pano-actions { display:flex; flex-wrap:wrap; gap:6px; }
.tw-pano-box { position:relative; margin-top:12px; width:100%; height: min(60vh, 560px); min-height:320px;
  background:#0d1b14; border-radius:12px; overflow:hidden; touch-action:none; cursor:grab; }
.tw-pano-box canvas { display:block; }
.tw-pano-loading { position:absolute; inset:0; display:flex; align-items:center; justify-content:center;
  color:#cfe4d6; font-size:13px; }
.tw-pano-tip { position:absolute; left:12px; bottom:10px; color:#d9e8de; font-size:11px;
  background:rgba(0,0,0,.42); padding:4px 9px; border-radius:8px; pointer-events:none; }
.tw-pano-foot { margin-top:10px; color:#6b8476; font-size:12px; }
.tw-validate { margin-top:18px; border-top:1px solid #e3ece6; padding-top:14px; }
.tw-validate-head h3 { margin:0 0 4px; color:#1c5138; font-size:16px; }
.tw-validate-head p { margin:0 0 10px; color:#769082; font-size:12px; line-height:1.7; }
.tw-validate-grid { display:grid; grid-template-columns: repeat(auto-fill,minmax(320px,1fr)); gap:12px; }
.tw-validate-card { background:#f8fbf9; border:1px solid #dfeae3; border-radius:12px; padding:12px; }
.tw-vc-title { font-size:14px; font-weight:600; color:#234337; }
.tw-vc-conclusion { margin:6px 0; font-size:12px; color:#1d7a4a; line-height:1.6; }
.tw-vc-conclusion.weak { color:#b06a1e; }
.tw-vc-metrics { display:flex; flex-wrap:wrap; gap:6px 12px; font-size:11px; color:#688073; margin-bottom:8px; }
.tw-vc-metrics b { color:#204733; }
.tw-vc-imgs { display:grid; grid-template-columns:1fr 1fr; gap:6px; }
.tw-vc-imgs img { width:100%; height:120px; object-fit:cover; border-radius:6px; display:block; }
.tw-vc-source { margin-top:7px; color:#8aa096; font-size:11px; line-height:1.5; }
.tw-empty { color:#8aa096; font-size:12px; }
.tw-college { background:#fff; border:1px solid #e3ece6; border-radius:14px; padding:16px; }
.tw-college h3 { margin:0 0 6px; color:#1c5138; }
.tw-college-note { color:#6b8476; font-size:12px; line-height:1.7; margin:0 0 12px; }
.tw-college-grid { display:grid; grid-template-columns: 1fr 1fr; gap:14px; }
.tw-college-img img { width:100%; border-radius:10px; display:block; }
.tw-kv { display:flex; gap:10px; padding:6px 0; border-bottom:1px dashed #e7eee9; font-size:13px; }
.tw-kv span { color:#7e9487; width:150px; flex:none; }
.tw-kv b { color:#2c4b3d; font-weight:600; }
.tw-college-photos { display:grid; grid-template-columns: repeat(2,1fr); gap:8px; margin-top:10px; }
.tw-mini-photo { border:1px solid #e6eee9; border-radius:8px; overflow:hidden; background:#fff; }
.tw-mini-photo img { width:100%; height:110px; object-fit:cover; display:block; }
.tw-mini-photo span { display:block; font-size:11px; color:#4f6b5b; padding:5px 7px; line-height:1.4; }
.tw-mini-photo a { display:block; font-size:11px; color:#2f8f5b; padding:0 7px 6px; }
.tw-detail-grid { display:grid; grid-template-columns: 46% 1fr; gap:14px; }
.tw-detail-img { width:100%; border-radius:10px; display:block; }
.tw-detail-kv p { margin:0 0 7px; font-size:12px; color:#4f6b5b; line-height:1.6; }
.tw-detail-kv b { color:#204733; }
.tw-detail-photos { display:grid; grid-template-columns: repeat(2,1fr); gap:8px; }
.tw-source-list { line-height:1.9; color:#4f6b5b; font-size:13px; padding-left:18px; }
@media (max-width: 1100px) {
  .tw-kpis { grid-template-columns: repeat(2,1fr); }
  .tw-college-grid,.tw-detail-grid { grid-template-columns: 1fr; }
}
@media (max-width: 768px) {
  .tw-page { padding: 8px; }
  .tw-hero { flex-direction:column; padding:12px; gap:10px; }
  .tw-title { font-size:17px; }
  .tw-sub { font-size:12px; }
  .tw-hero-side { flex-direction:row; flex-wrap:wrap; }
  .tw-kpis { grid-template-columns: repeat(2,1fr); gap:7px; }
  .tw-kpi { padding:9px 11px; }
  .tw-kpi .n { font-size:19px; }
  .tw-grid { grid-template-columns: 1fr; }
  .tw-thumb { height:160px; }
  .tw-toolbar .el-select,.tw-toolbar .el-input { width:100% !important; }
  .tw-pano-box { height: 46vh; min-height:260px; }
  .tw-pano-actions { width:100%; }
  .tw-pano-actions .el-button { margin:0 4px 4px 0; }
  .tw-college-photos,.tw-detail-photos,.tw-validate-grid,.tw-vc-imgs { grid-template-columns: 1fr; }
  .tw-kv { flex-direction:column; gap:2px; }
  .tw-kv span { width:auto; }
}
</style>
