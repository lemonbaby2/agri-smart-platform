# 慧眼农诊 / 帮帮农智慧农业平台 — 源码与重建说明

本包是完整可重建源码。想直接跑，不用看这里，装 `AgriSmartPlatform-Setup-1.0.0.exe` 即可。

---

## 一、这套系统是什么

垂直只做一件事：**一张作物叶片照片进去 → 四层判断出来 → 落到"今天该做什么"**。

四层判断：

| 层 | 内容 | 实现 |
|---|---|---|
| 1. 检测 | 病斑在哪、什么病、几类 | YOLO（ONNX Runtime 推理） |
| 2. 生长状态 | 叶色绿/黄/褐占比、病斑占叶面积、健康分 | HSV + 形态学分割 |
| 3. 缺素 | 缺氮/磷/钾/镁/铁/钙 独立判定 | 颜色指纹 + 病害干扰抑制 |
| 4. 措施 | 即时处置 / 药剂（稀释·间隔·安全间隔期）/ 农事 / 预防 | 知识库驱动 + 环境交叉验证 |

覆盖 4 作物 23 类病害 + 6 类缺素 + 4 条环境规则。

---

## 二、技术栈

| 模块 | 技术 | 端口 |
|---|---|---|
| `backend/` | Spring Boot 3.4.5 + MyBatis-Plus + JWT（帮帮农框架） | 9090 |
| `frontend/` | Vue 3 + Element Plus + ECharts（Vite 构建） | 由后端托管 `/app/` |
| `vision/` | Python 3.12 + Flask + ONNX Runtime + OpenCV | 5000 |
| `knowledge/` | 病害/缺素/药剂 JSON 知识库 | — |
| 数据库 | MariaDB 11.4 | 3306 |

**为什么用 ONNX 而不是 PyTorch**：torch 带 CUDA 库 5.2 GB，装不进安装包；ONNX 运行时只有 40 MB，单图 30–75 ms，比 CPU torch 还快。导出时必须 `dynamic=True`——ultralytics 单图推理按 stride 对齐喂最小矩形（960×540 实喂 384×640），静态 640×640 接不住。复刻正确后与 torch 输出 18/18 完全一致，Top1 置信度偏差 0.0000。

---

## 三、目录

```
backend/            Spring Boot 源码（src/main/java + resources，不含构建产物）
frontend/           Vue3 源码（src + 配置，不含 node_modules / dist）
vision/             Python 诊断服务
  diagnosis_service.py    Flask 主服务，组装检测/生长/缺素/措施
  onnx_engine.py          ONNX 推理引擎，伪装成 ultralytics 的返回结构
  export_onnx.py          .pt → .onnx 导出（dynamic=True）
  verify_onnx.py          ONNX 与 torch 逐图比对
  train_corn_agml.py      用 AgML 玉米数据二次训练（灰斑/大斑混淆治理）
  model_onnx/             5 个模型共 55 MB，可直接跑
knowledge/disease_kb.json  23 病害 + 6 缺素 + 4 环境规则 + 48 条药剂
data/test_samples/         18 张真实验证图
deploy/                    打包部署用的启停脚本与 Qt 控制台
docs/                      截图与使用说明
```

---

## 四、从源码重建

### 4.1 环境要求

- JDK 17、Maven 3.9+
- Node.js 18+
- Python 3.12
- MariaDB 11.4

### 4.2 数据库

新建库 `smart-agriculture`，导入建表与初始数据（随包未含 dump 时，可在已安装环境用
`runtime/mariadb/bin/mariadb-dump.exe` 导出）。

注意：`sys_user.status` 字段 **0 = 正常，1 = 封禁**。默认值必须是 0，否则账号登录不上。

### 4.3 后端

```bash
cd backend
export JAVA_HOME=<JDK17>
mvn clean package -DskipTests
java -jar target/springboot-0.0.1-SNAPSHOT.jar
```

必须在 `application.yml` 中保留：

```yaml
server:
  port: 9090
  forward-headers-strategy: framework   # 反向代理下 redirect 才不会掉成 http://
```

### 4.4 前端

```bash
cd frontend
npm install
npm run build
# 产物 dist/ 复制到 backend/src/main/resources/static/
# 注意 SPA 挂在 /app/ 子路径，.env.production 里：
#   VUE_APP_SPA_BASE=/app/
#   VUE_APP_ROUTER_MODE=hash
```

**为什么必须挂 `/app/`**：后端有 `/inventory` `/notice` `/role` `/sales` 等类级根路径 GET，
与前端页面路由同名。放根路径时用户一刷新页面就被 API 抢走，返回一段 JSON。

### 4.5 视觉服务

```bash
cd vision
pip install -r requirements.txt
python run_server.py        # 默认 5000，ONNX 后端
```

模型已是 ONNX，无需 torch。若要重新导出：

```bash
python export_onnx.py       # 需要 torch + ultralytics
python verify_onnx.py       # 逐图对比，确认偏差为 0
```

### 4.6 一键启停（Windows）

`deploy/` 下：

- `启动智慧农业平台.bat` — Qt 控制台（推荐）
- `命令行启动-备用.bat` — 纯命令行启动
- `停止智慧农业平台.bat` — 优雅停止
- `scripts/autostart_services.bat` — 开机静默拉起（不弹窗、不开浏览器）
- `scripts/silent_autostart.vbs` — 放到「启动」文件夹实现开机自启

---

## 五、关键坑位（都已修，改代码时别踩回去）

