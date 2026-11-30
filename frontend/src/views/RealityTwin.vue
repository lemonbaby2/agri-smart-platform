<template>
  <div class="reality-twin">
    <!-- ===== 顶部工具条 ===== -->
    <div class="twin-bar">
      <div class="bar-left">
        <div class="bar-title">
          <span class="dot-360">360°</span>
          农场实景孪生
        </div>
        <el-select
          v-model="currentSceneId"
          size="small"
          placeholder="选择我的实景农场"
          class="scene-select"
          @change="onSelectScene"
        >
          <el-option v-for="s in myScenes" :key="s.id" :label="s.title" :value="s.id" />
        </el-select>
      </div>
      <div class="bar-right">
        <el-button size="small" icon="el-icon-plus" @click="openWizard()">新建环拍场景</el-button>
        <el-button size="small" :disabled="!scene" @click="shareScene">分享</el-button>
        <el-button size="small" type="primary" :disabled="!scene" @click="openWizard(scene)">编辑</el-button>
      </div>
    </div>

    <div class="twin-body">
      <!-- ===== 3D 视口 ===== -->
      <div class="viewer-wrap">
        <div ref="viewer" class="viewer" @mousedown="onDown" @touchstart="onDown">
          <!-- 热点层 -->
          <div class="hotspot-layer">
            <div
              v-for="(h, i) in hotspotEls"
              :key="i"
              class="hotspot"
              :style="{ left: h.x + 'px', top: h.y + 'px', opacity: h.visible ? 1 : 0 }"
              @click.stop="activeHotspot = h.data"
              @mousedown.stop
              @touchstart.stop
            >
              <span class="hs-dot"></span>
              <span class="hs-label">{{ h.data.hotspotLabel || h.data.caption || ('方位 ' + (i + 1)) }}</span>
            </div>
          </div>

          <div v-if="!scene" class="viewer-empty">
            <div class="ve-icon">◍</div>
            <h3>还没有实景农场</h3>
            <p>举起手机站在地中间，绕一圈按顺序拍 8~12 张照片（每张转 30°~45°），上传后即可生成可旋转的 360° 农场实景。</p>
            <el-button type="primary" @click="openWizard()">开始采集</el-button>
          </div>
        </div>

        <div class="viewer-tools">
          <span class="vt-hint">按住拖动旋转 · 滚轮缩放视野</span>
          <span class="vt-btn" :class="{ on: autoRotate }" @click="toggleAutoRotate">
            {{ autoRotate ? '停止自转' : '自动巡检' }}
          </span>
          <span class="vt-btn" @click="resetView">复位</span>
          <span class="vt-btn" v-if="scene" @click="fullscreen">全屏</span>
        </div>

        <!-- 热点详情 -->
        <div v-if="activeHotspot" class="hs-panel">
          <div class="hsp-head">
            <span>{{ activeHotspot.hotspotLabel || activeHotspot.caption || '现场标注' }}</span>
            <span class="hsp-close" @click="activeHotspot = null">×</span>
          </div>
          <p class="hsp-note">{{ activeHotspot.hotspotNote || '未填写备注' }}</p>
          <img v-if="activeHotspot.url" :src="mediaUrl(activeHotspot.url)" class="hsp-img" />
        </div>
      </div>

      <!-- ===== 右侧信息 ===== -->
      <div class="info-col">
        <div class="info-card" v-if="scene">
          <div class="ic-title">{{ scene.title }}</div>
          <div class="ic-meta">
            <span>{{ scene.location || '未标注位置' }}</span>
            <span v-if="scene.crop">· {{ scene.crop }}</span>
          </div>
          <p class="ic-desc" v-if="scene.description">{{ scene.description }}</p>
          <div class="ic-stats">
            <div><b>{{ scene.photoCount }}</b><span>环拍张数</span></div>
            <div><b>{{ scene.viewCount }}</b><span>被参观</span></div>
            <div><b>{{ (scene.photos || []).length }}</b><span>可看点</span></div>
          </div>
          <div class="ic-owner">
            <span class="owner-avatar">{{ (scene.author && scene.author.nickname || '农').slice(0, 1) }}</span>
            <div class="owner-info">
              <div>{{ scene.author && scene.author.nickname }}</div>
              <div class="owner-sub">ID {{ scene.author && scene.author.uid }} · {{ scene.createTime }} 采集</div>
            </div>
          </div>
          <div class="ic-share" v-if="scene.shareCode">
            分享码 <b>{{ scene.shareCode }}</b>
            <el-button link size="small" @click="copyShareCode">复制</el-button>
          </div>
          <div class="ic-share" v-if="scene.isPublic === 0">
            <el-tag size="small" type="warning">仅好友可见</el-tag>
          </div>
        </div>

        <div class="info-card">
          <div class="ic-title small">环拍序列（点击跳转方位）</div>
          <div class="photo-strip">
            <div
              v-for="(p, i) in (scene ? scene.photos : [])"
              :key="i"
              class="strip-item"
              :class="{ active: activeIndex === i }"
              @click="lookAt(i)"
            >
              <img :src="mediaUrl(p.url)" />
              <span class="strip-idx">{{ i + 1 }}</span>
            </div>
            <div v-if="!scene || !scene.photos || !scene.photos.length" class="strip-empty">
              上传环拍照片后，这里会按拍摄顺序排列
            </div>
          </div>
        </div>

        <div class="info-card" v-if="scene && scene.relatedPosts && scene.relatedPosts.length">
          <div class="ic-title small">关于这块地的心得</div>
          <div v-for="p in scene.relatedPosts" :key="p.id" class="rel-post">
            <div class="rp-text">{{ p.content }}</div>
            <div class="rp-time">{{ p.createTime }}</div>
          </div>
        </div>

        <div class="info-card tip-card">
          <div class="ic-title small">采集要点</div>
          <ul class="tip-list">
            <li>站在地块中心，手机保持水平，绕自身转一圈顺时针连拍</li>
            <li>相邻两张重叠 30% 以上，天地线不要大幅上下移动</li>
            <li>想标注病虫害/设施，就在对应那张照片里写清位置</li>
            <li>一张 2:1 全景图也可以直接上传，系统会自动铺成整球</li>
          </ul>
        </div>
      </div>
    </div>

    <!-- ===== 采集向导 ===== -->
    <el-dialog
      v-model="wizardVisible"
      :title="form.id ? '编辑实景场景' : '新建环拍场景'"
      width="760px"
      top="5vh"
      destroy-on-close
    >
      <div class="wiz">
        <div class="wiz-row">
          <div class="wiz-field">
            <label>场景名称</label>
            <el-input v-model="form.title" placeholder="如：3号棚番茄试验区" />
          </div>
          <div class="wiz-field">
            <label>位置</label>
            <el-input v-model="form.location" placeholder="如：广州增城基地东区" />
          </div>
        </div>
        <div class="wiz-row">
          <div class="wiz-field">
            <label>作物</label>
            <el-input v-model="form.crop" placeholder="如：番茄 / 水稻 / 柑橘" />
          </div>
          <div class="wiz-field">
            <label>可见范围</label>
            <el-radio-group v-model="form.isPublic">
              <el-radio :value="true">公开</el-radio>
              <el-radio :value="false">仅好友</el-radio>
            </el-radio-group>
          </div>
        </div>
        <div class="wiz-field">
          <label>场景说明</label>
          <el-input v-model="form.description" type="textarea" :rows="2" placeholder="这块地种了什么、什么阶段、有什么问题" />
        </div>

        <div class="wiz-field">
          <label>环拍照片（按顺时针拍摄顺序上传）</label>
          <el-upload
            :http-request="uploadPhoto"
            :show-file-list="false"
            multiple
            accept="image/*"
          >
            <el-button :loading="uploading">选择照片上传（可多选）</el-button>
          </el-upload>
          <div class="wiz-hint">已上传 {{ form.photos.length }} 张，建议 8~12 张；1 张 2:1 全景图也可直接使用。</div>
        </div>

        <div class="photo-edit-list" v-if="form.photos.length">
          <div v-for="(p, i) in form.photos" :key="i" class="pe-item">
            <img :src="mediaUrl(p.url)" class="pe-img" />
            <div class="pe-body">
              <div class="pe-title">
                第 {{ i + 1 }} 张 · 方位 {{ p.angleDeg }}°
                <span class="pe-ops">
                  <el-button link size="small" :disabled="i === 0" @click="movePhoto(i, -1)">前移</el-button>
                  <el-button link size="small" :disabled="i === form.photos.length - 1" @click="movePhoto(i, 1)">后移</el-button>
                  <el-button link size="small" type="danger" @click="removePhoto(i)">删除</el-button>
                </span>
              </div>
              <div class="pe-inputs">
                <el-input v-model="p.caption" size="small" placeholder="这张拍到了什么" />
                <el-input v-model="p.hotspotLabel" size="small" placeholder="热点名称（可选）" />
                <el-input v-model="p.hotspotNote" size="small" placeholder="热点说明（病虫害/设施/长势）" />
              </div>
            </div>
          </div>
        </div>
      </div>
      <template #footer>
        <el-button @click="wizardVisible = false">取消</el-button>
        <el-button type="primary" :loading="saving" :disabled="form.photos.length === 0" @click="saveScene">
          生成 360° 实景
        </el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script>
