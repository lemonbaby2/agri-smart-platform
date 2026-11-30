<template>
  <div class="online-board">
    <div class="ob-hero">
      <div class="ob-title">
        农户在线看板
        <span class="ob-tag">实时协作</span>
      </div>
      <p class="ob-sub">谁在线、谁有多少好友、谁在分享农场 —— 数据每 5 秒自动刷新，心跳 20 秒上报一次</p>
      <div class="ob-actions">
        <span class="ob-live"><i></i> 实时同步</span>
        <el-button size="small" @click="load">刷新</el-button>
      </div>
    </div>

    <div class="ob-cards">
      <div class="ob-card">
        <div class="card-icon green"><el-icon><User /></el-icon></div>
        <div><div class="card-num">{{ data.totalUsers || 0 }}</div><div class="card-label">注册农户</div></div>
      </div>
      <div class="ob-card">
        <div class="card-icon blue"><el-icon><Connection /></el-icon></div>
        <div><div class="card-num">{{ data.onlineUsers || 0 }}</div><div class="card-label">当前在线</div></div>
      </div>
      <div class="ob-card">
        <div class="card-icon amber"><el-icon><Star /></el-icon></div>
        <div><div class="card-num">{{ data.onlineFriends || 0 }}</div><div class="card-label">我的好友在线</div></div>
      </div>
      <div class="ob-card">
        <div class="card-icon purple"><el-icon><ChatLineSquare /></el-icon></div>
        <div><div class="card-num">{{ data.friendPairs || 0 }}</div><div class="card-label">平台好友对</div></div>
      </div>
    </div>

    <div class="ob-toolbar">
      <el-input
        v-model="keyword"
        size="small"
        clearable
        placeholder="搜农户昵称 / 用户名 / 农友 ID"
        style="width: 300px"
        @keyup.enter="load"
        @clear="load"
      />
      <el-button size="small" type="primary" @click="load">搜索</el-button>
      <span class="ob-tip">点击「看主页」可进入对方的农场与心得</span>
    </div>

    <div v-loading="loading" class="ob-table-wrap">
      <el-table :data="data.farmers || []" size="small" border stripe style="width: 100%">
        <el-table-column label="农户" min-width="200">
          <template #default="{ row }">
            <div class="farmer-cell">
              <div class="f-avatar">{{ (row.nickname || row.username || '农').slice(0, 1) }}</div>
              <div>
                <div class="f-name">{{ row.nickname || row.username }}</div>
                <div class="f-uid">ID {{ row.uid || '—' }}</div>
              </div>
            </div>
          </template>
        </el-table-column>
        <el-table-column prop="address" label="所在地" min-width="150" show-overflow-tooltip>
          <template #default="{ row }">{{ row.address || '未填写' }}</template>
        </el-table-column>
        <el-table-column prop="friendCount" label="好友数" width="90" align="center" sortable />
        <el-table-column prop="sceneCount" label="实景农场" width="100" align="center" />
        <el-table-column prop="postCount" label="心得" width="80" align="center" />
        <el-table-column label="状态" width="150" align="center">
          <template #default="{ row }">
            <span class="status-pill" :class="row.online ? 'on' : 'off'">
              <i></i>{{ row.online ? '在线' : '离线' }}
            </span>
            <div class="f-time">{{ row.online ? '刚刚活跃' : (row.lastSeen || '暂无记录') }}</div>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="200" align="center">
          <template #default="{ row }">
            <el-button link type="primary" size="small" @click="goUser(row.userId)">看主页</el-button>
            <el-button link size="small" @click="goChat">私信</el-button>
            <el-button
              v-if="!row.isFriend && row.userId !== myId"
              link
              type="success"
              size="small"
              @click="addFriend(row.userId)"
            >加好友</el-button>
          </template>
        </el-table-column>
      </el-table>
    </div>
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
      data: {},
      keyword: '',
      loading: false,
      timer: null,
      myId: null
    }
  },
  created() {
    const user = getStoredUser() || {}
    this.myId = user.id || null
    this.load()
    this.timer = setInterval(() => this.load(true), 5000)
  },
  beforeUnmount() {
    if (this.timer) clearInterval(this.timer)
  },
  methods: {
    async load(silent) {
      if (!silent) this.loading = true
      try {
        const res = await this.request.get('/community/presence/farmers', {
          params: { keyword: this.keyword || undefined }
        })
        if (res.code === '200') this.data = res.data || {}
      } catch (e) {
        if (!silent) this.$message.error('在线数据加载失败')
      } finally {
        this.loading = false
      }
    },
    goUser(id) {
      if (id) this.$router.push('/user-home/' + id)
    },
    goChat() {
      this.$router.push('/chat')
    },
    async addFriend(userId) {
      try {
        const res = await this.request.post('/friendship/request', { toUserId: userId })
        if (res.code === '200') this.$message.success('申请已发送')
        else this.$message.warning(res.msg || '发送失败')
      } catch (e) {
        this.$message.error('发送失败')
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
.ob-toolbar { display: flex; align-items: center; gap: 10px; margin-bottom: 12px; }
.ob-tip { color: #94a3b8; font-size: 12px; }
.ob-table-wrap { background: #fff; border-radius: 12px; border: 1px solid #e5e7eb; padding: 8px; }
.farmer-cell { display: flex; align-items: center; gap: 10px; }
.f-avatar { width: 32px; height: 32px; border-radius: 50%; background: #d1fae5; color: #047857;
  display: flex; align-items: center; justify-content: center; font-weight: 600; flex-shrink: 0; }
.f-name { font-weight: 600; color: #1e293b; font-size: 13px; }
.f-uid { font-size: 11px; color: #94a3b8; }
.f-time { font-size: 10px; color: #94a3b8; margin-top: 2px; }
.status-pill { display: inline-flex; align-items: center; font-size: 12px; padding: 2px 9px; border-radius: 99px; font-weight: 600; }
.status-pill.on { background: #dcfce7; color: #15803d; }
.status-pill.off { background: #f1f5f9; color: #94a3b8; }
@media (max-width: 1000px) {
  .online-board { padding: 10px; }
  .ob-cards { grid-template-columns: repeat(2, 1fr); }
  .ob-toolbar { flex-wrap: wrap; }
  .ob-tip { display: none; }
}
</style>
