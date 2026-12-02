<template>
  <div class="online-board">
    <div class="ob-hero">
      <div class="ob-title">
        农户在线看板
        <span class="ob-tag">实时协作</span>
      </div>
      <p class="ob-sub">注册人数、在线状态、好友申请全部来自后端实时统计，5 秒自动刷新</p>
      <div class="ob-actions">
        <span class="ob-live"><i></i> 实时同步</span>
        <el-button size="small" @click="loadAll()">刷新</el-button>
      </div>
    </div>

    <!-- 四个统计卡片：数据来自 /community/presence/public -->
    <div class="ob-cards">
      <div class="ob-card">
        <div class="card-icon green"><el-icon><User /></el-icon></div>
        <div>
          <div class="card-num">{{ stats.totalUsers || 0 }}</div>
          <div class="card-label">
            注册农户
            <span v-if="stats.todayUsers" class="card-delta">今日 +{{ stats.todayUsers }}</span>
          </div>
        </div>
      </div>
      <div class="ob-card">
        <div class="card-icon blue"><el-icon><Connection /></el-icon></div>
        <div><div class="card-num">{{ stats.onlineUsers || 0 }}</div><div class="card-label">当前在线</div></div>
      </div>
      <div class="ob-card">
        <div class="card-icon amber"><el-icon><Star /></el-icon></div>
        <div><div class="card-num">{{ stats.onlineFriends || 0 }}</div><div class="card-label">我的好友在线</div></div>
      </div>
      <div class="ob-card">
        <div class="card-icon purple"><el-icon><ChatLineSquare /></el-icon></div>
        <div><div class="card-num">{{ stats.friendPairs || 0 }}</div><div class="card-label">平台好友对</div></div>
      </div>
    </div>

    <div class="ob-toolbar">
      <el-input
        v-model="keyword"
        size="small"
        clearable
        placeholder="搜农户昵称 / 用户名"
        style="width: 260px"
        @keyup.enter="loadAll()"
        @clear="loadAll()"
      />
      <el-button size="small" type="primary" @click="loadAll()">搜索</el-button>

      <el-button size="small" @click="openRequests">
        好友申请
        <el-badge v-if="requests.length" :value="requests.length" class="req-badge" />
      </el-button>

      <el-radio-group v-model="tab" size="small" @change="loadAll()">
        <el-radio-button label="all">全部农户</el-radio-button>
        <el-radio-button label="friends">我的好友（{{ friends.length }}）</el-radio-button>
      </el-radio-group>

      <span class="ob-tip">对方同意后才会出现在「我的好友」里</span>
    </div>

    <div v-loading="loading" class="ob-table-wrap">
      <el-table :data="rows" size="small" border stripe style="width: 100%">
        <el-table-column label="农户" min-width="200">
          <template #default="{ row }">
            <div class="farmer-cell">
              <div class="f-avatar">{{ (row.nickname || row.username || '农').slice(0, 1) }}</div>
              <div>
                <div class="f-name">
                  {{ row.nickname || row.username }}
                  <span v-if="row.isMe" class="me-tag">我</span>
                </div>
                <div class="f-uid">ID {{ row.uid }}</div>
              </div>
            </div>
          </template>
        </el-table-column>
        <el-table-column label="注册时间" width="140">
          <template #default="{ row }">{{ row.createTime || '—' }}</template>
        </el-table-column>
        <el-table-column prop="friendCount" label="好友数" width="75" align="center" sortable />
        <el-table-column prop="sceneCount" label="实景农场" width="85" align="center" />
        <el-table-column prop="postCount" label="心得" width="65" align="center" />
        <el-table-column label="状态" width="118" align="center">
          <template #default="{ row }">
            <span class="status-pill" :class="row.online ? 'on' : 'off'">
              <i></i>{{ row.online ? '在线' : '离线' }}
            </span>
            <div class="f-time">{{ row.online ? '刚刚活跃' : row.lastSeen }}</div>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="210" align="center">
          <template #default="{ row }">
            <el-button link type="primary" size="small" @click="goUser(row.userId)">看主页</el-button>

            <template v-if="!row.isMe">
              <!-- 已是好友 -->
              <el-button v-if="row.relation === 'friend'" link type="danger" size="small"
                         @click="removeFriend(row)">删除好友</el-button>
              <!-- 我已申请，等对方同意 -->
              <span v-else-if="row.relation === 'pending_out'" class="op-hint">等待对方同意</span>
              <!-- 对方申请了我，我直接同意 -->
              <el-button v-else-if="row.relation === 'pending_in'" link type="warning" size="small"
                         @click="openRequests">待你处理</el-button>
              <!-- 陌生人 -->
              <el-button v-else link type="primary" size="small" @click="addFriend(row)">
                加好友
              </el-button>
            </template>
          </template>
        </el-table-column>
      </el-table>
      <el-empty v-if="!rows.length && !loading" description="没有匹配的农户" />
    </div>

    <!-- 好友申请抽屉 -->
    <el-drawer v-model="reqDrawer" title="收到的好友申请" size="420px">
      <div v-if="!requests.length" class="req-empty">暂时没有新的好友申请</div>
      <div v-for="r in requests" :key="r.requestId" class="req-item">
        <div class="req-avatar">{{ (r.nickname || r.username).slice(0, 1) }}</div>
        <div class="req-main">
          <div class="req-name">
            {{ r.nickname }}
            <span class="status-pill" :class="r.online ? 'on' : 'off'">
              <i></i>{{ r.online ? '在线' : '离线' }}
            </span>
          </div>
          <div class="req-msg">{{ r.message || '想加你为好友' }}</div>
          <div class="req-time">{{ r.createTime }}</div>
        </div>
        <div class="req-ops">
          <el-button size="small" type="primary" @click="accept(r)">同意</el-button>
          <el-button size="small" @click="reject(r)">拒绝</el-button>
        </div>
      </div>

      <template v-if="sent.length">
        <el-divider>我发出的申请</el-divider>
        <div v-for="s in sent" :key="s.requestId" class="req-item muted">
          <div class="req-avatar pending">{{ (s.nickname || s.username).slice(0, 1) }}</div>
          <div class="req-main">
            <div class="req-name">{{ s.nickname }}</div>
            <div class="req-msg">等待对方同意</div>
          </div>
        </div>
      </template>
    </el-drawer>
  </div>
