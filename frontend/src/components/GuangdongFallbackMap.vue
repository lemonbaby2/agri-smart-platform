<template>
  <div class="gd-map">
    <div class="gd-map-head">
      <span class="gd-title">广东省 · 21 地市地块分布（公开边界数据）</span>
      <span class="gd-sub">DataV.GeoAtlas 行政边界 + Open-Meteo 实测气象｜无需地图 Key</span>
    </div>
    <svg :viewBox="`0 0 ${width} ${height}`" class="gd-svg" preserveAspectRatio="xMidYMid meet">
      <defs>
        <linearGradient id="gdSea" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stop-color="#e8f6ff"/>
          <stop offset="100%" stop-color="#cfe8f7"/>
        </linearGradient>
        <filter id="gdGlow" x="-30%" y="-30%" width="160%" height="160%">
          <feGaussianBlur stdDeviation="4" result="blur"/>
          <feMerge><feMergeNode in="blur"/><feMergeNode in="SourceGraphic"/></feMerge>
        </filter>
      </defs>
      <rect :width="width" :height="height" fill="url(#gdSea)"/>

      <g v-for="(p, i) in paths" :key="p.adcode">
        <path
          :d="p.d"
          :fill="p.color"
          stroke="#ffffff"
          stroke-width="1.6"
          class="gd-city"
          @click="$emit('city', p)"
        />
        <text :x="p.labelX" :y="p.labelY" class="gd-city-label" @click="$emit('city', p)">{{ p.short }}</text>
      </g>

      <!-- 地块标记：按农业墒情着色 -->
      <g v-for="(m, i) in markers" :key="'m'+i" class="gd-marker" @click="$emit('farm', m.farm)">
        <circle :cx="m.x" :cy="m.y" r="9" fill="#ffffff" opacity="0.92"/>
        <circle :cx="m.x" :cy="m.y" r="6.5" :fill="m.color" filter="url(#gdGlow)"/>
        <text :x="m.x" :y="m.y + 3" class="gd-marker-text">{{ i + 1 }}</text>
        <title>{{ m.farm.farm }}｜{{ m.farm.crop }}｜{{ m.farm.temperature }}℃</title>
      </g>

      <!-- 省略的外岛提示（海南/南海诸岛不在广东范围，按国标不绘制） -->
    </svg>
    <div class="gd-legend">
      <span><i class="dot ok"></i>墒情正常</span>
      <span><i class="dot warn"></i>偏湿/偏干</span>
      <span><i class="dot alert"></i>异常</span>
      <span class="gd-count">共 {{ markers.length }} 块</span>
    </div>
  </div>
</template>

<script>
import geo from '@/assets/geo/guangdong.json'

const W = 900
const H = 760

