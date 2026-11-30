<template>
  <div class="user-home" v-loading="loading">
    <div class="uh-hero">
      <div class="uh-avatar">{{ avatarText }}</div>
      <div class="uh-main">
        <div class="uh-name">
          {{ user.nickname || user.username || '农友' }}
          <span class="uh-uid">ID {{ user.uid }}</span>
        </div>
        <div class="uh-sub">{{ user.address || '地址未填写' }} · {{ user.role === 'ROLE_ADMIN' ? '平台管理员' : '认证农友' }}</div>
        <div class="uh-stats">
          <span><b>{{ data.postCount || 0 }}</b> 心得</span>
          <span><b>{{ data.sceneCount || 0 }}</b> 实景农场</span>
        </div>
      </div>
      <div class="uh-actions">
        <el-tag v-if="data.isSelf" type="success">这是你自己</el-tag>
        <template v-else>
          <el-tag v-if="data.isFriend" type="success" size="small">已是好友</el-tag>
          <el-button v-else size="small" type="primary" @click="addFriend">加好友</el-button>
          <el-button size="small" @click="$router.push('/chat')">私信</el-button>
        </template>
      </div>
    </div>

    <div class="uh-section">
      <div class="uh-title">Ta 的实景农场</div>
      <div v-if="!data.scenes || data.scenes.length === 0" class="uh-empty">还没有公开的实景场景</div>
      <div class="scene-grid">
        <div v-for="s in data.scenes" :key="s.id" class="scene-card" @click="openScene(s)">
          <div class="sc-cover" :style="{ backgroundImage: 'url(' + mediaUrl(s.coverUrl) + ')' }">
            <span class="sc-360">360°</span>
          </div>
          <div class="sc-body">
            <div class="sc-title">{{ s.title }}</div>
            <div class="sc-sub">{{ s.location || '未标注' }} · {{ s.photoCount }} 张</div>
          </div>
        </div>
      </div>
    </div>

    <div class="uh-section">
      <div class="uh-title">Ta 的心得</div>
      <div v-if="!data.posts || data.posts.length === 0" class="uh-empty">还没有公开的心得</div>
      <div v-for="p in data.posts" :key="p.id" class="uh-post">
        <div class="up-content">{{ p.content }}</div>
        <div v-if="p.imageList && p.imageList.length" class="up-imgs">
          <el-image
            v-for="(img, i) in p.imageList"
            :key="i"
            :src="mediaUrl(img)"
            :preview-src-list="p.imageList.map(mediaUrl)"
            :initial-index="i"
            fit="cover"
            class="up-img"
            preview-teleported
          />
        </div>
        <div v-if="p.scene" class="up-scene" @click="openScene(p.scene)">
          进入实景：{{ p.scene.title }}
        </div>
        <div class="up-foot">
          <span>{{ p.createTime }}</span>
          <span>{{ p.likeCount || 0 }} 赞 · {{ p.commentCount || 0 }} 评论</span>
        </div>
      </div>
    </div>
  </div>
</template>

<script>
import { getStoredUser } from '@/utils/authStorage'

export default {
  name: 'AgriUserHome',
  data() {
    return {
      loading: false,
      user: {},
      data: {}
    }
  },
  computed: {
    avatarText() {
      return (this.user.nickname || this.user.username || '农').slice(0, 1)
    }
  },
  created() {
    this.load()
  },
  methods: {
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
    async load() {
      const id = this.$route.params.id
      if (!id) return
      this.loading = true
      try {
        const res = await this.request.get('/community/user/' + id)
        if (res.code === '200') {
          this.data = res.data || {}
          this.user = res.data.user || {}
        } else {
          this.$message.error(res.msg || '加载失败')
        }
      } catch (e) {
        this.$message.error('加载失败')
      } finally {
        this.loading = false
      }
    },
    async addFriend() {
      const my = getStoredUser()
      if (!my) return
      const res = await this.request.post('/friendship/request', { toUserId: this.user.userId || this.user.id })
      if (res.code === '200') this.$message.success('好友申请已发送')
      else this.$message.error(res.msg || '发送失败')
    },
    openScene(scene) {
      this.$router.push('/reality-twin?scene=' + scene.id)
    }
  }
}
</script>

<style scoped>
.user-home { padding: 20px 24px 40px; background: #f4f7f5; min-height: 100vh; box-sizing: border-box; }
.uh-hero {
  display: flex;
  align-items: center;
  gap: 18px;
  background: linear-gradient(120deg, #0f766e, #059669 60%, #65a30d);
  border-radius: 18px;
  padding: 22px 26px;
  color: #fff;
  box-shadow: 0 10px 26px rgba(5, 150, 105, 0.18);
}
.uh-avatar {
  width: 72px; height: 72px; border-radius: 50%;
  background: rgba(255, 255, 255, 0.2);
  border: 2px solid rgba(255, 255, 255, 0.55);
  display: flex; align-items: center; justify-content: center;
  font-size: 28px; font-weight: 700;
}
.uh-main { flex: 1; }
.uh-name { font-size: 22px; font-weight: 700; display: flex; align-items: center; gap: 10px; }
.uh-uid { font-size: 12px; font-weight: 400; background: rgba(255,255,255,0.18); border-radius: 10px; padding: 2px 8px; }
.uh-sub { font-size: 13px; opacity: 0.9; margin-top: 6px; }
.uh-stats { display: flex; gap: 18px; font-size: 13px; margin-top: 8px; opacity: 0.95; }
.uh-actions { display: flex; align-items: center; gap: 8px; }

.uh-section { margin-top: 20px; }
.uh-title { font-size: 15px; font-weight: 600; color: #1e293b; margin-bottom: 12px; }
.uh-empty { font-size: 13px; color: #94a3b8; padding: 14px 0; }

.scene-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(210px, 1fr)); gap: 14px; }
.scene-card { background: #fff; border-radius: 14px; overflow: hidden; cursor: pointer; box-shadow: 0 2px 12px rgba(15,23,42,0.06); }
.scene-card:hover { box-shadow: 0 8px 22px rgba(15,23,42,0.12); }
.sc-cover { height: 130px; background-size: cover; background-position: center; background-color: #d1fae5; position: relative; }
.sc-360 { position: absolute; right: 8px; bottom: 8px; background: rgba(4,120,87,0.88); color: #fff; font-size: 11px; border-radius: 7px; padding: 2px 7px; }
.sc-body { padding: 10px 12px 14px; }
.sc-title { font-size: 14px; font-weight: 600; color: #1e293b; }
.sc-sub { font-size: 11px; color: #94a3b8; margin-top: 4px; }

.uh-post { background: #fff; border-radius: 14px; padding: 16px 18px; margin-bottom: 12px; box-shadow: 0 2px 12px rgba(15,23,42,0.05); }
.up-content { font-size: 14px; color: #334155; line-height: 1.75; }
.up-imgs { display: grid; grid-template-columns: repeat(auto-fill, minmax(110px, 1fr)); gap: 8px; margin-top: 10px; }
.up-img { width: 100%; height: 110px; border-radius: 9px; cursor: zoom-in; }
.up-scene { margin-top: 10px; display: inline-block; font-size: 12px; color: #047857; background: #ecfdf5; border-radius: 8px; padding: 5px 10px; cursor: pointer; }
.up-foot { display: flex; justify-content: space-between; font-size: 11px; color: #94a3b8; margin-top: 10px; }
</style>
