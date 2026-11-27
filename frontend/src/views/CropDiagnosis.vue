<template>
  <div class="cd-page">
    <!-- 顶部 -->
    <div class="cd-head">
      <div>
        <h2 class="cd-title">作物生长状态诊断</h2>
        <p class="cd-sub">
          一张照片，同时给出四层判断：病害识别 · 生长状态 · 营养障碍 · 环境风险。结论附带可直接执行的防治方案。
        </p>
      </div>
      <div class="cd-head-right">
        <div class="cd-stat">
          <span class="cd-stat-n">{{ stats.total || 0 }}</span>
          <span class="cd-stat-l">累计诊断</span>
        </div>
        <div class="cd-stat">
          <span class="cd-stat-n">{{ stats.avgHealthScore == null ? '—' : stats.avgHealthScore }}</span>
          <span class="cd-stat-l">平均健康指数</span>
        </div>
      </div>
    </div>

    <div class="cd-grid">
      <!-- 左：输入 -->
      <div class="cd-card cd-input">
        <p class="cd-card-h">① 上传样本</p>

        <label
          class="cd-drop"
          :class="{ 'has-img': preview }"
          @dragover.prevent
          @drop.prevent="onDrop"
        >
          <input type="file" accept="image/*" hidden @change="onPick" />
          <img v-if="preview" :src="preview" class="cd-preview" alt="样本预览" />
          <template v-else>
            <div class="cd-drop-ico">＋</div>
            <p class="cd-drop-t">点击或拖入叶片照片</p>
            <p class="cd-drop-s">建议叶片占画面 50% 以上，光线均匀、避免逆光</p>
          </template>
        </label>

        <div class="cd-fields">
          <div class="cd-field">
            <label>作物</label>
            <select v-model="cropType">
              <option value="tomato">番茄</option>
              <option value="corn">玉米</option>
              <option value="rice">水稻</option>
              <option value="strawberry">草莓</option>
            </select>
          </div>
          <div class="cd-field">
            <label>置信阈值</label>
            <select v-model="conf">
              <option value="0.25">0.25 灵敏</option>
              <option value="0.35">0.35 推荐</option>
              <option value="0.50">0.50 严格</option>
            </select>
          </div>
          <div class="cd-field">
            <label>温度 ℃</label>
            <input v-model.number="temp" type="number" placeholder="可选" />
          </div>
          <div class="cd-field">
            <label>湿度 %</label>
            <input v-model.number="humidity" type="number" placeholder="可选" />
          </div>
        </div>
        <p v-if="bleTip" class="cd-hint cd-hint-ble">{{ bleTip }}</p>
        <p class="cd-hint">
          作物必须选对：四类作物的病害类别完全不同，选错会得到错误结论。填入温湿度后，系统会把当天气候与病害高发条件交叉比对。
        </p>

        <div class="cd-acts">
          <button class="cd-btn primary" :disabled="!file || !cropType || loading" @click="runDiagnose">
            {{ loading ? '诊断中…' : '开始诊断' }}
          </button>
          <button class="cd-btn ghost" :disabled="loading" @click="useEnvFromSensor">
            取当前环境
          </button>
        </div>
        <p v-if="error" class="cd-error">{{ error }}</p>
      </div>

      <!-- 右：结果 -->
      <div class="cd-card cd-result">
        <template v-if="!result">
          <div class="cd-empty">
            <p class="cd-empty-ico">🌿</p>
            <p class="cd-empty-t">诊断结果会显示在这里</p>
            <p class="cd-empty-s">
              识别出的病害会标注位置与置信度；叶色统计给出黄化率、褐变率与健康指数；
              若叶色异常但无病斑，会提示疑似缺素。
            </p>
          </div>
        </template>

        <template v-else>
          <!-- 主结论横幅 -->
          <div class="cd-verdict" :class="verdictClass">
            <div class="cd-verdict-l">
              <p class="cd-verdict-k">{{ result.crop_cn }}</p>
              <p class="cd-verdict-v">{{ verdictText }}</p>
              <p class="cd-verdict-d">
                严重度 {{ dg.severity?.level_cn || '—' }} ·
                病斑占叶片 {{ fmtPct(dg.severity?.ratio) }} ·
                耗时 {{ result.elapsed_ms }}ms
              </p>
            </div>
            <div class="cd-score">
              <div class="cd-score-n">{{ growth.health_score == null ? '—' : growth.health_score }}</div>
              <div class="cd-score-l">叶片健康指数</div>
            </div>
          </div>

          <!-- 检出列表 -->
          <div v-if="dets.length" class="cd-sec">
            <p class="cd-sec-h">检出病害</p>
            <div v-for="(d, i) in dets" :key="i" class="cd-det">
              <span class="cd-det-dot" :class="'t-' + d.type"></span>
              <span class="cd-det-n">{{ d.name_cn }}</span>
              <span class="cd-det-t">{{ typeCn(d.type) }}</span>
              <span class="cd-det-c">{{ (d.confidence * 100).toFixed(1) }}%</span>
            </div>
          </div>

          <!-- 生长状态 -->
          <div class="cd-sec">
            <p class="cd-sec-h">生长状态（叶色构成）</p>
            <div class="cd-bars">
              <div class="cd-bar" v-for="b in bars" :key="b.k">
                <span class="cd-bar-l">{{ b.l }}</span>
                <div class="cd-bar-t"><i :style="{ width: b.pct + '%', background: b.c }"></i></div>
                <span class="cd-bar-v">{{ b.pct }}%</span>
              </div>
            </div>
            <p class="cd-tags">
              <span class="cd-tag">绿度指数 {{ growth.exg_index }}</span>
              <span class="cd-tag">叶片占画面 {{ fmtPct(growth.leaf_cover) }}</span>
              <span class="cd-tag">{{ growth.status_cn }}</span>
            </p>
          </div>

          <!-- 缺素 -->
          <div v-if="dfc" class="cd-sec">
            <p class="cd-sec-h">营养障碍</p>
            <div class="cd-note" :class="{ warn: dfc.disturbed_by_disease }">
              <strong>疑似{{ dfc.name_cn }}</strong>
              <span class="cd-note-c">置信 {{ (dfc.confidence * 100).toFixed(0) }}%</span>
              <p class="cd-note-b">{{ dfc.basis }}</p>
              <p v-if="dfc.disturbed_by_disease" class="cd-note-w">
                叶面已检出病害，病斑黄化会干扰缺素判定，此结论仅供参考，请另取健康叶片复查。
              </p>
            </div>
          </div>

          <!-- 环境 -->
          <div v-if="envMatched.length || envAdvice.length" class="cd-sec">
            <p class="cd-sec-h">环境交叉验证</p>
            <p class="cd-env-line">
              {{ dg.environment?.temp != null ? dg.environment.temp + ' ℃' : '温度未填' }} /
              {{ dg.environment?.humidity != null ? dg.environment.humidity + ' %' : '湿度未填' }}
            </p>
            <p v-for="(a, i) in envAdvice" :key="i" class="cd-env-adv">{{ a }}</p>
          </div>

          <!-- 防治方案 -->
          <div class="cd-sec">
            <p class="cd-sec-h">防治方案</p>

            <div v-if="plan.immediate?.length" class="cd-plan">
              <p class="cd-plan-h">立即处置</p>
              <ol class="cd-ol">
                <li v-for="(x, i) in plan.immediate" :key="i">{{ x }}</li>
              </ol>
            </div>

            <div v-if="plan.chemical?.length" class="cd-plan">
              <p class="cd-plan-h">药剂方案</p>
              <div class="cd-table">
                <div class="cd-tr cd-th">
                  <span>药剂</span><span>稀释倍数</span><span>间隔</span><span>安全期</span>
                </div>
                <div v-for="(c, i) in plan.chemical" :key="i" class="cd-tr">
                  <span class="cd-td-strong">{{ c.agent }}</span>
                  <span>{{ c.dose }}</span>
                  <span>{{ c.interval }}</span>
                  <span>{{ c.safety_days }} 天</span>
                </div>
              </div>
              <p class="cd-warn">
                药剂用量须以当地农药登记标签与农技部门指导为准，采收前务必遵守安全间隔期。
              </p>
            </div>

            <div v-if="plan.cultural?.length" class="cd-plan">
              <p class="cd-plan-h">农事管理</p>
              <ul class="cd-ul"><li v-for="(x, i) in plan.cultural" :key="i">{{ x }}</li></ul>
            </div>

            <div v-if="plan.prevention?.length" class="cd-plan">
              <p class="cd-plan-h">预防</p>
              <ul class="cd-ul"><li v-for="(x, i) in plan.prevention" :key="i">{{ x }}</li></ul>
            </div>

            <p v-if="dg.model_note" class="cd-model-note">{{ dg.model_note }}</p>
          </div>
        </template>
      </div>
    </div>

    <!-- 历史 -->
    <div class="cd-card cd-history">
      <div class="cd-his-head">
        <p class="cd-card-h">诊断记录</p>
        <button class="cd-btn ghost sm" @click="loadHistory">刷新</button>
      </div>
      <div v-if="history.length" class="cd-his-list">
        <div v-for="r in history" :key="r.id" class="cd-his" @click="replay(r)">
          <span class="cd-his-id">#{{ r.id }}</span>
          <span class="cd-his-crop">{{ r.cropCn }}</span>
          <span class="cd-his-dis">{{ r.diseaseCn || '未检出' }}</span>
          <span class="cd-his-sev" :class="'s-' + (r.severity || 'none')">{{ r.severityCn || '—' }}</span>
          <span class="cd-his-score">{{ r.healthScore == null ? '—' : r.healthScore }}</span>
          <span class="cd-his-t">{{ fmtTime(r.createdAt) }}</span>
        </div>
      </div>
      <p v-else class="cd-empty-s">暂无诊断记录。完成一次诊断后会自动留痕，可按作物回溯。</p>
    </div>
  </div>