export default {
  name: 'GuangdongFallbackMap',
  props: {
    farms: { type: Array, default: () => [] }
  },
  emits: ['city', 'farm'],
  data() {
    return { width: W, height: H }
  },
  computed: {
    geoFeatures() {
      return (geo.features || []).filter(f => {
        const ad = String(f.properties.adcode || '')
        return ad.startsWith('44')
      })
    },
    bounds() {
      let minX = Infinity, minY = Infinity, maxX = -Infinity, maxY = -Infinity
      const walk = (c) => {
        if (typeof c[0] === 'number') {
          const [x, y] = c
          if (x < minX) minX = x
          if (x > maxX) maxX = x
          if (y < minY) minY = y
          if (y > maxY) maxY = y
        } else {
          c.forEach(walk)
        }
      }
      this.geoFeatures.forEach(f => walk(f.geometry.coordinates))
      return { minX, minY, maxX, maxY }
    },
    paths() {
      const b = this.bounds
      const sx = (b.maxX - b.minX) || 1
      const sy = (b.maxY - b.minY) || 1
      const scale = Math.min((W - 90) / sx, (H - 90) / sy)
      const ox = (W - sx * scale) / 2
      const oy = (H - sy * scale) / 2
      this._proj = (lng, lat) => [
        ox + (lng - b.minX) * scale,
        H - (oy + (lat - b.minY) * scale)
      ]
      return this.geoFeatures.map((f, i) => {
        const p = f.properties
        // MultiPolygon 是 polygon → ring → point 三层；Polygon 是 ring → point 两层。
        // 统一拍平成 ring 列表，避免把 ring 当 point 导致 NaN。
        const polygons = f.geometry.type === 'Polygon'
          ? [f.geometry.coordinates]
          : (f.geometry.coordinates || [])
        const rings = []
        polygons.forEach(poly => (poly || []).forEach(ring => rings.push(ring)))
        const d = rings.map(ring => ring.map((pt, j) => {
          const [x, y] = this._proj(pt[0], pt[1])
          return `${j ? 'L' : 'M'}${x.toFixed(1)},${y.toFixed(1)}`
        }).join(' ') + ' Z').join(' ')
        const c = p.center || [0, 0]
        const [lx, ly] = this._proj(c[0], c[1])
        const colors = ['#d9f0d3', '#cfe8c8', '#e3f3dd', '#c7e6c0', '#d6edd0']
        return {
          adcode: String(p.adcode),
          name: p.name,
          short: String(p.name).replace(/[市区县]$/, ''),
          d,
          labelX: lx,
          labelY: ly,
          color: colors[i % colors.length]
        }
      })
    },
    markers() {
      if (!this._proj) return []
      return this.farms.map(farm => {
        let lng = Number(farm.center_lng || farm.centerLng)
        let lat = Number(farm.center_lat || farm.centerLat)
        if (!lng || !lat) {
          const city = (farm.district || '').replace(/[市区县]$/, '')
          const f = this.geoFeatures.find(x => String(x.properties.name).includes(city))
          if (f) { [lng, lat] = f.properties.center }
        }
        if (!lng || !lat) return null
        const [x, y] = this._proj(lng, lat)
        const soil = Number(farm.soilhumidity) || 0
        const color = soil < 25 ? '#ef4444' : soil > 85 ? '#f59e0b' : '#10b981'
        return { x, y, farm, color }
      }).filter(Boolean)
    }
  }
}
</script>

<style scoped>
.gd-map {
  position: absolute;
  inset: 0;
  display: flex;
  flex-direction: column;
  background: #eaf6ff;
  overflow: hidden;
}
.gd-map-head {
  flex: none;
  padding: 14px 26px 0;
  display: flex;
  flex-direction: column;
  gap: 2px;
}
.gd-title { font-size: 19px; font-weight: 800; color: #0f5132; }
.gd-sub { font-size: 12px; color: #4b7a68; }
.gd-svg { flex: 1; width: 100%; min-height: 0; }
.gd-city { cursor: pointer; transition: filter .2s, opacity .2s; }
.gd-city:hover { filter: brightness(0.93); }
.gd-city-label { font-size: 13px; fill: #24503e; font-weight: 700; text-anchor: middle; cursor: pointer; pointer-events: none; }
.gd-marker { cursor: pointer; }
.gd-marker:hover circle:nth-child(2) { r: 9; }
.gd-marker-text { font-size: 9px; fill: #fff; text-anchor: middle; font-weight: 800; pointer-events: none; }
.gd-legend {
  position: absolute;
  left: 26px;
  bottom: 18px;
  display: flex;
  gap: 14px;
  align-items: center;
  padding: 8px 14px;
  background: rgba(255,255,255,.9);
  border-radius: 20px;
  font-size: 12px;
  color: #375a4a;
  box-shadow: 0 3px 12px rgba(0,0,0,.06);
}
.gd-legend span { display: inline-flex; align-items: center; gap: 5px; }
.dot { width: 8px; height: 8px; border-radius: 50%; display: inline-block; }
.dot.ok { background: #10b981; }
.dot.warn { background: #f59e0b; }
.dot.alert { background: #ef4444; }
.gd-count { font-weight: 700; border-left: 1px solid #d5e5dc; padding-left: 12px; }
</style>
