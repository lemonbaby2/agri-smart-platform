<template>
  <div class="gd-page">
    <div class="gd-hero">
      <div class="gd-hero-main">
        <h2 class="gd-title">
          广东 21 市农田实景数据
          <span class="gd-tag">真实数据源</span>
        </h2>
        <p class="gd-sub">
          每个地市一张遥感实景图（约 0.2°×0.2°，市中心周边耕地与城区同框）+ 同一时刻实测气象 + 土壤体积含水量。
          全部字段可追溯来源，不写无出处的面积与产量。
        </p>
        <div class="gd-meta">
          <span>抓取时间：{{ meta.fetchedAt ? meta.fetchedAt.replace('T', ' ').slice(0, 16) : '—' }}</span>
          <span>覆盖：{{ list.length }} / 21 市</span>
          <span>影像：Esri World Imagery</span>
          <span>气象：Open-Meteo（CC-BY 4.0）</span>
          <span>边界：DataV.GeoAtlas</span>
        </div>
      </div>
      <div class="gd-hero-side">
        <el-button size="small" type="primary" @click="goTwin">进 3D 数字孪生</el-button>
        <el-button size="small" @click="load">刷新数据</el-button>
        <el-button size="small" @click="openDoc">数据源说明</el-button>
      </div>
    </div>

    <div class="gd-kpis">
      <div class="gd-kpi">
        <div class="k-num">{{ list.length }}</div>
        <div class="k-label">覆盖地市</div>
      </div>
      <div class="gd-kpi">
        <div class="k-num">{{ avgTemp }}<small>℃</small></div>
        <div class="k-label">实测均温</div>
      </div>
      <div class="gd-kpi">
        <div class="k-num">{{ avgHumidity }}<small>%</small></div>
        <div class="k-label">平均相对湿度</div>
      </div>
      <div class="gd-kpi">
        <div class="k-num">{{ avgSoil }}<small>%</small></div>
        <div class="k-label">土壤含水量（相对田间持水量）</div>
      </div>
      <div class="gd-kpi">
        <div class="k-num">{{ rainyCount }}</div>
        <div class="k-label">当前有降水地市</div>
      </div>
    </div>

    <div class="gd-toolbar">
      <el-input
        v-model="keyword"
        size="small"
        clearable
        placeholder="搜地市名称 / 行政区划码 / 作物"
        style="width: 280px"
      />
      <el-radio-group v-model="sortBy" size="small">
        <el-radio-button label="default">默认顺序</el-radio-button>
        <el-radio-button label="temp">按温度</el-radio-button>
        <el-radio-button label="soil">按土壤湿度</el-radio-button>
      </el-radio-group>
      <span class="gd-tip">点击卡片查看大图与完整溯源</span>
    </div>

    <div v-loading="loading" class="gd-grid">
      <div
        v-for="c in shown"
        :key="c.adcode"
        class="gd-card"
        @click="open(c)"
      >
        <div class="gd-thumb">
          <img :src="c.imageSrc" :alt="c.name + '卫星实景'" loading="lazy" />
          <span class="gd-code">{{ c.adcode }}</span>
          <span class="gd-crop">{{ c.cropHint || '作物布局参考' }}</span>
        </div>
        <div class="gd-body">
          <div class="gd-name">{{ c.name }}</div>
          <div class="gd-weather">
            <span class="w-item"><i class="dot temp"></i>{{ fmt(c.weather.temperature) }}℃</span>
            <span class="w-item"><i class="dot hum"></i>{{ c.weather.humidity }}%</span>
            <span class="w-item"><i class="dot wind"></i>{{ fmt(c.weather.windSpeed) }} m/s</span>
            <span class="w-item"><i class="dot rain"></i>{{ fmt(c.weather.precipitation) }} mm</span>
          </div>
          <div class="gd-soil">
            <div class="soil-bar">
              <div class="soil-fill" :style="{ width: soilPct(c) + '%' }"></div>
            </div>
            <span class="soil-text">土壤 {{ soilPct(c) }}%</span>
          </div>
          <div class="gd-foot">
            <span>{{ c.weather.weatherText || '—' }} · {{ (c.weather.time || '').replace('T', ' ') }}</span>
            <span class="gd-link">详情 ›</span>
          </div>
        </div>
      </div>
      <el-empty v-if="!loading && !shown.length" description="没有匹配的地市" />
    </div>

    <div class="gd-source">
      <div class="src-title">数据来源与口径</div>
      <ul>
        <li><b>卫星实景</b>：Esri World Imagery MapServer/export，按各市行政中心取 0.2°×0.2° 范围导出，署名 Esri、Maxar、Earthstar Geographics。仅用于教学演示，转发须保留署名。</li>
        <li><b>气象与土壤</b>：Open-Meteo Forecast API 实时值，许可 CC-BY 4.0；土壤湿度为体积含水量，按田间持水量 0.35 归一化为百分数呈现。</li>
        <li><b>行政边界与中心点</b>：DataV.GeoAtlas 广东省 21 市边界。</li>
        <li><b>未提供字段</b>：耕地面积、产量、播种面积未取得可复核的官方逐市数据，因此系统不写入此类字段，也不做估算填充。</li>
        <li><b>作物标签</b>：来自由公开农业资料整理的产业布局参考，不作为统计口径。</li>
      </ul>
    </div>

    <el-dialog v-model="dialog" :title="current.name + ' · 农田实景证据'" width="920px" top="6vh">
      <div class="dlg-wrap">
        <img class="dlg-img" :src="current.imageSrc" :alt="current.name" />
        <div class="dlg-info">
          <div class="dlg-row"><span>行政区划码</span><b>{{ current.adcode }}</b></div>
          <div class="dlg-row"><span>行政中心</span><b>{{ current.lng }}, {{ current.lat }}</b></div>
          <div class="dlg-row"><span>影像范围</span><b>{{ current.bbox }}</b></div>
          <div class="dlg-row"><span>作物参考</span><b>{{ current.cropHint || '—' }}</b></div>
          <div class="dlg-row"><span>天气</span><b>{{ current.weather.weatherText }} · {{ fmt(current.weather.temperature) }}℃ · 湿度 {{ current.weather.humidity }}%</b></div>
          <div class="dlg-row"><span>降水 / 风速</span><b>{{ fmt(current.weather.precipitation) }} mm / {{ fmt(current.weather.windSpeed) }} m/s</b></div>
          <div class="dlg-row"><span>土壤含水量</span><b>{{ soilPct(current) }}%（原始 {{ current.weather.soilMoisture }} m³/m³）</b></div>
          <div class="dlg-row"><span>观测时刻</span><b>{{ (current.weather.time || '').replace('T', ' ') }}</b></div>
          <div class="dlg-note">{{ current.dataSource }}</div>
        </div>
      </div>
      <template #footer>
        <el-button size="small" @click="dialog = false">关闭</el-button>
        <el-button size="small" type="primary" @click="goTwin">在 3D 孪生中查看</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script>