</template>

<script>
import request from '@/utils/request'

const TYPE_CN = { fungal: '真菌', bacterial: '细菌', viral: '病毒', oomycete: '卵菌', pest: '虫害', none: '健康', unknown: '未知' }

export default {
  name: 'CropDiagnosis',
  data() {
    return {
      file: null,
      preview: '',
      cropType: 'tomato',
      conf: '0.35',
      temp: null,
      humidity: null,
      loading: false,
      error: '',
      bleTip: '',
      result: null,
      history: [],
      stats: {}
    }
  },
  computed: {
    dg() { return (this.result && this.result.diagnosis) || {} },
    growth() { return (this.result && this.result.growth) || {} },
    dets() { return (this.result && this.result.detections) || [] },
    plan() { return this.dg.plan || {} },
    dfc() { return this.dg.deficiency || null },
    envAdvice() { return this.dg.environment_advice || [] },
    envMatched() { return (this.dg.environment && this.dg.environment.matched) || [] },
    verdictText() {
      const c = this.dg.health_conclusion
      if (c === 'diseased') return (this.dg.primary && this.dg.primary.name_cn) || '检出病害'
      if (c === 'healthy') return '未见明显病害'
      return '未能确定'
    },
    verdictClass() {
      const c = this.dg.health_conclusion
      return c === 'diseased' ? 'bad' : c === 'healthy' ? 'good' : 'mid'
    },
    bars() {
      const g = this.growth || {}
      return [
        { k: 'g', l: '绿色（健康组织）', pct: Math.round((g.green_ratio || 0) * 100), c: '#3f9c5a' },
        { k: 'y', l: '黄色（褪绿/黄化）', pct: Math.round((g.yellow_ratio || 0) * 100), c: '#d9a441' },
        { k: 'b', l: '褐色（坏死/病斑）', pct: Math.round((g.brown_ratio || 0) * 100), c: '#8a5a3b' }
      ]
    }
  },
  mounted() {
    this.loadHistory()
    this.loadStats()
    this.applyBleReading()
  },
  methods: {
    // 从「现场巡检」页的蓝牙传感器直接带过来的温湿度，免去手工输入
    applyBleReading() {
      const q = this.$route && this.$route.query ? this.$route.query : {}
      if (q.from !== 'ble') return
      const t = Number(q.t)
      const h = Number(q.h)
      if (!Number.isNaN(t) && q.t !== undefined && q.t !== '') this.temp = t
      if (!Number.isNaN(h) && q.h !== undefined && q.h !== '') this.humidity = h
      if (this.temp != null || this.humidity != null) {
        this.bleTip = `已从蓝牙传感器带入：${this.temp != null ? this.temp + '℃' : '温度未读到'} / ${this.humidity != null ? this.humidity + '%' : '湿度未读到'}`
      }
    },
    fmtPct(v) { return v == null ? '—' : (v * 100).toFixed(1) + '%' },
    typeCn(t) { return TYPE_CN[t] || t || '—' },
    fmtTime(s) {
      if (!s) return ''
      const d = new Date(s)
      const p = (n) => String(n).padStart(2, '0')
      return `${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`
    },
    onPick(e) {
      const f = e.target.files && e.target.files[0]
      if (f) this.setFile(f)
    },
    onDrop(e) {
      const f = e.dataTransfer.files && e.dataTransfer.files[0]
      if (f) this.setFile(f)
    },
    setFile(f) {
      if (!f.type.startsWith('image/')) {
        this.error = '仅支持图片文件'
        return
      }
      this.error = ''
      this.file = f
      this.preview = URL.createObjectURL(f)
    },
    async useEnvFromSensor() {
      try {
        const r = await request.get('/aether/status', { timeout: 8000 })
        if (String(r.code) !== '200' || !r.data) {
          throw new Error(r.msg || 'no data')
        }
        const d = r.data
        const t = d.temperature != null ? d.temperature : d.temp
        const h = d.humidity != null ? d.humidity : d.airHumidity
        if (t == null && h == null) throw new Error('empty')
        if (t != null) this.temp = Number(t)
        if (h != null) this.humidity = Number(h)
      } catch (e) {
        this.error = '当前未接入环境传感器（OneNET 未配置），请手动填写温湿度后诊断'
      }
    },
    async runDiagnose() {
      if (!this.file) return
      this.loading = true
      this.error = ''
      try {
        const fd = new FormData()
        fd.append('file', this.file)
        fd.append('conf', this.conf)
        if (this.cropType) fd.append('crop_type', this.cropType)
        if (this.temp != null && this.temp !== '') fd.append('temp', this.temp)
        if (this.humidity != null && this.humidity !== '') fd.append('humidity', this.humidity)

        const r = await request.post('/crop-diagnosis/analyze', fd, {
          timeout: 180000,
          headers: { 'Content-Type': 'multipart/form-data' }
        })
        const body = r
        if (String(body.code) !== '200') {
          this.error = body.msg || '诊断失败'
          return
        }
        this.result = body.data
        this.loadHistory()
        this.loadStats()
      } catch (e) {
        const msg = (e.response && e.response.data && e.response.data.msg) || e.message || '诊断服务异常'
        this.error = msg + '（请确认诊断服务已在 5000 端口启动）'
      } finally {
        this.loading = false
      }
    },
    async loadHistory() {
      try {
        const r = await request.get('/crop-diagnosis/history', { params: { limit: 12 }, timeout: 15000 })
        if (String(r.code) === '200') this.history = r.data || []
      } catch (e) { /* 静默 */ }
    },
    async loadStats() {
      try {
        const r = await request.get('/crop-diagnosis/stats', { params: { days: 30 }, timeout: 15000 })
        if (String(r.code) === '200') this.stats = r.data || {}
      } catch (e) { /* 静默 */ }
    },
    replay(r) {
      // 历史记录只回显方案，不做二次推理（图片已不入库）
      if (!r.planJson) return
      try {
        const plan = JSON.parse(r.planJson)
        this.result = {
          crop_cn: r.cropCn,
          elapsed_ms: r.elapsedMs,
          detections: r.diseaseCn && r.diseaseCn !== '健康'
            ? [{ name_cn: r.diseaseCn, type: 'unknown', confidence: Number(r.confidence) || 0 }]
            : [],
          growth: r.growthJson ? JSON.parse(r.growthJson) : {},
          diagnosis: {
            health_conclusion: r.conclusion,
            primary: r.diseaseCn ? { name_cn: r.diseaseCn } : null,
            severity: { level_cn: r.severityCn, ratio: Number(r.lesionRatio) },
            deficiency: r.deficiencyKey ? { key: r.deficiencyKey, name_cn: '参考记录', confidence: 0, basis: '历史记录' } : null,
            plan
          }
        }
      } catch (e) { /* ignore */ }
    }
  }
}
</script>

