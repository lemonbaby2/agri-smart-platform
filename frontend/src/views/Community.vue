<template>
  <div class="agri-circle">
    <!-- ============ 顶部 ============ -->
    <div class="circle-hero">
      <div class="hero-left">
        <div class="hero-title">
          农友圈
          <span class="hero-tag">AgriCircle</span>
        </div>
        <p class="hero-sub">
          农业工作者的心得、见解与农场实景 —— 每一块地都能被同行「走进去」看一眼
        </p>
      </div>
      <div class="hero-right">
        <div class="my-id-card">
          <div class="my-id-label">我的农友 ID</div>
          <div class="my-id-value">{{ myUid || '——' }}</div>
          <el-button link size="small" @click="copyUid">复制</el-button>
        </div>
        <el-button type="primary" class="publish-btn" @click="openPublish">
          <el-icon><EditPen /></el-icon>
          <span>发布心得</span>
        </el-button>
      </div>
    </div>

    <div class="circle-body">
      <!-- ============ 左：动态流 ============ -->
      <div class="feed-col">
        <div class="feed-tabs">
          <div
            v-for="t in tabs"
            :key="t.key"
            class="feed-tab"
            :class="{ active: scope === t.key }"
            @click="switchScope(t.key)"
          >
            {{ t.label }}
            <span v-if="t.key === 'friends' && friendCount" class="tab-dot">{{ friendCount }}</span>
          </div>
          <div class="feed-refresh" @click="loadFeed">
            <el-icon><Refresh /></el-icon><span>刷新</span>
          </div>
        </div>

        <div class="tag-row">
          <span
            class="tag-chip"
            :class="{ active: !activeTag }"
            @click="filterTag('')"
          >全部话题</span>
          <span
            v-for="t in hotTags"
            :key="t.tag"
            class="tag-chip"
            :class="{ active: activeTag === t.tag }"
            @click="filterTag(t.tag)"
          ># {{ t.tag }}</span>
        </div>

        <!-- 发布框（快捷输入） -->
        <div v-if="scope !== 'friends'" class="quick-post">
          <div class="qp-avatar">{{ avatarText }}</div>
          <div class="qp-input" @click="openPublish">
            今天地里发生了什么？说说你的判断和经验…
          </div>
          <el-button size="small" type="primary" @click="openPublish">写一条</el-button>
        </div>

        <div v-loading="loading" class="feed-list">
          <div v-if="!loading && feed.length === 0" class="empty-box">
            <el-icon class="empty-icon"><ChatLineSquare /></el-icon>
            <p>{{ emptyText }}</p>
            <el-button v-if="scope === 'mine'" type="primary" plain @click="openPublish">发布第一条心得</el-button>
          </div>

          <div v-for="post in feed" :key="post.id" class="post-card">
            <div class="post-head">
              <div class="avatar" @click="goUser(post.userId)">{{ (post.author && post.author.nickname || '农').slice(0, 1) }}</div>
              <div class="post-meta">
                <div class="meta-top">
                  <span class="nickname" @click="goUser(post.userId)">{{ post.author && post.author.nickname }}</span>
                  <span class="uid">ID {{ post.author && post.author.uid }}</span>
                  <span v-if="post.author && post.author.role === 'ROLE_ADMIN'" class="role-tag">平台</span>
                </div>
                <div class="meta-bottom">
                  <span>{{ post.createTime }}</span>
                  <span class="vis-tag">{{ visibilityText(post.visibility) }}</span>
                </div>
              </div>
              <el-dropdown
                v-if="post.userId === myId"
                trigger="click"
                @command="(cmd) => onPostCommand(cmd, post)"
              >
                <span class="post-more"><el-icon><MoreFilled /></el-icon></span>
                <template #dropdown>
                  <el-dropdown-menu>
                    <el-dropdown-item command="edit">编辑</el-dropdown-item>
                    <el-dropdown-item command="delete">删除</el-dropdown-item>
                  </el-dropdown-menu>
                </template>
              </el-dropdown>
            </div>

            <div v-if="post.content" class="post-content" v-html="linkify(post.content)"></div>

            <div v-if="post.imageList && post.imageList.length" class="post-images">
              <el-image
                v-for="(img, idx) in post.imageList"
                :key="idx"
                :src="mediaUrl(img)"
                :preview-src-list="post.imageList.map(mediaUrl)"
                :initial-index="idx"
                fit="cover"
                class="post-img"
                preview-teleported
              />
            </div>

            <!-- 关联的实景孪生场景 -->
            <div v-if="post.scene" class="scene-link" @click="openScene(post.scene)">
              <div class="scene-thumb" :style="{ backgroundImage: 'url(' + mediaUrl(post.scene.coverUrl) + ')' }">
                <span class="scene-360">360°</span>
              </div>
              <div class="scene-info">
                <div class="scene-title">{{ post.scene.title }}</div>
                <div class="scene-sub">
                  {{ post.scene.location || '未标注位置' }} · {{ post.scene.photoCount }} 张环拍 ·
                  点击进入实景
                </div>
              </div>
              <el-icon class="scene-arrow"><ArrowRight /></el-icon>
            </div>

            <div class="post-tags" v-if="post.tags">
              <span v-for="t in splitTags(post.tags)" :key="t" class="tag-mini" @click="filterTag(t)"># {{ t }}</span>
            </div>

            <div class="post-actions">
              <span class="action" :class="{ liked: post.liked }" @click="toggleLike(post)">
                <el-icon><StarFilled v-if="post.liked" /><Star v-else /></el-icon>
                {{ post.likeCount || 0 }}
              </span>
              <span class="action" @click="toggleComments(post)">
                <el-icon><ChatDotRound /></el-icon>
                {{ post.commentCount || 0 }}
              </span>
              <span class="action" @click="sharePost(post)">
                <el-icon><Share /></el-icon>分享
              </span>
            </div>

            <div v-if="post.showComments" class="comment-zone">
              <div v-if="post.comments && post.comments.length" class="comment-list">
                <div v-for="c in post.comments" :key="c.id" class="comment-item">
                  <span class="c-name">{{ c.author && c.author.nickname }}：</span>
                  <span class="c-text">{{ c.content }}</span>
                  <span class="c-time">{{ c.createTime }}</span>
                </div>
              </div>
              <div class="comment-input">
                <el-input
                  v-model="post.commentDraft"
                  size="small"
                  maxlength="200"
                  placeholder="说点什么，或者给出你的经验判断…"
                  @keyup.enter="submitComment(post)"
                />
                <el-button size="small" type="primary" @click="submitComment(post)">发送</el-button>
              </div>
            </div>
          </div>
        </div>
      </div>

      <!-- ============ 右：社交与孪生 ============ -->
      <div class="side-col">
        <div class="side-card online-entry" @click="$router.push('/online-farmers')">
          <div class="oe-left">
            <div class="side-title">农户在线看板</div>
            <div class="oe-sub">实时查看在线农户、好友数与农场动态</div>
          </div>
          <div class="oe-count">
            <em>{{ stats.totalUsers || 0 }}<span>注册</span></em>
            {{ stats.onlineUsers || 0 }}<span>在线</span>
          </div>
          <el-icon class="oe-arrow"><ArrowRight /></el-icon>
        </div>

        <div class="side-card">
          <div class="side-title">找同行 · 加好友</div>
          <div class="search-row">
            <el-input
              v-model="searchUid"
              size="small"
              placeholder="输入对方 6 位农友 ID"
              maxlength="12"
              @keyup.enter="doSearch"
            />
            <el-button size="small" type="primary" :loading="searching" @click="doSearch">搜索</el-button>
          </div>
          <div v-if="searchResult" class="search-result">
            <div class="sr-avatar">{{ (searchResult.nickname || '农').slice(0, 1) }}</div>
            <div class="sr-info">
              <div class="sr-name">{{ searchResult.nickname }}</div>
              <div class="sr-sub">ID {{ searchResult.uid }} · {{ searchResult.address || '地址未填' }}</div>
            </div>
            <el-tag v-if="searchResult.isFriend" type="success" size="small">已是好友</el-tag>
            <el-button v-else size="small" type="primary" @click="sendFriendRequest">加好友</el-button>
          </div>
          <div v-if="searchMsg" class="search-msg">{{ searchMsg }}</div>
        </div>

        <div class="side-card">
          <div class="side-title">
            我的好友
            <span class="side-count">{{ friends.length }}</span>
          </div>
          <div v-if="friendRequests.length" class="req-box">
            <div class="req-title">待处理申请（{{ friendRequests.length }}）</div>
            <div v-for="r in friendRequests" :key="r.requestId || r.id" class="req-item">
              <span class="req-name">{{ r.fromNickname || r.fromUsername }}</span>
              <span class="req-ops">
                <el-button link size="small" type="primary" @click="handleRequest(r, 'accept')">同意</el-button>
                <el-button link size="small" @click="handleRequest(r, 'reject')">忽略</el-button>
              </span>
            </div>
          </div>
          <div v-if="friends.length === 0" class="side-empty">还没有好友，输入同事的农友 ID 添加</div>
          <div v-for="f in friends" :key="f.userId" class="friend-item" @click="goUser(f.userId)">
            <div class="avatar small">{{ (f.nickname || f.username || '农').slice(0, 1) }}</div>
            <div class="friend-info">
              <div class="friend-name">{{ f.nickname || f.username }}</div>
              <div class="friend-sub">ID {{ f.uid }}</div>
            </div>
            <el-button link size="small" @click.stop="goChat(f)">私信</el-button>
          </div>
        </div>

        <div class="side-card">
          <div class="side-title">
            我的实景农场
            <el-button link size="small" type="primary" @click="goTwin()">去采集</el-button>
          </div>
          <div v-if="myScenes.length === 0" class="side-empty">
            还没有 360° 环拍场景。举起手机绕地一圈拍 8~12 张，上传即可生成可旋转的农场实景。
          </div>
          <div v-for="s in myScenes" :key="s.id" class="my-scene" @click="openScene(s)">
            <div class="my-scene-thumb" :style="{ backgroundImage: 'url(' + mediaUrl(s.coverUrl) + ')' }"></div>
            <div class="my-scene-info">
              <div class="my-scene-title">{{ s.title }}</div>
              <div class="my-scene-sub">{{ s.photoCount }} 张 · 浏览 {{ s.viewCount }}</div>
            </div>
          </div>
        </div>

        <div class="side-card stats-card">
          <div class="side-title">协作数据</div>
          <div class="stats-grid">
            <div class="stat-item"><div class="stat-num">{{ stats.postCount || 0 }}</div><div class="stat-label">心得</div></div>
            <div class="stat-item"><div class="stat-num">{{ stats.sceneCount || 0 }}</div><div class="stat-label">实景农场</div></div>
            <div class="stat-item"><div class="stat-num">{{ stats.photoCount || 0 }}</div><div class="stat-label">环拍照片</div></div>
            <div class="stat-item"><div class="stat-num">{{ stats.friendPairs || 0 }}</div><div class="stat-label">好友对</div></div>
            <div class="stat-item"><div class="stat-num">{{ stats.viewCount || 0 }}</div><div class="stat-label">场景浏览</div></div>
            <div class="stat-item"><div class="stat-num">{{ stats.likeCount || 0 }}</div><div class="stat-label">获赞</div></div>
          </div>
        </div>
      </div>
    </div>

    <!-- ============ 发布对话框 ============ -->
    <el-dialog v-model="publishVisible" title="发布心得" width="620px" class="publish-dialog" destroy-on-close>
      <div class="pd-body">
        <el-input
          v-model="form.content"
          type="textarea"
          :rows="5"
          maxlength="2000"
          show-word-limit
          placeholder="记录今天的农事判断：什么现象、你怎么判断、最后怎么处理、结果如何…"
        />
        <div class="pd-row">
          <span class="pd-label">配图（最多 9 张）</span>
          <el-upload
            v-model:file-list="fileList"
            list-type="picture-card"
            :http-request="uploadImage"
            :limit="9"
            accept="image/*"
            :on-remove="syncImages"
            :on-success="syncImages"
          >
            <el-icon><Plus /></el-icon>
          </el-upload>
        </div>
        <div class="pd-row">
          <span class="pd-label">话题标签</span>
          <el-input v-model="form.tags" size="default" placeholder="如：番茄灰霉病,水肥一体,嫁接苗（逗号分隔）" />
        </div>
        <div class="pd-row">
          <span class="pd-label">关联实景农场</span>
          <el-select v-model="form.sceneId" clearable placeholder="可选：让同行点进你的地里看看" style="width:100%">
            <el-option v-for="s in myScenes" :key="s.id" :label="s.title" :value="s.id" />
          </el-select>
        </div>
        <div class="pd-row">
          <span class="pd-label">谁可以看</span>
          <el-radio-group v-model="form.visibility">
            <el-radio :value="1">公开</el-radio>
            <el-radio :value="2">仅好友</el-radio>
            <el-radio :value="3">仅自己</el-radio>
          </el-radio-group>
        </div>
      </div>
      <template #footer>
        <el-button @click="publishVisible = false">取消</el-button>
        <el-button type="primary" :loading="publishing" @click="submitPost">发布</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script>