</template>

<script>
import { User, Connection, Star, ChatLineSquare } from '@element-plus/icons-vue'
import { getStoredUser } from '@/utils/authStorage'

export default {
  name: 'OnlineFarmers',
  components: { User, Connection, Star, ChatLineSquare },
  data() {
    return {
      stats: {},
      farmers: [],
      friends: [],
      requests: [],
      sent: [],
      keyword: '',
      tab: 'all',
      loading: false,
      reqDrawer: false,
      timer: null,
      hbTimer: null,
      myId: null
    }
  },
  computed: {
    rows() {
      return this.tab === 'friends' ? this.friends : this.farmers
    }
  },
  created() {
    const user = getStoredUser() || {}
    this.myId = user.id || null
    this.loadAll()
    this.loadRequests()
    this.heartbeat()
    this.timer = setInterval(() => this.loadAll(true), 5000)
    this.hbTimer = setInterval(() => this.heartbeat(), 20000)
  },
  beforeUnmount() {
    if (this.timer) clearInterval(this.timer)
    if (this.hbTimer) clearInterval(this.hbTimer)
  },
  methods: {
    async loadAll(silent) {
      if (!silent) this.loading = true
      try {
        const [pub, frm, frd] = await Promise.all([
          this.request.get('/community/presence/public'),
          this.request.get('/community/presence/farmers', {
            params: { keyword: this.keyword || undefined }
          }),
          // 好友接口一律 POST：.host 网关会改写 Authorization 头、清掉 query，
          // 只有请求体能可靠地把 token 带到后端。
          this.request.post('/friendship/friends', {})
        ])
        if (String(pub.code) === '200') this.stats = pub.data || {}
        if (String(frm.code) === '200') this.farmers = frm.data || []
        if (String(frd.code) === '200') this.friends = frd.data || []
      } catch (e) {
        if (!silent) this.$message.error('在线数据加载失败')
      } finally {
        this.loading = false
      }
    },
    async loadRequests() {
      try {
        const [inc, out] = await Promise.all([
          this.request.post('/friendship/requests', {}),
          this.request.post('/friendship/sent', {})
        ])
        this.requests = String(inc.code) === '200' ? (inc.data || []) : []
        this.sent = String(out.code) === '200' ? (out.data || []) : []
      } catch (e) {
        this.requests = []
        this.sent = []
      }
    },
    async heartbeat() {
      try {
        await this.request.post('/community/presence/heartbeat', {})
      } catch (e) {
        /* 心跳失败不打扰用户 */
      }
    },
    openRequests() {
      this.reqDrawer = true
      this.loadRequests()
    },
    goUser(id) {
      if (id) this.$router.push('/user-home/' + id)
    },
    async addFriend(row) {
      try {
        const res = await this.request.post('/friendship/request', { toUserId: row.userId })
        if (String(res.code) === '200') {
          this.$message.success(res.msg || '申请已发送，等待对方同意')
          await this.loadAll(true)
        } else {
          this.$message.warning(res.msg || '发送失败')
        }
      } catch (e) {
        this.$message.error(e.message || '发送失败')
      }
    },
    async accept(r) {
      try {
        const res = await this.request.post('/friendship/accept', { requestId: r.requestId })
        if (String(res.code) === '200') {
          this.$message.success(res.msg || '已同意')
          await Promise.all([this.loadRequests(), this.loadAll(true)])
        } else {
          this.$message.warning(res.msg || '操作失败')
        }
      } catch (e) {
        this.$message.error(e.message || '操作失败')
      }
    },
    async reject(r) {
      try {
        const res = await this.request.post('/friendship/reject', { requestId: r.requestId })
        if (String(res.code) === '200') {
          this.$message.success('已拒绝')
          await this.loadRequests()
        } else {
          this.$message.warning(res.msg || '操作失败')
        }
      } catch (e) {
        this.$message.error(e.message || '操作失败')
      }
    },
    async removeFriend(row) {
      try {
        await this.$confirm(`确定不再把「${row.nickname}」当作好友？`, '删除好友', { type: 'warning' })
      } catch (e) {
        return
      }
      try {
        const res = await this.request.post('/friendship/remove', { friendId: row.userId })
        if (String(res.code) === '200') {
          this.$message.success('已删除好友')
          await Promise.all([this.loadRequests(), this.loadAll(true)])
        }
      } catch (e) {
        this.$message.error('删除失败')
      }
    }
  }
}
</script>