<style scoped>
.cd-page { padding: 22px 26px 40px; background: #f5f7f4; min-height: 100%; }
.cd-head { display: flex; justify-content: space-between; align-items: flex-end; gap: 20px; margin-bottom: 18px; }
.cd-title { margin: 0 0 6px; font-size: 22px; font-weight: 700; color: #1f3a28; letter-spacing: .5px; }
.cd-sub { margin: 0; font-size: 13px; color: #6b7d70; line-height: 1.6; max-width: 720px; }
.cd-head-right { display: flex; gap: 12px; }
.cd-stat { background: #fff; border: 1px solid #e2e8e0; border-radius: 10px; padding: 8px 16px; text-align: center; min-width: 92px; }
.cd-stat-n { display: block; font-size: 20px; font-weight: 700; color: #2f7a4a; font-family: 'Times New Roman', serif; }
.cd-stat-l { display: block; font-size: 11px; color: #8b9a8f; margin-top: 2px; }

.cd-grid { display: grid; grid-template-columns: 380px 1fr; gap: 16px; align-items: start; }
@media (max-width: 1100px) { .cd-grid { grid-template-columns: 1fr; } }

.cd-card { background: #fff; border: 1px solid #e2e8e0; border-radius: 12px; padding: 18px; }
.cd-card-h { margin: 0 0 14px; font-size: 14px; font-weight: 700; color: #2f4a38; }

.cd-drop { display: flex; flex-direction: column; align-items: center; justify-content: center; height: 200px;
  border: 1.5px dashed #c3d3c7; border-radius: 10px; background: #fafcfa; cursor: pointer; overflow: hidden;
  transition: .18s; }
.cd-drop:hover { border-color: #4e9e6a; background: #f3faf5; }
.cd-drop.has-img { border-style: solid; border-color: #d5e2d8; height: auto; }
.cd-preview { width: 100%; max-height: 260px; object-fit: contain; display: block; }
.cd-drop-ico { font-size: 30px; color: #7aa989; line-height: 1; margin-bottom: 8px; }
.cd-drop-t { margin: 0 0 4px; font-size: 13px; color: #3d5747; font-weight: 600; }
.cd-drop-s { margin: 0; font-size: 11px; color: #97a79d; text-align: center; padding: 0 20px; line-height: 1.5; }

.cd-fields { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; margin-top: 14px; }
.cd-field label { display: block; font-size: 11.5px; color: #7c8d82; margin-bottom: 4px; }
.cd-field select, .cd-field input { width: 100%; box-sizing: border-box; padding: 7px 9px; font-size: 12.5px;
  border: 1px solid #dbe4dd; border-radius: 7px; background: #fff; color: #26402f; outline: none; }
.cd-field select:focus, .cd-field input:focus { border-color: #4e9e6a; }
.cd-hint { margin: 10px 0 0; font-size: 11px; color: #93a399; line-height: 1.55; }
.cd-hint-ble {
  color: #085041;
  background: #E1F5EE;
  border-radius: 8px;
  padding: 8px 10px;
  font-size: 12px;
}

.cd-acts { display: flex; gap: 9px; margin-top: 14px; }
.cd-btn { flex: 1; padding: 9px 14px; border-radius: 8px; font-size: 13px; cursor: pointer; border: 1px solid transparent; font-weight: 600; transition: .16s; }
.cd-btn.primary { background: #347a4e; color: #fff; }
.cd-btn.primary:hover:not(:disabled) { background: #2b6a41; }
.cd-btn.primary:disabled { background: #b9cdc0; cursor: not-allowed; }
.cd-btn.ghost { background: #fff; border-color: #d5e2d8; color: #46614f; }
.cd-btn.ghost:hover:not(:disabled) { border-color: #4e9e6a; color: #2b6a41; }
.cd-btn.sm { flex: none; padding: 5px 12px; font-size: 12px; }
.cd-error { margin: 10px 0 0; font-size: 12px; color: #b3413a; line-height: 1.5; }

.cd-result { min-height: 420px; }
.cd-empty { text-align: center; padding: 70px 30px; }
.cd-empty-ico { font-size: 40px; margin: 0 0 12px; }
.cd-empty-t { margin: 0 0 8px; font-size: 14px; color: #4b6354; font-weight: 600; }
.cd-empty-s { margin: 0; font-size: 12px; color: #93a399; line-height: 1.7; max-width: 460px; margin-inline: auto; }

.cd-verdict { display: flex; justify-content: space-between; align-items: center; gap: 16px;
  padding: 16px 18px; border-radius: 10px; margin-bottom: 18px; }
.cd-verdict.good { background: linear-gradient(135deg, #eef8f0, #e3f3e8); border: 1px solid #c9e6d2; }
.cd-verdict.bad { background: linear-gradient(135deg, #fdf1ee, #fbe7e2); border: 1px solid #f2cdc4; }
.cd-verdict.mid { background: linear-gradient(135deg, #fdf8ec, #faf1dc); border: 1px solid #eddfba; }
.cd-verdict-k { margin: 0 0 4px; font-size: 11px; color: #7c8d82; letter-spacing: 1px; }
.cd-verdict-v { margin: 0 0 5px; font-size: 21px; font-weight: 700; color: #1f3a28; }
.cd-verdict-d { margin: 0; font-size: 11.5px; color: #6b7d70; }
.cd-score { text-align: center; min-width: 96px; }
.cd-score-n { font-size: 30px; font-weight: 700; color: #2f7a4a; font-family: 'Times New Roman', serif; line-height: 1; }
.cd-score-l { font-size: 10.5px; color: #7c8d82; margin-top: 4px; }

.cd-sec { margin-bottom: 18px; }
.cd-sec-h { margin: 0 0 9px; font-size: 12.5px; font-weight: 700; color: #3d5747;
  padding-left: 9px; border-left: 3px solid #4e9e6a; line-height: 1.1; }

.cd-det { display: flex; align-items: center; gap: 9px; padding: 7px 0; border-bottom: 1px dashed #eef2ee; font-size: 12.5px; }
.cd-det:last-child { border-bottom: none; }
.cd-det-dot { width: 7px; height: 7px; border-radius: 50%; background: #9aa79d; flex: none; }
.cd-det-dot.t-fungal { background: #b8632f; }
.cd-det-dot.t-bacterial { background: #3f6fa8; }
.cd-det-dot.t-viral { background: #8659a8; }
.cd-det-dot.t-oomycete { background: #a8452f; }
.cd-det-dot.t-pest { background: #c29220; }
.cd-det-dot.t-none { background: #3f9c5a; }
.cd-det-n { font-weight: 600; color: #26402f; }
.cd-det-t { font-size: 11px; color: #8b9a8f; }
.cd-det-c { margin-left: auto; font-family: 'Times New Roman', serif; font-weight: 700; color: #347a4e; }

.cd-bars { display: flex; flex-direction: column; gap: 7px; }
.cd-bar { display: flex; align-items: center; gap: 9px; font-size: 11.5px; color: #5c7166; }
.cd-bar-l { width: 132px; flex: none; }
.cd-bar-t { flex: 1; height: 9px; background: #f0f3f0; border-radius: 5px; overflow: hidden; }
.cd-bar-t i { display: block; height: 100%; border-radius: 5px; transition: width .4s; }
.cd-bar-v { width: 42px; text-align: right; font-family: 'Times New Roman', serif; font-weight: 700; color: #3d5747; }

.cd-tags { margin: 9px 0 0; display: flex; gap: 7px; flex-wrap: wrap; }
.cd-tag { font-size: 10.5px; color: #6b7d70; background: #f3f7f3; border: 1px solid #e4ebe5;
  padding: 2px 8px; border-radius: 10px; }

.cd-note { background: #fafcfa; border: 1px solid #e4ebe5; border-left: 3px solid #7aa989;
  border-radius: 8px; padding: 11px 13px; }
.cd-note.warn { background: #fdf9f0; border-color: #ecdfc0; border-left-color: #c29220; }
.cd-note strong { font-size: 13px; color: #26402f; }
.cd-note-c { font-size: 10.5px; color: #8b9a8f; margin-left: 8px; }
.cd-note-b { margin: 5px 0 0; font-size: 11.5px; color: #5c7166; line-height: 1.6; }
.cd-note-w { margin: 7px 0 0; font-size: 11.5px; color: #946a1c; line-height: 1.6; }

.cd-env-line { margin: 0 0 6px; font-size: 12px; color: #5c7166; font-family: 'Times New Roman', serif; }
.cd-env-adv { margin: 0 0 5px; font-size: 11.5px; color: #6b7d70; line-height: 1.6;
  padding-left: 10px; border-left: 2px solid #d9e5dd; }

.cd-plan { margin-bottom: 13px; }
.cd-plan-h { margin: 0 0 6px; font-size: 11.5px; font-weight: 700; color: #46614f; }
.cd-ol, .cd-ul { margin: 0; padding-left: 19px; }
.cd-ol li, .cd-ul li { font-size: 12px; color: #3d5747; line-height: 1.75; }

.cd-table { border: 1px solid #e8eeea; border-radius: 8px; overflow: hidden; }
.cd-tr { display: grid; grid-template-columns: 1.7fr 1fr 1.4fr .6fr; gap: 6px;
  padding: 7px 11px; font-size: 11.5px; color: #3d5747; border-bottom: 1px solid #f0f4f1; }
.cd-tr:last-child { border-bottom: none; }
.cd-tr.cd-th { background: #f6f9f6; color: #7c8d82; font-weight: 600; font-size: 11px; }
.cd-td-strong { font-weight: 600; color: #26402f; }
.cd-warn { margin: 8px 0 0; font-size: 10.5px; color: #8a6d3b; line-height: 1.55; }
.cd-model-note { margin: 10px 0 0; font-size: 10.5px; color: #97a79d; line-height: 1.55; }

.cd-history { margin-top: 16px; }
.cd-his-head { display: flex; justify-content: space-between; align-items: center; }
.cd-his-list { display: flex; flex-direction: column; }
.cd-his { display: grid; grid-template-columns: 46px 62px 1.6fr 62px 52px 92px; gap: 8px; align-items: center;
  padding: 8px 8px; font-size: 12px; color: #3d5747; border-bottom: 1px solid #f2f5f2; cursor: pointer;
  border-radius: 6px; }
.cd-his:hover { background: #f7faf8; }
.cd-his-id { font-family: 'Times New Roman', serif; color: #97a79d; }
.cd-his-crop { font-weight: 600; }
.cd-his-dis { color: #5c7166; }
.cd-his-sev { font-size: 11px; padding: 1px 7px; border-radius: 9px; background: #f0f3f0; color: #6b7d70; text-align: center; }
.cd-his-sev.s-severe { background: #fbe7e2; color: #b3413a; }
.cd-his-sev.s-moderate { background: #fdf3e0; color: #946a1c; }
.cd-his-sev.s-mild { background: #f0f5ea; color: #5c7a3d; }
.cd-his-score { font-family: 'Times New Roman', serif; font-weight: 700; color: #347a4e; }
.cd-his-t { font-size: 11px; color: #97a79d; text-align: right; }
</style>