import * as THREE from 'three'
import { getStoredUser } from '@/utils/authStorage'

const RADIUS = 500
const SEG_THETA = 48
const SEG_PHI = 32

export default {
  name: 'RealityTwin',
  data() {
    return {
      myScenes: [],
      currentSceneId: null,
      scene: null,
      activeIndex: 0,
      activeHotspot: null,
      hotspotEls: [],
      autoRotate: true,
      wizardVisible: false,
      saving: false,
      uploading: false,
      form: this.blankForm()
    }
  },
  mounted() {
    this._three = { scene: null, camera: null, renderer: null, meshes: [], frame: null, textures: [] }
    this._view = { lon: 0, lat: 0, fov: 78, dragging: false, sx: 0, sy: 0, slon: 0, slat: 0 }
    this._bindMove = (e) => this.onMove(e)
    this._bindUp = () => this.onUp()
    this._bindWheel = (e) => this.onWheel(e)
    window.addEventListener('mousemove', this._bindMove)
    window.addEventListener('mouseup', this._bindUp)
    window.addEventListener('touchmove', this._bindMove, { passive: false })
    window.addEventListener('touchend', this._bindUp)
    this.loadMyScenes()
  },
  beforeUnmount() {
    window.removeEventListener('mousemove', this._bindMove)
    window.removeEventListener('mouseup', this._bindUp)
    window.removeEventListener('touchmove', this._bindMove)
    window.removeEventListener('touchend', this._bindUp)
    if (this._three && this._three.frame) cancelAnimationFrame(this._three.frame)
    this.disposeThree()
  },
  methods: {
    blankForm() {
      return { id: null, title: '', location: '', crop: '', description: '', isPublic: true, photos: [] }
    },
    mediaUrl(u) {
      if (!u) return ''
      if (!/^https?:/i.test(u)) return u
      try {
        const url = new URL(u)
        // 统一成同源相对路径：后端返回的绝对地址里域名可能是 localhost / 内网 IP，
        // 手机、127.0.0.1 或反向代理域名访问时会造成跨域，WebGL 纹理直接被 CORS 拦掉。
        if (url.pathname.indexOf('/file/') === 0) {
          const devPort = ['5173', '3000', '8080'].indexOf(window.location.port) >= 0 &&
            (window.location.hostname === 'localhost' || window.location.hostname === '127.0.0.1')
          if (!devPort) return window.location.origin + url.pathname
        }
      } catch (e) { /* ignore */ }
      return u
    },

    // ------------------------------------------------ 数据
    async loadMyScenes() {
      try {
        const res = await this.request.get('/community/scene/list', { params: { scope: 'mine' } })
        if (res.code === '200') this.myScenes = res.data || []
      } catch (e) { /* 静默 */ }
      const queryId = parseInt(this.$route.query.scene, 10)
      if (queryId) {
        this.currentSceneId = queryId
        this.loadScene(queryId)
      } else if (this.myScenes.length) {
        this.currentSceneId = this.myScenes[0].id
        this.loadScene(this.myScenes[0].id)
      }
    },
    async loadScene(id) {
      try {
        const res = await this.request.get('/community/scene/' + id)
        if (res.code === '200') {
          this.scene = res.data
          this.activeHotspot = null
          this.$nextTick(() => this.buildPanorama())
          this.request.post('/community/scene/' + id + '/view').catch(() => {})
        } else {
          this.$message.error(res.msg || '场景加载失败')
        }
      } catch (e) {
        this.$message.error('场景加载失败')
      }
    },
    onSelectScene(id) {
      this.currentSceneId = id
      this.loadScene(id)
    },

    // ------------------------------------------------ Three.js 全景
    buildPanorama() {
      const photos = (this.scene && this.scene.photos) || []
      const container = this.$refs.viewer
      if (!container) return
      this.disposeThree()
      if (!photos.length) return

      const w = container.clientWidth || 800
      const h = container.clientHeight || 520

      const scene3 = new THREE.Scene()
      scene3.background = new THREE.Color(0x0b1220)

      // 天空-地面渐变底球：环拍照片的垂直视角通常小于 180°，
      // 上下会留出空白。铺一层渐变，观感更像真实户外而不是黑洞。
      const bgCanvas = document.createElement('canvas')
      bgCanvas.width = 16
      bgCanvas.height = 256
      const bgCtx = bgCanvas.getContext('2d')
      const bgGrad = bgCtx.createLinearGradient(0, 0, 0, 256)
      bgGrad.addColorStop(0, '#7fa9cf')
      bgGrad.addColorStop(0.42, '#cfe4f2')
      bgGrad.addColorStop(0.5, '#e8f1f5')
      bgGrad.addColorStop(0.52, '#6f7f5c')
      bgGrad.addColorStop(1, '#2f3a26')
      bgCtx.fillStyle = bgGrad
      bgCtx.fillRect(0, 0, 16, 256)
      const bgTex = new THREE.CanvasTexture(bgCanvas)
      bgTex.colorSpace = THREE.SRGBColorSpace
      const bgGeo = new THREE.SphereGeometry(RADIUS * 1.04, 40, 24)
      bgGeo.scale(-1, 1, 1)
      scene3.add(new THREE.Mesh(bgGeo, new THREE.MeshBasicMaterial({ map: bgTex })))

      const camera = new THREE.PerspectiveCamera(this._view.fov, w / h, 0.1, 2000)
      camera.position.set(0, 0, 0.01)
      const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: false })
      renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2))
      renderer.setSize(w, h)
      renderer.outputColorSpace = THREE.SRGBColorSpace
      container.insertBefore(renderer.domElement, container.firstChild)

      Object.assign(this._three, { scene: scene3, camera, renderer, meshes: [], textures: [] })

      const loader = new THREE.TextureLoader()
      loader.setCrossOrigin('anonymous')
      const seg = photos.length
      const thetaLen = (Math.PI * 2) / seg

      photos.forEach((p, i) => {
        const url = this.mediaUrl(p.url)
        loader.load(url, (tex) => {
          tex.colorSpace = THREE.SRGBColorSpace
          tex.anisotropy = 8
          this._three.textures.push(tex)
          const img = tex.image || {}
          const aspect = (img.width && img.height) ? img.width / img.height : 2
          // 水平覆盖角 = 分片角；垂直覆盖角按宽高比反推，再放大 12% 收掉接缝黑边
          let phiLen = (thetaLen / aspect) * 1.12
          phiLen = Math.min(Math.PI, Math.max(0.2, phiLen))
          const phiStart = (Math.PI - phiLen) / 2
          const geo = new THREE.SphereGeometry(RADIUS, SEG_THETA, SEG_PHI, i * thetaLen, thetaLen, phiStart, phiLen)
          geo.scale(-1, 1, 1)
          geo.computeBoundingSphere()
          const mat = new THREE.MeshBasicMaterial({ map: tex })
          const mesh = new THREE.Mesh(geo, mat)
          scene3.add(mesh)
          this._three.meshes[i] = mesh
          this.updateHotspots()
        }, undefined, () => {
          // 图片加载失败：给一个灰面，避免整块黑洞
          const geo = new THREE.SphereGeometry(RADIUS, 24, 16, i * thetaLen, thetaLen)
          geo.scale(-1, 1, 1)
          geo.computeBoundingSphere()
          const mesh = new THREE.Mesh(geo, new THREE.MeshBasicMaterial({ color: 0x1e293b }))
          scene3.add(mesh)
          this._three.meshes[i] = mesh
        })
      })

      this.hotspotEls = photos.map((p, i) => ({
        x: -999,
        y: -999,
        visible: false,
        data: p,
        angle: i * thetaLen + thetaLen / 2
      }))

      this._view.lon = 0
      this._view.lat = 0
      this.activeIndex = 0

      this.rendererEl = renderer.domElement
      renderer.domElement.addEventListener('wheel', this._bindWheel, { passive: false })
      this.animate()
    },
    animate() {
      const t = this._three
      if (!t || !t.renderer) return
      t.frame = requestAnimationFrame(() => this.animate())
      if (this.autoRotate && !this._view.dragging) {
        this._view.lon += 0.06
      }
      this.applyCamera()
      t.renderer.render(t.scene, t.camera)
      this.updateHotspots()
    },
    applyCamera() {
      const t = this._three
      if (!t || !t.camera) return
      const lon = THREE.MathUtils.degToRad(this._view.lon)
      const lat = THREE.MathUtils.degToRad(Math.max(-85, Math.min(85, this._view.lat)))
      const target = new THREE.Vector3(
        Math.sin(lon) * Math.cos(lat),
        Math.sin(lat),
        -Math.cos(lon) * Math.cos(lat)
      )
      t.camera.fov = this._view.fov
      t.camera.updateProjectionMatrix()
      t.camera.lookAt(target)
    },
    updateHotspots() {
      const t = this._three
      const container = this.$refs.viewer
      if (!t || !t.camera || !container || !this.hotspotEls.length) return
      const w = container.clientWidth
      const h = container.clientHeight
      this.hotspotEls.forEach((hs, i) => {
        // 用分片几何的实际球心方向定位热点，保证热点永远落在对应照片中央
        let dir
        const mesh = t.meshes[i]
        if (mesh && mesh.geometry && mesh.geometry.boundingSphere) {
          dir = mesh.geometry.boundingSphere.center.clone().normalize()
        } else {
          const a = hs.angle
          dir = new THREE.Vector3(Math.sin(a), 0, -Math.cos(a))
        }
        const v = dir.multiplyScalar(RADIUS * 0.94)
        v.y = 20
        const p = v.project(t.camera)
        const behind = p.z > 1
        hs.x = (p.x * 0.5 + 0.5) * w
        hs.y = (-p.y * 0.5 + 0.5) * h
        hs.visible = !behind && hs.x > 0 && hs.x < w && hs.y > 0 && hs.y < h
      })
    },
    lookAt(i) {
      const photos = (this.scene && this.scene.photos) || []
      if (!photos.length) return
      const seg = photos.length
      const deg = (i * 360) / seg
      this._view.lon = deg
      this._view.lat = 0
      this.activeIndex = i
      this.autoRotate = false
      const p = photos[i]
      if (p && (p.hotspotLabel || p.hotspotNote)) this.activeHotspot = p
    },
    resetView() {
      this._view.lon = 0
      this._view.lat = 0
      this._view.fov = 78
      this.activeHotspot = null
    },
    toggleAutoRotate() {
      this.autoRotate = !this.autoRotate
    },
    fullscreen() {
      const el = this.$refs.viewer
      if (!el) return
      if (el.requestFullscreen) el.requestFullscreen()
      else if (el.webkitRequestFullscreen) el.webkitRequestFullscreen()
    },
    disposeThree() {
      const t = this._three
      if (!t) return
      if (t.frame) cancelAnimationFrame(t.frame)
      if (t.meshes) {
        t.meshes.forEach(m => {
          if (m.geometry) m.geometry.dispose()
          if (m.material) m.material.dispose()
        })
      }
      if (t.textures) t.textures.forEach(tex => tex.dispose && tex.dispose())
      if (t.renderer) {
        const el = t.renderer.domElement
        if (el && el.parentNode) el.parentNode.removeChild(el)
        t.renderer.dispose()
      }
      this._three = { scene: null, camera: null, renderer: null, meshes: [], frame: null, textures: [] }
    },
    onWindowResize() {
      const container = this.$refs.viewer
      const t = this._three
      if (!container || !t || !t.renderer || !t.camera) return
      const w = container.clientWidth
      const h = container.clientHeight
      t.camera.aspect = w / h
      t.camera.updateProjectionMatrix()
      t.renderer.setSize(w, h)
    },

    // ------------------------------------------------ 交互
    onDown(e) {
      this._view.dragging = true
      const p = e.touches ? e.touches[0] : e
      this._view.sx = p.clientX
      this._view.sy = p.clientY
      this._view.slon = this._view.lon
      this._view.slat = this._view.lat
    },
    onMove(e) {
      if (!this._view.dragging) return
      if (e.cancelable) e.preventDefault()
      const p = e.touches ? e.touches[0] : e
      const dx = p.clientX - this._view.sx
      const dy = p.clientY - this._view.sy
      this._view.lon = this._view.slon + dx * 0.14
      this._view.lat = Math.max(-80, Math.min(80, this._view.slat + dy * 0.12))
    },
    onUp() {
      this._view.dragging = false
    },
    onWheel(e) {
      e.preventDefault()
      this._view.fov = Math.max(35, Math.min(100, this._view.fov + (e.deltaY > 0 ? 3 : -3)))
    },

    // ------------------------------------------------ 采集向导
    openWizard(scene) {
      if (scene) {
        this.form = {
          id: scene.id,
          title: scene.title,
          location: scene.location || '',
          crop: scene.crop || '',
          description: scene.description || '',
          isPublic: scene.isPublic === 1 || scene.isPublic === true,
          photos: (scene.photos || []).map(p => ({
            url: p.url,
            caption: p.caption || '',
            hotspotLabel: p.hotspotLabel || '',
            hotspotNote: p.hotspotNote || '',
            angleDeg: p.angleDeg || 0
          }))
        }
      } else {
        this.form = this.blankForm()
        const user = getStoredUser() || {}
        this.form.location = user.address || ''
      }
      this.wizardVisible = true
    },
    reindexAngles() {
      const n = this.form.photos.length
      this.form.photos.forEach((p, i) => { p.angleDeg = Math.round((i * 360) / Math.max(n, 1)) })
    },
    uploadPhoto(option) {
      const fd = new FormData()
      fd.append('file', option.file)
      const stored = getStoredUser() || {}
      const token = stored.token || ''
      this.uploading = true
      return this.request.post('/file/upload', fd, {
        headers: { 'Content-Type': 'multipart/form-data', token, Authorization: token ? 'Bearer ' + token : '' }
      }).then(res => {
        if (res.code === '200') {
          this.form.photos.push({ url: res.data, caption: '', hotspotLabel: '', hotspotNote: '', angleDeg: 0 })
          this.reindexAngles()
          option.onSuccess && option.onSuccess(res)
        } else {
          this.$message.error(res.msg || '上传失败')
        }
        return res
      }).catch(() => {
        this.$message.error('上传失败，单张请控制在 20MB 内')
      }).finally(() => {
        this.uploading = false
      })
    },
    movePhoto(i, dir) {
      const arr = this.form.photos
      const j = i + dir
      if (j < 0 || j >= arr.length) return
      const tmp = arr[i]
      arr.splice(i, 1)
      arr.splice(j, 0, tmp)
      this.reindexAngles()
    },
    removePhoto(i) {
      this.form.photos.splice(i, 1)
      this.reindexAngles()
    },
    async saveScene() {
      if (!this.form.photos.length) {
        this.$message.warning('至少上传一张环拍照片')
        return
      }
      if (!this.form.title.trim()) this.form.title = '我的农场实景'
      this.saving = true
      try {
        const res = await this.request.post('/community/scene/save', {
          id: this.form.id,
          title: this.form.title,
          location: this.form.location,
          crop: this.form.crop,
          description: this.form.description,
          coverUrl: this.form.photos[0].url,
          isPublic: this.form.isPublic,
          photos: this.form.photos.map((p, i) => ({
            url: p.url,
            caption: p.caption,
            hotspotLabel: p.hotspotLabel,
            hotspotNote: p.hotspotNote,
            angleDeg: Math.round((i * 360) / this.form.photos.length)
          }))
        })
        if (res.code === '200') {
          this.$message.success('360° 实景已生成')
          this.wizardVisible = false
          this.currentSceneId = res.data.id
          await this.loadMyScenes()
          this.loadScene(res.data.id)
        } else {
          this.$message.error(res.msg || '保存失败')
        }
      } catch (e) {
        this.$message.error('保存失败')
      } finally {
        this.saving = false
      }
    },

    // ------------------------------------------------ 分享
    shareScene() {
      if (!this.scene) return
      const url = window.location.origin + window.location.pathname + '#/reality-twin?scene=' + this.scene.id
      navigator.clipboard.writeText(url)
        .then(() => this.$message.success('场景链接已复制，好友打开即可云参观'))
        .catch(() => this.$message.info(url))
    },
    copyShareCode() {
      const code = this.scene && this.scene.shareCode
      if (!code) return
      navigator.clipboard.writeText(code)
        .then(() => this.$message.success('分享码：' + code))
        .catch(() => this.$message.info(code))
    }
  }
}
</script>

