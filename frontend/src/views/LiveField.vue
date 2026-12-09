<template>
  <div class="live-field">
    <el-card class="live-card" shadow="never">
      <div slot="header" class="card-head">
        <span>现场实时画面</span>
        <el-tag :type="camera.online ? 'success' : 'danger'" size="mini">
          {{ camera.online ? '设备在线' : '设备未接入' }}
        </el-tag>
      </div>

      <div v-if="camera.online" class="video-box">
        <img :src="videoUrl" alt="现场实时画面" class="live-video" />
      </div>
      <div v-else class="cam-empty">
        <i class="el-icon-video-camera"></i>
        <p>摄像头未接入或未供电</p>
        <p class="hint">请把影石 Insta360 Link 2C 插到 Jetson 的 USB-A / USB3 口（Type-C 口不供 VBUS），再点刷新</p>
        <el-button size="small" type="primary" @click="loadHealth">刷新状态</el-button>
      </div>

      <div class="meter-row">
        <span>ASR {{ health.services.asr ? '✓' : '✗' }}</span>
        <span>TTS {{ health.services.tts ? '✓' : '✗' }}</span>
        <span>VLM {{ health.services.vlm ? '✓' : '✗' }}</span>
        <span>诊断 {{ health.services.diagnosis ? '✓' : '✗' }}</span>
      </div>
    </el-card>

    <el-card class="voice-card" shadow="never">
      <div slot="header" class="card-head"><span>AI 语音对话</span></div>
      <div class="chat-log">
        <div v-for="(m, i) in messages" :key="i" :class="['msg', m.role]">{{ m.text }}</div>
        <div v-if="!messages.length" class="hint">点击下面按钮说话，或直接输入问题</div>
      </div>

      <div class="voice-actions">
        <el-button type="primary" :loading="recording" @click="startVoice">
          <i class="el-icon-mic"></i> {{ recording ? '正在录音…' : '按住说话' }}
        </el-button>
        <el-button :loading="busy" @click="sendText">发送文字</el-button>
      </div>
      <el-input v-model="text" placeholder="例如：我的番茄叶子上有虫害怎么办" class="voice-input" />
      <audio v-if="audioUrl" :src="audioUrl" controls class="audio-play" />
    </el-card>

    <el-card class="live-card" shadow="never">
      <div slot="header" class="card-head"><span>扩展识别模型（虫害 / 缺素 / 更多作物）</span></div>
      <div class="model-list">
        <div v-for="m in models" :key="m.file" class="model-item">
          <el-tag :type="m.deployed ? 'success' : 'info'" size="mini">{{ m.deployed ? '已部署' : '未部署' }}</el-tag>
          <span class="model-name">{{ m.label }}</span>
          <span class="hint">{{ m.classes }} 类 · {{ (m.size / 1048576).toFixed(1) }} MB</span>
        </div>
      </div>
      <div class="hint source-note">来源 GitHub：Strawberry_12-dataset / Sugarcane-Disease-Detection / cxy-tomato-yolo</div>
    </el-card>
  </div>
</template>

<script>
import axios from 'axios'

const LIVE_BASE = process.env.VUE_APP_LIVE_BASE_URL || 'http://192.168.1.123:18777'
const VISION_BASE = process.env.VUE_APP_VISION_BASE_URL || 'http://192.168.1.123:5000'