| 现象 | 根因 | 修法 |
|---|---|---|
| 页面白屏 | JwtInterceptor 拦 `/**`，静态资源走 401 分支 | `InterceptorConfig` 白名单加 `/app/**`、`/static/**`、`/index.html` 等 |
| 启动器误判就绪 | 原 `/health` 不存在，404 被全局异常处理器包成 HTTP200 + code500 | 新增 `HealthController` 返回真 UP；`NoResourceFoundException` 单独降噪到 404 |
| 公网跳转掉 http | 反向代理后 `redirect:/app/` 拼成 http:// | `forward-headers-strategy: framework` |
| bat 报「不是内部或外部命令」 | 文件是 LF 行尾，`goto` 标签解析失败 | 改 CRLF；`timeout` 换 `ping -n`（无控制台时 timeout 会失败） |
| Qt 中文显示方块 | 未指定字体 | `QFont("Microsoft YaHei UI")` + stylesheet 字体回退链 |
| 病斑面积 98% 离谱 | 按检测框矩形算面积 | 改算框内黄褐像素 ∩ 叶片区域 |
| 早疫病被误判缺镁 | 黄化像素同时命中缺素规则 | 病斑 ≥10% 时缺素置信度 ×0.5 并标注「受病害干扰」 |
| 登录失败 | `status=1` 被当成启用 | 实际 1=封禁，0=正常 |
| axios 取不到数据 | 拦截器返回完整响应体，页面又多取一层 `.data` | 统一 `r.code` / `r.data` |

---

## 六、验收基线

用 `data/test_samples/` 的图跑，结果应接近：

| 样本 | 结论 | 置信度 | 健康分 |
|---|---|---|---|
| tomato_early_blight_1 | 番茄早疫病 | 90.2% | 56.8 |
| corn_rust_2 | 玉米普通锈病 | 82.2% | — |
| tomato_septoria_1 | 番茄斑枯病 | 91.0% | 4.7 |
| strawberry_leaf_1 | 健康 | 未检出 | 99.6 |

PlantDoc 数据集交叉验证：13/16 = 81.2%。

---

## 七、已知限制

1. **运行不需要 GPU**，CPU 单图 30–75 ms。GPU 需换 cu128 版 torch 并改回 ultralytics 后端。
2. **OneNET 未接入**，温湿度只能手填；环境交叉验证仍可工作。
3. **玉米灰斑/大斑仍有混淆**，`train_corn_agml.py` 是治理脚本，尚未跑完训练。
4. **公网入口公网可达 = 谁能拿到链接谁就能访问**，仅适合答辩演示；正式对外需要加鉴权网关。

---

## 八、云端单端口版（`cloud/`）

把三进程压成一个 Flask 进程，用于部署到只能跑单端口 Python 的托管平台（如 `*.app.workbuddy.host`）。

```
cloud/
├─ app.py                  # 入口：账号体系 + 诊断接口 + 静态托管（611 行）
├─ diagnosis_service.py    # 与本地版同一份推理/知识库逻辑（直接复制）
├─ onnx_engine.py          # 同一份 ONNX 推理引擎
├─ knowledge/disease_kb.json
├─ model_onnx/*.onnx       # 4 个作物权重
├─ webapp/                 # 前端构建产物 = frontend/dist 的拷贝（构建时生成，未入源码包）
└─ data/agri.db            # SQLite，运行时自动创建（未入源码包）
```

重建 webapp：

```bash
cd frontend && npx vite build
rm -rf ../cloud/webapp/* && cp -r dist/* ../cloud/webapp/
rm -rf ../cloud/webapp/models ../cloud/webapp/textures   # 3D 素材云端用不到，省 38MB
```

启动：`PORT=8080 python app.py`

### 与本地版的差异

| | 本地版 | 云端版 |
|---|---|---|
| 账号 | MariaDB `sys_user`（Java 管理） | SQLite `sys_user`（PBKDF2-SHA256 + 随机盐） |
| 登录态 | JWT（Java 签发） | JWT（HS256，Python 标准库手写签发） |
| 库存/公告/3D | 完整 | 空壳（catch-all 返回空数据） |
| 诊断链路 | 完全一致（同一套 ONNX + 知识库） | 同左 |

### 账号接口清单（两版行为一致）

| 方法 | 路径 | 说明 |
|---|---|---|
| POST | `/user/register` | 用户名 2–20 位、密码 6–20 位、重名拒绝；成功直接返回带 token 的用户体 |
| POST | `/user/login` | 查库 + PBKDF2 校验，失败返回 `code=401` |
| POST | `/user/security-question` | 密保设置。优先取 header `token` 定位用户，退回 body `username`（注册后尚未落登录态的场景） |
| GET | `/user/security-question?username=` | 找回密码第一步，返回问题 |
| POST | `/user/reset-by-question` | 校验答案后重置密码 |
| GET | `/user/username/{name}`、`/user/{id}` | 登录后回查资料 |

### 坑位：兜底路由不能把未知接口包成成功

云端版为了不让库存/公告接口报 500，写了 `@app.route("/<path:_any>")` 统一返回 `ok(None)`。
结果 `/user/register` 在旧版本里没有实现，请求被兜底吃掉 → 返回 `code=200` → 前端弹「注册成功」
→ 随后登录必然「用户名或密码错误」。**这是「注册成功却登录不了」的直接根因。**

修法：兜底路由对 `/user/*` 显式返回 `code=404`，宁可报错也不能假成功。