<style scoped>
.reality-twin {
  height: 100vh;
  display: flex;
  flex-direction: column;
  background: #0b1220;
  color: #e2e8f0;
  padding: 14px 18px 18px;
  box-sizing: border-box;
  overflow: hidden;
}

.twin-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 0 4px 12px;
  flex-shrink: 0;
}
.bar-left, .bar-right { display: flex; align-items: center; gap: 12px; }
.bar-title {
  font-size: 18px;
  font-weight: 700;
  color: #ecfdf5;
  display: flex;
  align-items: center;
  gap: 8px;
}
.dot-360 {
  font-size: 11px;
  background: linear-gradient(135deg, #34d399, #059669);
  color: #04211a;
  font-weight: 800;
  border-radius: 8px;
  padding: 2px 7px;
}
.scene-select { width: 220px; }
.bar-right :deep(.el-button) { background: #16233a; border-color: #24344f; color: #cbd5e1; }
.bar-right :deep(.el-button--primary) { background: #059669; border-color: #059669; color: #fff; }

.twin-body {
  flex: 1;
  min-height: 0;
  display: grid;
  grid-template-columns: minmax(0, 1fr) 320px;
  gap: 14px;
}

.viewer-wrap { position: relative; border-radius: 16px; overflow: hidden; background: #0f172a; }
.viewer {
  position: absolute;
  inset: 0;
  cursor: grab;
  touch-action: none;
}
.viewer:active { cursor: grabbing; }
.viewer :deep(canvas) { display: block; width: 100% !important; height: 100% !important; }

.hotspot-layer { position: absolute; inset: 0; pointer-events: none; }
.hotspot {
  position: absolute;
  transform: translate(-50%, -50%);
  pointer-events: auto;
  cursor: pointer;
  display: flex;
  align-items: center;
  gap: 6px;
  transition: opacity 0.2s;
}
.hs-dot {
  width: 12px; height: 12px;
  border-radius: 50%;
  background: #34d399;
  box-shadow: 0 0 0 5px rgba(52, 211, 153, 0.25), 0 0 14px rgba(52, 211, 153, 0.8);
  animation: pulse 2s infinite;
}
@keyframes pulse {
  0%, 100% { box-shadow: 0 0 0 4px rgba(52, 211, 153, 0.22), 0 0 12px rgba(52, 211, 153, 0.7); }
  50% { box-shadow: 0 0 0 9px rgba(52, 211, 153, 0.10), 0 0 20px rgba(52, 211, 153, 0.9); }
}
.hs-label {
  font-size: 11px;
  background: rgba(6, 78, 59, 0.85);
  border: 1px solid rgba(52, 211, 153, 0.5);
  color: #d1fae5;
  border-radius: 10px;
  padding: 2px 8px;
  white-space: nowrap;
}

.viewer-empty {
  position: absolute;
  inset: 0;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  text-align: center;
  padding: 0 60px;
  color: #94a3b8;
}
.ve-icon { font-size: 64px; color: #1f3b34; line-height: 1; }
.viewer-empty h3 { color: #e2e8f0; margin: 14px 0 8px; }
.viewer-empty p { font-size: 13px; line-height: 1.8; max-width: 460px; }

.viewer-tools {
  position: absolute;
  left: 50%;
  bottom: 14px;
  transform: translateX(-50%);
  display: flex;
  align-items: center;
  gap: 10px;
  background: rgba(15, 23, 42, 0.72);
  border: 1px solid rgba(52, 211, 153, 0.18);
  border-radius: 22px;
  padding: 6px 14px;
  backdrop-filter: blur(8px);
  font-size: 12px;
  color: #94a3b8;
}
.vt-btn {
  cursor: pointer;
  color: #cbd5e1;
  padding: 2px 8px;
  border-radius: 10px;
}
.vt-btn:hover { background: rgba(52, 211, 153, 0.15); color: #6ee7b7; }
.vt-btn.on { color: #34d399; }

.hs-panel {
  position: absolute;
  right: 14px;
  bottom: 14px;
  width: 260px;
  background: rgba(9, 20, 18, 0.92);
  border: 1px solid rgba(52, 211, 153, 0.3);
  border-radius: 12px;
  padding: 12px;
  backdrop-filter: blur(8px);
}
.hsp-head {
  display: flex;
  justify-content: space-between;
  font-size: 13px;
  color: #6ee7b7;
  font-weight: 600;
}
.hsp-close { cursor: pointer; color: #64748b; }
.hsp-note { font-size: 12px; color: #cbd5e1; line-height: 1.7; margin: 8px 0; }
.hsp-img { width: 100%; border-radius: 8px; }

.info-col { display: flex; flex-direction: column; gap: 12px; overflow-y: auto; padding-right: 2px; }
.info-card {
  background: #111c2e;
  border: 1px solid #1e293b;
  border-radius: 14px;
  padding: 14px;
}
.ic-title { font-size: 15px; font-weight: 600; color: #f1f5f9; }
.ic-title.small { font-size: 13px; color: #94a3b8; margin-bottom: 10px; font-weight: 500; }
.ic-meta { font-size: 12px; color: #64748b; margin-top: 5px; }
.ic-desc { font-size: 12px; color: #94a3b8; line-height: 1.7; margin: 10px 0 0; }
.ic-stats { display: flex; gap: 18px; margin-top: 12px; }
.ic-stats div { display: flex; flex-direction: column; }
.ic-stats b { font-size: 18px; color: #34d399; }
.ic-stats span { font-size: 11px; color: #64748b; }
.ic-owner { display: flex; align-items: center; gap: 10px; margin-top: 14px; border-top: 1px solid #1e293b; padding-top: 12px; }
.owner-avatar {
  width: 32px; height: 32px; border-radius: 50%;
  background: linear-gradient(135deg, #34d399, #0d9488);
  color: #04211a; font-weight: 700;
  display: flex; align-items: center; justify-content: center;
}
.owner-info { font-size: 12px; color: #cbd5e1; }
.owner-sub { font-size: 11px; color: #64748b; margin-top: 2px; }
.ic-share { font-size: 12px; color: #64748b; margin-top: 10px; display: flex; align-items: center; gap: 6px; }
.ic-share b { color: #34d399; letter-spacing: 1px; }

.photo-strip { display: grid; grid-template-columns: repeat(4, 1fr); gap: 6px; }
.strip-item {
  position: relative;
  border-radius: 8px;
  overflow: hidden;
  cursor: pointer;
  border: 2px solid transparent;
  height: 52px;
}
.strip-item img { width: 100%; height: 100%; object-fit: cover; }
.strip-item.active { border-color: #34d399; }
.strip-idx {
  position: absolute; left: 3px; bottom: 2px;
  font-size: 10px; color: #fff;
  background: rgba(0, 0, 0, 0.55);
  border-radius: 5px; padding: 0 4px;
}
.strip-empty { grid-column: span 4; font-size: 12px; color: #475569; line-height: 1.7; }

.rel-post { border-left: 2px solid #1f3b34; padding-left: 10px; margin-bottom: 10px; }
.rp-text { font-size: 12px; color: #cbd5e1; line-height: 1.7; }
.rp-time { font-size: 11px; color: #475569; margin-top: 3px; }

.tip-list { margin: 0; padding-left: 16px; font-size: 12px; color: #64748b; line-height: 1.9; }

/* wizard */
.wiz { display: flex; flex-direction: column; gap: 14px; max-height: 62vh; overflow-y: auto; padding-right: 4px; }
.wiz-row { display: flex; gap: 14px; }
.wiz-field { flex: 1; display: flex; flex-direction: column; gap: 6px; }
.wiz-field label { font-size: 12px; color: #64748b; }
.wiz-hint { font-size: 11px; color: #94a3b8; margin-top: 4px; }
.photo-edit-list { display: flex; flex-direction: column; gap: 10px; }
.pe-item { display: flex; gap: 12px; background: #f8fafc; border-radius: 10px; padding: 10px; }
.pe-img { width: 96px; height: 68px; object-fit: cover; border-radius: 8px; flex-shrink: 0; }
.pe-body { flex: 1; min-width: 0; }
.pe-title { font-size: 12px; color: #475569; display: flex; align-items: center; gap: 6px; }
.pe-ops { margin-left: auto; }
.pe-inputs { display: grid; grid-template-columns: 1fr 1fr 1.4fr; gap: 8px; margin-top: 8px; }

@media (max-width: 1000px) {
  .reality-twin { height: auto; min-height: 100vh; overflow-x: hidden; overflow-y: visible; padding: 10px; }
  .twin-bar { flex-wrap: wrap; gap: 8px; padding-bottom: 8px; }
  .bar-left { flex-wrap: wrap; gap: 8px; width: 100%; }
  .bar-title { font-size: 15px; white-space: nowrap; }
  .bar-right { flex-wrap: wrap; gap: 8px; width: 100%; }
  .bar-right :deep(.el-button) { margin-left: 0; flex: 1; white-space: nowrap; }
  .scene-select { width: 100%; }
  .twin-body { grid-template-columns: 1fr; }
  .viewer-wrap { height: 56vh; }
  .pe-inputs { grid-template-columns: 1fr; }

  /* 底部工具条：隐藏提示语，按钮不竖排 */
  .viewer-tools {
    left: 10px; right: 10px; bottom: 10px;
    transform: none; justify-content: center;
    flex-wrap: wrap; gap: 6px; padding: 6px 10px;
  }
  .vt-hint { display: none; }
  .vt-btn { white-space: nowrap; padding: 3px 8px; }
  .hs-panel { right: 10px; left: 10px; width: auto; bottom: 70px; }
}
</style>