export default {
  name: 'GuangdongFarmData',
  data() {
    return {
      loading: false,
      keyword: '',
      sortBy: 'default',
      list: [],
      meta: {},
      dialog: false,
      current: { weather: {} }
    }
  },
  computed: {
    shown() {
      const kw = this.keyword.trim()
      let arr = this.list.slice()
      if (kw) {
        arr = arr.filter(c =>
          (c.name || '').includes(kw) ||
          (c.adcode || '').includes(kw) ||
          (c.cropHint || '').includes(kw)
        )
      }
      if (this.sortBy === 'temp') {
        arr.sort((a, b) => (b.weather.temperature || 0) - (a.weather.temperature || 0))
      } else if (this.sortBy === 'soil') {
        arr.sort((a, b) => (b.weather.soilMoisture || 0) - (a.weather.soilMoisture || 0))
      }
      return arr
    },
    avgTemp() {
      return this.avg('temperature', 1)
    },
    avgHumidity() {
      return this.avg('humidity', 0)
    },
    avgSoil() {
      // 与卡片口径一致：按田间持水量 0.35 归一化成百分数，避免把 m³/m³ 当成 %
      const vals = this.list.map(c => this.soilPct(c)).filter(v => v > 0)
      if (!vals.length) return '—'
      return Math.round(vals.reduce((a, b) => a + b, 0) / vals.length)
    },
    rainyCount() {
      return this.list.filter(c => Number(c.weather.precipitation) > 0).length
    }
  },
  created() {
    this.load()
  },
  methods: {
    avg(key, digits) {
      const vals = this.list.map(c => Number(c.weather[key])).filter(v => !isNaN(v))
      if (!vals.length) return '—'
      const v = vals.reduce((a, b) => a + b, 0) / vals.length
      return digits ? v.toFixed(digits) : Math.round(v)
    },
    fmt(v) {
      const n = Number(v)
      return isNaN(n) ? '—' : (Number.isInteger(n) ? n : n.toFixed(1))
    },
    soilPct(c) {
      const raw = Number((c.weather || {}).soilMoisture)
      if (isNaN(raw)) return 0
      return Math.min(100, Math.max(0, Math.round((raw / 0.35) * 100)))
    },
    // 本地安装版与云端版静态目录前缀不同：先试根路径，再试 /app/ 前缀，最后试接口
    // 注意：云端对未知路径会返回 200 的空 JSON，所以必须校验 cities 是否真的存在
    async load() {
      this.loading = true
      const isManifest = d => (d && Array.isArray(d.cities) && d.cities.length ? d : null)
      const isApi = d => (d && d.data && Array.isArray(d.data.cities) && d.data.cities.length ? d.data : null)
      const candidates = [
        { url: '/guangdong/field_evidence.json', pick: isManifest, prefix: '' },
        { url: '/app/guangdong/field_evidence.json', pick: isManifest, prefix: '/app' },
        { url: '/guangdong/cities', pick: isApi, prefix: '' }
      ]
      try {
        for (const item of candidates) {
          try {
            const resp = await fetch(item.url, { cache: 'no-store' })
            if (!resp.ok) continue
            const payload = item.pick(await resp.json())
            if (!payload) continue
            this.meta = payload.meta || {}
            this.list = payload.cities.map(c => ({
              ...c,
              weather: c.weather || {},
              imageSrc: c.image && c.image.startsWith('http') ? c.image : item.prefix + (c.image || '')
            }))
            return
          } catch (e) {
            // 试下一个数据源
          }
        }
        this.$message && this.$message.warning('未取到广东农田数据清单')
      } finally {
        this.loading = false
      }
    },
    open(c) {
      this.current = c
      this.dialog = true
    },
    goTwin() {
      this.$router.push('/farmmap3d')
    },
    openDoc() {
      window.open('https://github.com/lemonbaby2/agri-smart-platform/blob/main/docs/广东省真实数据源说明.md', '_blank')
    }
  }
}
</script>