<style scoped>
.online-board { min-height: 100%; padding: 20px; background: #f5f7fa; box-sizing: border-box; }
.ob-hero { display: flex; align-items: center; flex-wrap: wrap; gap: 12px; padding: 22px 26px; border-radius: 14px;
  background: linear-gradient(120deg,#ecfdf5,#f0fdfa 55%,#eff6ff); border: 1px solid #d1fae5; }
.ob-title { font-size: 22px; font-weight: 700; color: #064e3b; }
.ob-tag, .ob-live { font-size: 11px; padding: 3px 9px; border-radius: 99px; font-weight: 600; }
.ob-tag { background: #d1fae5; color: #047857; margin-left: 8px; vertical-align: middle; }
.ob-live { background: #fff; color: #059669; border: 1px solid #a7f3d0; }
.ob-live i, .status-pill i { display: inline-block; width: 7px; height: 7px; border-radius: 50%; background: currentColor; margin-right: 5px; }
.ob-sub { flex: 1; min-width: 260px; margin: 0; font-size: 13px; color: #64748b; }
.ob-actions { display: flex; align-items: center; gap: 10px; }
.ob-cards { display: grid; grid-template-columns: repeat(4, 1fr); gap: 14px; margin: 18px 0; }
.ob-card { display: flex; align-items: center; gap: 14px; padding: 18px 20px; background: #fff; border-radius: 12px;
  border: 1px solid #e5e7eb; box-shadow: 0 2px 8px rgba(15,23,42,.04); }
.card-icon { width: 42px; height: 42px; border-radius: 11px; display: flex; align-items: center; justify-content: center; font-size: 20px; }
.card-icon.green { background: #dcfce7; color: #15803d; }
.card-icon.blue { background: #dbeafe; color: #1d4ed8; }
.card-icon.amber { background: #fef3c7; color: #b45309; }
.card-icon.purple { background: #ede9fe; color: #6d28d9; }
.card-num { font-size: 24px; font-weight: 700; color: #0f172a; line-height: 1.1; }
.card-label { font-size: 12px; color: #64748b; margin-top: 4px; }
.card-delta { color: #16a34a; font-weight: 600; margin-left: 4px; }
.ob-toolbar { display: flex; align-items: center; gap: 10px; margin-bottom: 12px; flex-wrap: wrap; }
.ob-tip { color: #94a3b8; font-size: 12px; }
.req-badge { margin-left: 4px; }
.ob-table-wrap { background: #fff; border-radius: 12px; border: 1px solid #e5e7eb; padding: 8px; }
.farmer-cell { display: flex; align-items: center; gap: 10px; }
.f-avatar { width: 32px; height: 32px; border-radius: 50%; background: #d1fae5; color: #047857;
  display: flex; align-items: center; justify-content: center; font-weight: 600; flex-shrink: 0; }
.f-name { font-weight: 600; color: #1e293b; font-size: 13px; }
.f-uid { font-size: 11px; color: #94a3b8; }
.f-time { display: block; font-size: 10px; color: #94a3b8; margin-top: 3px; line-height: 1.2; }
.op-hint { font-size: 12px; color: #94a3b8; }
.ob-table-wrap :deep(.el-button) { white-space: nowrap; }
.ob-table-wrap :deep(.el-table__cell) { padding: 6px 0; }

/* green-theme.css 用 !important 把 *.el-button--primary/success/danger 都刷成了
   实心渐变底，链接式按钮（link）也被一起染色，导致表格里只剩色块、文字看不见。
   这里把 link 按钮恢复成纯文字。 */
.ob-table-wrap :deep(.el-button.is-link),
.ob-table-wrap :deep(.el-button.is-link:hover),
.ob-table-wrap :deep(.el-button.is-link:focus) {
  background: transparent !important;
  background-image: none !important;
  border: none !important;
  box-shadow: none !important;
  transform: none !important;
  padding: 0 6px !important;
  height: auto !important;
  font-weight: 500 !important;
}
.ob-table-wrap :deep(.el-button.is-link.el-button--primary) { color: #16a34a !important; }
.ob-table-wrap :deep(.el-button.is-link.el-button--danger) { color: #dc2626 !important; }
.ob-table-wrap :deep(.el-button.is-link.el-button--warning) { color: #d97706 !important; }
.ob-table-wrap :deep(.el-button.is-link:hover) { opacity: .78; }
.me-tag { font-size: 10px; background: #dbeafe; color: #1d4ed8; padding: 0 5px; border-radius: 4px; margin-left: 4px; }
.status-pill { display: inline-flex; align-items: center; font-size: 12px; padding: 2px 9px; border-radius: 99px; font-weight: 600; }
.status-pill.on { background: #dcfce7; color: #15803d; }
.status-pill.off { background: #f1f5f9; color: #94a3b8; }
.req-empty { color: #94a3b8; text-align: center; padding: 40px 0; }
.req-item { display: flex; align-items: center; gap: 12px; padding: 12px 0; border-bottom: 1px solid #f1f5f9; }
.req-item.muted { opacity: .7; }
.req-avatar { width: 38px; height: 38px; border-radius: 50%; background: #d1fae5; color: #047857;
  display: flex; align-items: center; justify-content: center; font-weight: 700; flex-shrink: 0; }
.req-avatar.pending { background: #e2e8f0; color: #64748b; }
.req-main { flex: 1; min-width: 0; }
.req-name { font-weight: 600; color: #1e293b; font-size: 14px; }
.req-msg { font-size: 12px; color: #64748b; margin-top: 2px; }
.req-time { font-size: 11px; color: #94a3b8; margin-top: 2px; }
.req-ops { display: flex; gap: 6px; flex-shrink: 0; }
@media (max-width: 1000px) {
  .online-board { padding: 10px; }
  .ob-cards { grid-template-columns: repeat(2, 1fr); }
  .ob-toolbar { flex-wrap: wrap; }
  .ob-tip { display: none; }
}
</style>