import {
  EditPen, Refresh, ChatLineSquare, ChatDotRound, Star, StarFilled,
  Share, MoreFilled, ArrowRight, Plus
} from '@element-plus/icons-vue'
import { getStoredUser } from '@/utils/authStorage'

export default {
  name: 'AgriCircle',
  components: {
    EditPen, Refresh, ChatLineSquare, ChatDotRound, Star, StarFilled,
    Share, MoreFilled, ArrowRight, Plus
  },
  data() {
    return {
      tabs: [
        { key: 'public', label: '同行广场' },
        { key: 'friends', label: '好友动态' },
        { key: 'mine', label: '我的发布' }
      ],
      scope: 'public',
      activeTag: '',
      feed: [],
      loading: false,
      hotTags: [],
      stats: {},
      myUid: '',
      myId: null,
      nickname: '',
      friends: [],
      friendCount: 0,
      friendRequests: [],
      myScenes: [],
      searchUid: '',
      searching: false,
      searchResult: null,
      searchMsg: '',
      publishVisible: false,
      publishing: false,
      form: {
        id: null,
        content: '',
        tags: '',
        sceneId: null,
        visibility: 1
      },
      fileList: [],
      images: []
    }
  },
  computed: {
    avatarText() {
      return (this.nickname || '农').slice(0, 1)
    },
    emptyText() {
      if (this.scope === 'friends') return '好友还没有动态。先去「找同行」加几个同行，或邀请同事实名注册。'
      if (this.scope === 'mine') return '还没有发布过心得。'
      return '还没有人发布心得，来做第一个分享的人。'
    }
  },
  created() {
    const user = getStoredUser() || {}
    if (user && user.id) {
      this.myId = user.id
      this.myUid = user.uid || ''
      this.nickname = user.nickname || user.username || ''
    }
    this.loadFeed()
    this.loadSide()
    // 注册人数与好友申请实时刷新：15s 一轮，切回页面立刻刷一次
    this.sideTimer = setInterval(() => this.loadSide(), 15000)
    this.onVisible = () => {
      if (document.visibilityState === 'visible') this.loadSide()
    }
    document.addEventListener('visibilitychange', this.onVisible)
  },
  beforeUnmount() {
    if (this.sideTimer) clearInterval(this.sideTimer)
    if (this.onVisible) document.removeEventListener('visibilitychange', this.onVisible)
  },
  methods: {
    // ---------- 工具 ----------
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
    visibilityText(v) {
      return { 1: '公开', 2: '仅好友', 3: '仅自己' }[v] || '公开'
    },
    splitTags(tags) {
      if (!tags) return []
      return String(tags).split(/[,，\s]+/).filter(Boolean).slice(0, 6)
    },
    linkify(text) {
      // v-html 前必须把 HTML 特殊字符全部转义，否则心得内容可注入脚本。
      // 话题高亮只在转义后的纯文本上做，不能再产生用户可控的属性。
      return String(text || '')
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;')
        .replace(/'/g, '&#39;')
        .replace(/#([^\s#&<>"']{1,20})/g, '<span class="inline-tag">#$1</span>')
        .replace(/\n/g, '<br/>')
    },
    copyUid() {
      if (!this.myUid) return
      navigator.clipboard.writeText(this.myUid)
        .then(() => this.$message.success('已复制：' + this.myUid))
        .catch(() => this.$message.info('你的农友 ID：' + this.myUid))
    },
    goUser(userId) {
      if (!userId) return
      this.$router.push({ path: '/user-home/' + userId })
    },
    goChat(friend) {
      this.$router.push('/chat')
      this.$message.info('已打开消息中心，可在左侧选择 ' + (friend.nickname || friend.username))
    },
    goTwin(scene) {
      if (scene && scene.id) this.$router.push('/reality-twin?scene=' + scene.id)
      else this.$router.push('/reality-twin')
    },
    openScene(scene) {
      this.$router.push('/reality-twin?scene=' + scene.id)
    },
    sharePost(post) {
      // 路由是 history 模式（/app/community），不能再拼 #/community，否则分享出去是 404。
      const base = (import.meta.env.VUE_APP_SPA_BASE || '/').replace(/\/$/, '')
      const url = window.location.origin + base + '/community?post=' + post.id
      navigator.clipboard.writeText(url)
        .then(() => this.$message.success('链接已复制，可发给好友'))
        .catch(() => this.$message.info(url))
    },

    // ---------- 数据 ----------
    async loadFeed() {
      this.loading = true
      try {
        const res = await this.request.get('/community/feed', {
          params: { scope: this.scope, tag: this.activeTag || undefined, page: 1, size: 20 }
        })
        if (res.code === '200') {
          this.feed = (res.data || []).map(p => ({ ...p, showComments: false, comments: [], commentDraft: '' }))
        } else {
          this.$message.error(res.msg || '加载失败')
        }
      } catch (e) {
        this.$message.error('加载失败，请检查后端服务')
      } finally {
        this.loading = false
      }
    },
    async loadSide() {
      try {
        const [st, fr, rq, sc, pres] = await Promise.all([
          this.request.get('/community/stats'),
          this.request.get('/friendship/list'),
          this.request.get('/friendship/requests'),
          this.request.get('/community/scene/list', { params: { scope: 'mine' } }),
          this.request.get('/community/presence/public')
        ])
        if (st.code === '200') {
          this.stats = st.data || {}
        }
        if (st.code === '200') this.hotTags = (st.data && st.data.hotTags) || []
        if (pres && pres.code === '200') {
          this.stats = {
            ...this.stats,
            onlineUsers: pres.data.onlineUsers,
            totalUsers: pres.data.totalUsers,
            todayUsers: pres.data.todayUsers,
            friendPairs: pres.data.friendPairs
          }
        }
        if (fr.code === '200') {
          this.friends = fr.data || []
          this.friendCount = this.friends.length
        }
        if (rq.code === '200') this.friendRequests = rq.data || []
        if (sc.code === '200') this.myScenes = sc.data || []
      } catch (e) { /* 静默 */ }
    },
    switchScope(key) {
      this.scope = key
      this.loadFeed()
    },
    filterTag(tag) {
      this.activeTag = this.activeTag === tag ? '' : tag
      this.loadFeed()
    },

    // ---------- 发布 ----------
    openPublish() {
      this.form = { id: null, content: '', tags: '', sceneId: null, visibility: 1 }
      this.fileList = []
      this.images = []
      this.publishVisible = true
      if (this.myScenes.length === 0) {
        this.request.get('/community/scene/list', { params: { scope: 'mine' } })
          .then(res => { if (res.code === '200') this.myScenes = res.data || [] })
          .catch(() => {})
      }
    },
    uploadImage(option) {
      const fd = new FormData()
      fd.append('file', option.file)
      const stored = getStoredUser() || {}
      const token = stored.token || ''
      return this.request.post('/file/upload', fd, {
        headers: { 'Content-Type': 'multipart/form-data', token, Authorization: token ? 'Bearer ' + token : '' }
      }).then(res => {
        if (res.code === '200') {
          this.images.push(res.data)
          this.syncImages()
          option.onSuccess && option.onSuccess(res)
        } else {
          this.$message.error(res.msg || '上传失败')
          option.onError && option.onError(new Error(res.msg))
        }
        return res
      }).catch(err => {
        this.$message.error('上传失败，请检查文件大小（≤20MB）')
        option.onError && option.onError(err)
        throw err
      })
    },
    syncImages() {
      // el-upload 移除图片后，以 fileList 里已完成项重建 images
      const urls = (this.fileList || [])
        .map(f => (f.response && f.response.data) || f.url)
        .filter(u => u && /\.(jpg|jpeg|png|gif|bmp|webp)$/i.test(u))
      if (urls.length) this.images = urls
    },
    async submitPost() {
      if (!this.form.content.trim() && this.images.length === 0) {
        this.$message.warning('写点内容或配一张图再发布')
        return
      }
      this.publishing = true
      try {
        const res = await this.request.post('/community/post/save', {
          id: this.form.id,
          content: this.form.content,
          images: this.images,
          tags: this.form.tags,
          sceneId: this.form.sceneId,
          visibility: this.form.visibility
        })
        if (res.code === '200') {
          this.$message.success('已发布')
          this.publishVisible = false
          if (this.scope === 'friends' || this.scope === 'public') this.scope = 'public'
          this.loadFeed()
          this.loadSide()
        } else {
          this.$message.error(res.msg || '发布失败')
        }
      } catch (e) {
        this.$message.error('发布失败')
      } finally {
        this.publishing = false
      }
    },
    onPostCommand(cmd, post) {
      if (cmd === 'delete') {
        this.$confirm('删除后不可恢复，确定删除这条心得？', '提示', { type: 'warning' }).then(async () => {
          const res = await this.request.delete('/community/post/' + post.id)
          if (res.code === '200') {
            this.$message.success('已删除')
            this.loadFeed()
          } else {
            this.$message.error(res.msg || '删除失败')
          }
        }).catch(() => {})
      } else if (cmd === 'edit') {
        this.form = {
          id: post.id,
          content: post.content || '',
          tags: post.tags || '',
          sceneId: post.sceneId || null,
          visibility: post.visibility || 1
        }
        this.fileList = (post.imageList || []).map((u, i) => ({ name: 'p' + i, url: this.mediaUrl(u), response: { data: u } }))
        this.images = (post.imageList || []).slice()
        this.publishVisible = true
      }
    },

    // ---------- 互动 ----------
    async toggleLike(post) {
      const res = await this.request.post('/community/post/' + post.id + '/like')
      if (res.code === '200') {
        post.liked = res.data.liked
        post.likeCount = res.data.likeCount
      }
    },
    async toggleComments(post) {
      post.showComments = !post.showComments
      if (post.showComments && (!post.comments || post.comments.length === 0)) {
        const res = await this.request.get('/community/post/' + post.id + '/comments')
        if (res.code === '200') post.comments = res.data || []
      }
    },
    async submitComment(post) {
      const content = (post.commentDraft || '').trim()
      if (!content) return
      const res = await this.request.post('/community/post/' + post.id + '/comment', { content })
      if (res.code === '200') {
        post.comments.push(res.data)
        post.commentDraft = ''
        post.commentCount = (post.commentCount || 0) + 1
      } else {
        this.$message.error(res.msg || '评论失败')
      }
    },

    // ---------- 好友 ----------
    async doSearch() {
      const uid = (this.searchUid || '').trim()
      if (!uid) {
        this.$message.warning('请输入对方的农友 ID')
        return
      }
      this.searching = true
      this.searchResult = null
      this.searchMsg = ''
      try {
        const res = await this.request.get('/friendship/search', { params: { uid } })
        if (res.code === '200' && res.data && res.data.user) {
          this.searchResult = { ...res.data.user, isFriend: res.data.isFriend }
        } else {
          this.searchMsg = res.msg || '未找到该用户'
        }
      } catch (e) {
        this.searchMsg = '搜索失败，请稍后重试'
      } finally {
        this.searching = false
      }
    },
    async sendFriendRequest() {
      if (!this.searchResult) return
      const res = await this.request.post('/friendship/request', { toUserId: this.searchResult.id })
      if (res.code === '200') {
        this.$message.success('好友申请已发送，等待对方同意')
      } else {
        this.$message.error(res.msg || '发送失败')
      }
    },
    async handleRequest(req, action) {
      const id = req.requestId || req.id
      const res = await this.request.post('/friendship/requests/' + id + '/' + action)
      if (res.code === '200') {
        this.$message.success(action === 'accept' ? '已添加好友' : '已忽略')
        this.loadSide()
      }
    }
  }
}
</script>

<style scoped>
.agri-circle {
  min-height: 100vh;
  background: #f4f7f5;
  padding: 20px 24px 48px;
  box-sizing: border-box;
}

/* hero */
.circle-hero {
  display: flex;
  align-items: center;
  justify-content: space-between;
  background: linear-gradient(120deg, #0f766e 0%, #059669 55%, #65a30d 100%);
  border-radius: 18px;
  padding: 22px 28px;
  color: #fff;
  box-shadow: 0 12px 30px rgba(5, 150, 105, 0.18);
}
.hero-title {
  font-size: 26px;
  font-weight: 700;
  letter-spacing: 1px;
  display: flex;
  align-items: center;
  gap: 10px;
}
.hero-tag {
  font-size: 12px;
  font-weight: 400;
  padding: 2px 8px;
  border: 1px solid rgba(255, 255, 255, 0.5);
  border-radius: 10px;
  opacity: 0.9;
}
.hero-sub {
  margin: 8px 0 0;
  font-size: 13px;
  opacity: 0.92;
}
.hero-right {
  display: flex;
  align-items: center;
  gap: 16px;
}
.my-id-card {
  background: rgba(255, 255, 255, 0.15);
  border: 1px solid rgba(255, 255, 255, 0.25);
  border-radius: 12px;
  padding: 8px 14px;
  display: flex;
  align-items: center;
  gap: 8px;
}
.my-id-label { font-size: 12px; opacity: 0.85; }
.my-id-value { font-size: 18px; font-weight: 700; letter-spacing: 2px; }
.my-id-card :deep(.el-button) { color: #eafff5; }
.hero-right .publish-btn,
.hero-right .publish-btn:focus {
  background: #ffffff !important;
  color: #047857 !important;
  border: none !important;
  font-weight: 700;
  box-shadow: 0 4px 12px rgba(0, 0, 0, 0.10);
}
.hero-right .publish-btn:hover {
  background: #ecfdf5 !important;
  color: #065f46 !important;
}

/* body */
.circle-body {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 320px;
  gap: 18px;
  margin-top: 18px;
  align-items: start;
}
.feed-col { min-width: 0; }
.feed-tabs {
  display: flex;
  align-items: center;
  gap: 6px;
  background: #fff;
  border-radius: 12px;
  padding: 6px 10px;
  box-shadow: 0 2px 10px rgba(15, 23, 42, 0.04);
}
.feed-tab {
  padding: 8px 16px;
  border-radius: 9px;
  font-size: 14px;
  color: #475569;
  cursor: pointer;
  transition: all 0.2s;
  display: flex;
  align-items: center;
  gap: 6px;
}
.feed-tab:hover { background: #f1f5f9; }
.feed-tab.active { background: #ecfdf5; color: #047857; font-weight: 600; }
.tab-dot {
  background: #059669;
  color: #fff;
  font-size: 11px;
  border-radius: 8px;
  padding: 0 5px;
}
.feed-refresh {
  margin-left: auto;
  font-size: 12px;
  color: #64748b;
  cursor: pointer;
  display: flex;
  align-items: center;
  gap: 4px;
}
.feed-refresh:hover { color: #059669; }

.tag-row {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin: 12px 0;
}
.tag-chip {
  font-size: 12px;
  color: #475569;
  background: #fff;
  border: 1px solid #e2e8f0;
  border-radius: 14px;
  padding: 4px 12px;
  cursor: pointer;
  transition: all 0.2s;
}
.tag-chip:hover { border-color: #34d399; color: #047857; }
.tag-chip.active { background: #059669; border-color: #059669; color: #fff; }

.quick-post {
  display: flex;
  align-items: center;
  gap: 12px;
  background: #fff;
  border-radius: 12px;
  padding: 14px 16px;
  margin-bottom: 14px;
  box-shadow: 0 2px 10px rgba(15, 23, 42, 0.04);
}
.qp-avatar, .avatar {
  width: 38px;
  height: 38px;
  border-radius: 50%;
  background: linear-gradient(135deg, #34d399, #0d9488);
  color: #fff;
  display: flex;
  align-items: center;
  justify-content: center;
  font-weight: 600;
  flex-shrink: 0;
  cursor: pointer;
}
.avatar.small { width: 32px; height: 32px; font-size: 13px; }
.qp-input {
  flex: 1;
  background: #f8fafc;
  border-radius: 9px;
  padding: 10px 14px;
  color: #94a3b8;
  font-size: 13px;
  cursor: text;
}
.qp-input:hover { background: #f1f5f9; }

.post-card {
  background: #fff;
  border-radius: 14px;
  padding: 18px 20px;
  margin-bottom: 14px;
  box-shadow: 0 2px 12px rgba(15, 23, 42, 0.05);
  transition: box-shadow 0.2s;
}
.post-card:hover { box-shadow: 0 6px 20px rgba(15, 23, 42, 0.08); }
.post-head { display: flex; align-items: flex-start; gap: 12px; }
.post-meta { flex: 1; min-width: 0; }
.meta-top { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.nickname { font-weight: 600; color: #1e293b; cursor: pointer; }
.nickname:hover { color: #059669; }
.uid { font-size: 11px; color: #94a3b8; }
.role-tag {
  font-size: 10px;
  color: #7c3aed;
  background: #f5f3ff;
  border-radius: 6px;
  padding: 1px 6px;
}
.meta-bottom { display: flex; gap: 8px; font-size: 11px; color: #94a3b8; margin-top: 3px; }
.vis-tag { color: #64748b; }
.post-more { color: #94a3b8; cursor: pointer; padding: 4px; }
.post-content {
  margin: 12px 0 10px;
  font-size: 14px;
  line-height: 1.75;
  color: #334155;
  word-break: break-word;
}
.post-content :deep(.inline-tag) { color: #059669; font-weight: 500; }

.post-images {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(120px, 1fr));
  gap: 8px;
  margin-bottom: 10px;
}
.post-img {
  width: 100%;
  height: 120px;
  border-radius: 10px;
  cursor: zoom-in;
}
.scene-link {
  display: flex;
  align-items: center;
  gap: 12px;
  background: linear-gradient(100deg, #ecfdf5, #f0fdf4);
  border: 1px solid #d1fae5;
  border-radius: 12px;
  padding: 10px 12px;
  cursor: pointer;
  margin: 10px 0;
}
.scene-link:hover { border-color: #6ee7b7; }
.scene-thumb {
  width: 92px;
  height: 62px;
  border-radius: 9px;
  background-size: cover;
  background-position: center;
  position: relative;
  flex-shrink: 0;
  background-color: #d1fae5;
}
.scene-360 {
  position: absolute;
  right: 4px;
  bottom: 4px;
  font-size: 10px;
  color: #fff;
  background: rgba(4, 120, 87, 0.85);
  border-radius: 6px;
  padding: 1px 5px;
}
.scene-info { flex: 1; min-width: 0; }
.scene-title { font-size: 14px; font-weight: 600; color: #065f46; }
.scene-sub { font-size: 11px; color: #047857; opacity: 0.8; margin-top: 3px; }
.scene-arrow { color: #059669; }

.post-tags { display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 6px; }
.tag-mini { font-size: 12px; color: #0d9488; cursor: pointer; }
.tag-mini:hover { text-decoration: underline; }

.post-actions {
  display: flex;
  gap: 26px;
  border-top: 1px solid #f1f5f9;
  padding-top: 10px;
  margin-top: 8px;
  color: #64748b;
  font-size: 13px;
}
.action { display: flex; align-items: center; gap: 5px; cursor: pointer; }
.action:hover { color: #059669; }
.action.liked { color: #f59e0b; }

.comment-zone { margin-top: 10px; background: #f8fafc; border-radius: 10px; padding: 10px 12px; }
.comment-item { font-size: 13px; color: #334155; line-height: 1.7; }
.c-name { color: #0f766e; font-weight: 500; }
.c-time { font-size: 11px; color: #94a3b8; margin-left: 6px; }
.comment-input { display: flex; gap: 8px; margin-top: 8px; }

.empty-box { text-align: center; padding: 48px 0; color: #94a3b8; }
.empty-icon { font-size: 42px; color: #cbd5e1; }

/* side */
.side-col { display: flex; flex-direction: column; gap: 14px; }
.side-card {
  background: #fff;
  border-radius: 14px;
  padding: 16px;
  box-shadow: 0 2px 12px rgba(15, 23, 42, 0.05);
}
.side-title {
  font-size: 14px;
  font-weight: 600;
  color: #1e293b;
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 12px;
}
.side-count {
  background: #ecfdf5;
  color: #047857;
  font-size: 11px;
  border-radius: 8px;
  padding: 0 6px;
}
.side-title :deep(.el-button) { margin-left: auto; font-size: 12px; }
.search-row { display: flex; gap: 8px; }
.search-result {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-top: 12px;
  background: #f8fafc;
  border-radius: 10px;
  padding: 10px;
}
.sr-avatar {
  width: 34px; height: 34px; border-radius: 50%;
  background: linear-gradient(135deg, #34d399, #0d9488);
  color: #fff; display: flex; align-items: center; justify-content: center;
  font-weight: 600; flex-shrink: 0;
}
.sr-info { flex: 1; min-width: 0; }
.sr-name { font-size: 13px; font-weight: 600; color: #1e293b; }
.sr-sub { font-size: 11px; color: #94a3b8; margin-top: 2px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.search-msg { font-size: 12px; color: #ef4444; margin-top: 8px; }
.side-empty { font-size: 12px; color: #94a3b8; line-height: 1.7; }

.req-box { background: #fffbeb; border-radius: 10px; padding: 8px 10px; margin-bottom: 10px; }
.req-title { font-size: 12px; color: #b45309; margin-bottom: 4px; }
.req-item { display: flex; align-items: center; justify-content: space-between; font-size: 12px; color: #78350f; }

.friend-item {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 7px 0;
  cursor: pointer;
  border-bottom: 1px dashed #f1f5f9;
}
.friend-item:last-child { border-bottom: none; }
.friend-info { flex: 1; min-width: 0; }
.friend-name { font-size: 13px; color: #1e293b; }
.friend-sub { font-size: 11px; color: #94a3b8; }

.my-scene {
  display: flex;
  gap: 10px;
  align-items: center;
  padding: 8px;
  border-radius: 10px;
  cursor: pointer;
  transition: background 0.2s;
}
.my-scene:hover { background: #f0fdf4; }
.my-scene-thumb {
  width: 62px; height: 44px; border-radius: 8px;
  background-size: cover; background-position: center; background-color: #d1fae5;
  flex-shrink: 0;
}
.my-scene-title { font-size: 13px; color: #1e293b; font-weight: 500; }
.my-scene-sub { font-size: 11px; color: #94a3b8; margin-top: 3px; }

.stats-card .stats-grid { display: grid; grid-template-columns: repeat(3, 1fr); gap: 10px 6px; }
.stat-item { text-align: center; }
.stat-num { font-size: 20px; font-weight: 700; color: #047857; }
.stat-label { font-size: 11px; color: #94a3b8; }

/* 在线看板入口 */
.online-entry { display: flex; align-items: center; gap: 10px; cursor: pointer; transition: box-shadow .2s; }
.online-entry:hover { box-shadow: 0 6px 18px rgba(5,150,105,.12); }
.oe-left { flex: 1; min-width: 0; }
.oe-sub { font-size: 11px; color: #94a3b8; margin-top: 4px; }
.oe-count { display: flex; align-items: center; gap: 14px; font-size: 22px; font-weight: 700; color: #059669; line-height: 1; }
.oe-count span { display: block; font-size: 10px; color: #94a3b8; font-weight: 400; margin-top: 3px; }
.oe-count em { font-style: normal; color: #0f766e; }
.oe-arrow { color: #94a3b8; }

/* dialog */
.pd-body { display: flex; flex-direction: column; gap: 14px; }
.pd-row { display: flex; flex-direction: column; gap: 8px; }
.pd-label { font-size: 12px; color: #64748b; }
.pd-row :deep(.el-upload--picture-card) { width: 78px; height: 78px; }
.pd-row :deep(.el-upload-list--picture-card .el-upload-list__item) { width: 78px; height: 78px; }

@media (max-width: 1000px) {
  .agri-circle { padding: 10px; overflow-x: hidden; }
  .circle-body { grid-template-columns: 1fr; }
  .circle-hero { flex-direction: column; align-items: flex-start; gap: 14px; padding: 18px; }
  .hero-right { width: 100%; justify-content: space-between; gap: 10px; flex-wrap: wrap; }
  .post-img { height: 96px; }

  /* 窄屏防挤压：ID 卡、发布按钮、tab、刷新、快捷发布按钮全部不换行 */
  .my-id-card { padding: 7px 10px; gap: 6px; }
  .my-id-label { white-space: nowrap; }
  .my-id-value { font-size: 16px; letter-spacing: 1px; }
  .publish-btn { flex-shrink: 0; white-space: nowrap; }
  .feed-tabs { overflow-x: auto; -webkit-overflow-scrolling: touch; }
  .feed-tab { white-space: nowrap; flex-shrink: 0; padding: 8px 12px; font-size: 13px; }
  .feed-refresh { flex-shrink: 0; white-space: nowrap; }
  .quick-post .el-button { flex-shrink: 0; white-space: nowrap; }
  .qp-input { font-size: 12px; }
  .post-actions { gap: 18px; }
}
</style>