<style scoped>
.gd-page {
  padding: 18px 22px 28px;
  background: #f6f9f7;
  min-height: calc(100vh - 60px);
}
.gd-hero {
  display: flex;
  justify-content: space-between;
  gap: 18px;
  background: linear-gradient(120deg, #ffffff 0%, #eef7f1 100%);
  border: 1px solid #e2ede6;
  border-radius: 14px;
  padding: 20px 22px;
}
.gd-title {
  margin: 0 0 8px;
  font-size: 22px;
  color: #12352a;
  display: flex;
  align-items: center;
  gap: 10px;
}
.gd-tag {
  font-size: 12px;
  font-weight: 500;
  color: #047857;
  background: #d9f3e4;
  border-radius: 999px;
  padding: 3px 10px;
}
.gd-sub {
  margin: 0 0 12px;
  color: #4b6b5c;
  font-size: 13px;
  line-height: 1.7;
  max-width: 880px;
}
.gd-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
.gd-meta span {
  font-size: 12px;
  color: #5d7a6c;
  background: #fff;
  border: 1px solid #e2ede6;
  border-radius: 6px;
  padding: 3px 9px;
}
.gd-hero-side {
  display: flex;
  flex-direction: column;
  gap: 8px;
  min-width: 150px;
}
.gd-kpis {
  display: grid;
  grid-template-columns: repeat(5, 1fr);
  gap: 12px;
  margin: 14px 0;
}
.gd-kpi {
  background: #fff;
  border: 1px solid #e6efea;
  border-radius: 12px;
  padding: 14px 16px;
}
.k-num {
  font-size: 24px;
  font-weight: 700;
  color: #0f766e;
}
.k-num small {
  font-size: 13px;
  margin-left: 2px;
  color: #64748b;
}
.k-label {
  font-size: 12px;
  color: #6b7f74;
  margin-top: 4px;
}
.gd-toolbar {
  display: flex;
  align-items: center;
  gap: 12px;
  margin: 6px 0 12px;
}
.gd-tip {
  font-size: 12px;
  color: #8aa096;
}
.gd-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(268px, 1fr));
  gap: 14px;
}
.gd-card {
  background: #fff;
  border: 1px solid #e6efea;
  border-radius: 12px;
  overflow: hidden;
  cursor: pointer;
  transition: box-shadow .18s, transform .18s;
}
.gd-card:hover {
  box-shadow: 0 8px 20px rgba(16, 74, 54, .10);
  transform: translateY(-2px);
}
.gd-thumb {
  position: relative;
  height: 148px;
  background: #dfe9e3;
}
.gd-thumb img {
  width: 100%;
  height: 100%;
  object-fit: cover;
  display: block;
}
.gd-code {
  position: absolute;
  left: 8px;
  top: 8px;
  background: rgba(6, 46, 34, .72);
  color: #fff;
  font-size: 11px;
  padding: 2px 7px;
  border-radius: 4px;
}
.gd-crop {
  position: absolute;
  right: 8px;
  bottom: 8px;
  background: rgba(255, 255, 255, .92);
  color: #065f46;
  font-size: 11px;
  padding: 2px 7px;
  border-radius: 4px;
}
.gd-body {
  padding: 12px 14px 10px;
}
.gd-name {
  font-size: 15px;
  font-weight: 600;
  color: #17352a;
  margin-bottom: 8px;
}
.gd-weather {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  font-size: 12px;
  color: #4b6b5c;
}
.w-item {
  display: inline-flex;
  align-items: center;
  gap: 4px;
}
.dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  display: inline-block;
}
.dot.temp { background: #ef4444; }
.dot.hum { background: #3b82f6; }
.dot.wind { background: #8b5cf6; }
.dot.rain { background: #0ea5e9; }
.gd-soil {
  display: flex;
  align-items: center;
  gap: 8px;
  margin: 9px 0 8px;
}
.soil-bar {
  flex: 1;
  height: 6px;
  background: #eef2f0;
  border-radius: 3px;
  overflow: hidden;
}
.soil-fill {
  height: 100%;
  background: linear-gradient(90deg, #34d399, #0f766e);
}
.soil-text {
  font-size: 11px;
  color: #557a68;
  white-space: nowrap;
}
.gd-foot {
  display: flex;
  justify-content: space-between;
  align-items: center;
  font-size: 11px;
  color: #8aa096;
  border-top: 1px dashed #eef2f0;
  padding-top: 7px;
}
.gd-link { color: #0f766e; }
.gd-source {
  margin-top: 18px;
  background: #fff;
  border: 1px solid #e6efea;
  border-radius: 12px;
  padding: 16px 20px;
}
.src-title {
  font-size: 14px;
  font-weight: 600;
  color: #17352a;
  margin-bottom: 8px;
}
.gd-source ul {
  margin: 0;
  padding-left: 18px;
  color: #4b6b5c;
  font-size: 12px;
  line-height: 1.9;
}
.dlg-wrap {
  display: flex;
  gap: 16px;
}
.dlg-img {
  width: 520px;
  height: 390px;
  object-fit: cover;
  border-radius: 10px;
  border: 1px solid #e6efea;
}
.dlg-info {
  flex: 1;
  display: flex;
  flex-direction: column;
  gap: 9px;
}
.dlg-row {
  display: flex;
  justify-content: space-between;
  gap: 10px;
  font-size: 12px;
  color: #4b6b5c;
  border-bottom: 1px dashed #eef2f0;
  padding-bottom: 6px;
}
.dlg-row b {
  color: #17352a;
  font-weight: 600;
  text-align: right;
}
.dlg-note {
  font-size: 11px;
  color: #8aa096;
  line-height: 1.7;
}
@media (max-width: 1100px) {
  .gd-kpis { grid-template-columns: repeat(2, 1fr); }
  .dlg-wrap { flex-direction: column; }
  .dlg-img { width: 100%; height: 240px; }
}

/* ---------- 手机端（<=768px）：竖排、单列、字号收敛 ---------- */
@media (max-width: 768px) {
  .gd-page {
    padding: 10px 10px 18px;
    min-height: auto;
  }
  .gd-hero {
    flex-direction: column;
    gap: 12px;
    padding: 14px;
  }
  .gd-hero-main {
    width: 100%;
    min-width: 0;
  }
  .gd-title {
    font-size: 19px !important;
    line-height: 1.4 !important;
    flex-wrap: wrap;
    gap: 8px;
  }
  .gd-title .gd-tag {
    font-size: 11px;
  }
  .gd-sub {
    font-size: 12px;
    line-height: 1.65;
  }
  .gd-meta span {
    font-size: 11px;
  }
  .gd-hero-side {
    flex-direction: row;
    flex-wrap: wrap;
    min-width: 0;
    width: 100%;
    gap: 8px;
  }
  .gd-hero-side .el-button {
    flex: 1 1 auto;
    margin-left: 0 !important;
  }
  .gd-kpis {
    grid-template-columns: repeat(2, 1fr);
    gap: 8px;
    margin: 10px 0;
  }
  .gd-kpi {
    padding: 10px 12px;
  }
  .k-num {
    font-size: 20px;
  }
  .k-label {
    font-size: 11px;
  }
  .gd-toolbar {
    flex-wrap: wrap;
    gap: 8px;
  }
  .gd-toolbar .el-input {
    width: 100% !important;
  }
  .gd-toolbar .el-select {
    flex: 1 1 46%;
  }
  .gd-grid {
    grid-template-columns: 1fr;
    gap: 10px;
  }
  .gd-thumb {
    height: 170px;
  }
  .gd-source {
    padding: 12px;
    font-size: 11px;
  }
  .dlg-wrap {
    flex-direction: column;
  }
  .dlg-img {
    width: 100%;
    height: 210px;
  }
}
</style>