export default {
  name: 'LiveField',
  data() {
    return {
      camera: { online: false, device: '/dev/video0', reason: '' },
      health: { services: {} },
      models: [],
      messages: [],
      text: '',
      busy: false,
      recording: false,
      audioUrl: '',
      videoUrl: LIVE_BASE + '/video?t=' + Date.now()
    }
  },
  mounted() {
    this.loadHealth()
    this.loadModels()
  },
  methods: {
    async loadHealth() {
      try {
        const { data } = await axios.get(LIVE_BASE + '/health', { timeout: 8000 })
        if (data.code === '200') {
          this.camera = data.data.camera || this.camera
          this.health = data.data
          this.videoUrl = LIVE_BASE + '/video?t=' + Date.now()
        }
      } catch (e) {
        this.$message.error('现场网关不可达：' + (e.message || e))
      }
    },
    async loadModels() {
      try {
        const { data } = await axios.get(VISION_BASE + '/api/extra/models', { timeout: 8000 })
        if (data.code === '200') this.models = data.data.models || []
      } catch (e) { /* 静默 */ }
    },
    async sendText() {
      if (!this.text.trim()) return
      this.busy = true
      this.messages.push({ role: 'me', text: this.text })
      const q = this.text
      this.text = ''
      try {
        const r = await axios.post(LIVE_BASE + '/voice/chat/text', { text: q }, { responseType: 'blob', timeout: 90000 })
        const reply = decodeURIComponent(r.headers['x-reply-text'] || '')
        this.messages.push({ role: 'ai', text: reply || '已生成语音回复' })
        this.audioUrl = URL.createObjectURL(new Blob([r.data], { type: 'audio/wav' }))
      } catch (e) {
        this.$message.error('语音合成失败：' + (e.message || e))
      } finally {
        this.busy = false
      }
    },
    async startVoice() {
      if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
        this.$message.warning('当前环境不支持录音')
        return
      }
      this.recording = true
      try {
        const stream = await navigator.mediaDevices.getUserMedia({ audio: true })
        const rec = new MediaRecorder(stream)
        const chunks = []
        rec.ondataavailable = e => chunks.push(e.data)
        const done = new Promise(resolve => { rec.onstop = resolve })
        rec.start()
        await new Promise(r => setTimeout(r, 4000))
        rec.stop()
        await done
        stream.getTracks().forEach(t => t.stop())
        const form = new FormData()
        form.append('file', new Blob(chunks, { type: 'audio/webm' }), 'voice.webm')
        this.messages.push({ role: 'me', text: '[语音输入]' })
        const r = await axios.post(LIVE_BASE + '/voice/chat', form,
          { responseType: 'blob', timeout: 90000, headers: { 'Content-Type': 'multipart/form-data' } })
        const asr = decodeURIComponent(r.headers['x-asr-text'] || '')
        const reply = decodeURIComponent(r.headers['x-reply-text'] || '')
        if (asr && this.messages.length) this.messages[this.messages.length - 1].text = asr
        this.messages.push({ role: 'ai', text: reply })
        this.audioUrl = URL.createObjectURL(new Blob([r.data], { type: 'audio/wav' }))
      } catch (e) {
        this.$message.error('录音失败：' + (e.message || e))
      } finally {
        this.recording = false
      }
    }
  }
}
</script>

<style scoped>
.live-field { padding: 8px; max-width: 100%; }
.card-head { display: flex; justify-content: space-between; align-items: center; gap: 8px; }
.video-box { width: 100%; background: #000; border-radius: 8px; overflow: hidden; }
.live-video { width: 100%; height: auto; display: block; }
.cam-empty { text-align: center; padding: 28px 12px; color: #909399; }
.cam-empty i { font-size: 42px; }
.cam-empty p { margin: 8px 0; }
.hint { font-size: 12px; color: #909399; line-height: 1.5; }
.meter-row { display: flex; flex-wrap: wrap; gap: 10px; margin-top: 10px; font-size: 12px; color: #606266; }
.chat-log { min-height: 120px; max-height: 38vh; overflow-y: auto; margin-bottom: 8px; }
.msg { padding: 8px 10px; margin: 6px 0; border-radius: 8px; font-size: 14px; line-height: 1.5; }
.msg.me { background: #e8f6e9; margin-left: 20%; }
.msg.ai { background: #f4f4f5; margin-right: 20%; }
.voice-actions { display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: 8px; }
.voice-input { width: 100%; }
.audio-play { width: 100%; margin-top: 8px; }
.model-list { display: flex; flex-direction: column; gap: 8px; }
.model-item { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; font-size: 13px; }
.model-name { font-weight: 500; }
.source-note { margin-top: 12px; }
</style>
