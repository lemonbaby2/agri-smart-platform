# -*- coding: utf-8 -*-
"""生成《挑战杯 9人25天任务分配 + 创新点清单》Excel。"""
import os
from datetime import date, timedelta

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "docs",
                   "挑战杯_创新点与9人25天任务分配.xlsx")

GREEN = "059669"
DARK = "0F766E"
LIGHT = "ECFDF5"
LIGHT2 = "F8FAFC"
AMBER = "FFFBEB"
RED = "FEF2F2"

thin = Side(style="thin", color="D1D5DB")
BORDER = Border(left=thin, right=thin, top=thin, bottom=thin)
FONT = "微软雅黑"


def style_header(ws, row=1, height=34, fill=GREEN):
    for c in ws[row]:
        c.font = Font(name=FONT, bold=True, size=10.5, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor=fill)
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        c.border = BORDER
    ws.row_dimensions[row].height = height


def fill_rows(ws, start=2, zebra=True, height=None, font_size=9.5):
    for r in range(start, ws.max_row + 1):
        for c in ws[r]:
            c.font = Font(name=FONT, size=font_size, color="1F2937")
            c.alignment = Alignment(vertical="top", wrap_text=True)
            c.border = BORDER
        if zebra and (r - start) % 2 == 1:
            for c in ws[r]:
                c.fill = PatternFill("solid", fgColor=LIGHT2)
        if height:
            ws.row_dimensions[r].height = height


def set_widths(ws, widths):
    for i, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(i)].width = w



def autofit_rows(ws, start=2, min_h=22, line_h=13.2, max_h=260):
    """按内容长度与列宽估算行高，避免长中文被截断。"""
    merged = set()
    for rng in ws.merged_cells.ranges:
        merged.add((rng.min_row, rng.min_col))
    for row in ws.iter_rows(min_row=start):
        lines = 1
        for c in row:
            if c.value is None:
                continue
            if (c.row, c.column) in merged:
                continue
            w = ws.column_dimensions[get_column_letter(c.column)].width or 10
            per = max(6, int(w * 1.05))
            total = 0
            for seg in str(c.value).splitlines() or [""]:
                units = sum(2 if ord(ch) > 127 else 1 for ch in seg)
                total += max(1, -(-units // per))
            lines = max(lines, total)
        ws.row_dimensions[row[0].row].height = min(max_h, max(min_h, lines * line_h + 6))

def title_row(ws, text, span):
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=span)
    cell = ws.cell(row=1, column=1, value=text)
    cell.font = Font(name=FONT, bold=True, size=14, color="FFFFFF")
    cell.fill = PatternFill("solid", fgColor=DARK)
    cell.alignment = Alignment(horizontal="left", vertical="center", indent=1)
    ws.row_dimensions[1].height = 40


wb = Workbook()

# =====================================================================
# Sheet 0 说明
# =====================================================================
ws = wb.active
ws.title = "00-总览与用法"
ws.sheet_view.showGridLines = False
title_row(ws, "慧眼农诊 / 帮帮农 · 挑战杯 9 人 25 天作战手册", 4)
rows = [
    ("一、这份表是什么", "把「创新点盘点」与「25 天 9 人任务分解」合成一本可执行的作战手册。评委看第 1 张表，队员看第 2、3 张表，开发看第 4 张表。"),
    ("二、本次已封装进系统的两个创新点",
     "① 农场实景孪生：手机绕地环拍 8~12 张 → 后台入库 → Three.js 球面分片贴图 → 网页/APP 里可 360° 拖动旋转、"
     "带热点标注、可分享给好友「云参观」。② 农友圈：注册即得 6 位农友 ID，可按 ID 搜人加好友、发心得/见解、"
     "配图、打话题、关联自己的实景农场，形成「技术+场景」的农业社交闭环。"),
    ("三、本次顺手补掉的坑", "数据库缺 friendship 表导致「加好友」必失败，已在启动时 CREATE TABLE IF NOT EXISTS 补齐；"
     "图片绝对地址在 127.0.0.1 / 手机 IP 访问时跨域，WebGL 纹理被拦成黑屏，已统一改成同源路径并放开 /file 的 CORS。"),
    ("四、25 天节奏", "D1-D4 对齐与基线 / D5-D12 双创新点开发 / D13-D17 联调与真实数据 / D18-D22 打包与压测 / D23-D25 材料与彩排。"),
    ("五、看表顺序", "01 创新点 → 02 日程 → 03 角色 → 04 代码地图 → 05 改进 → 06 风险与答辩 → 07 验收。"),
    ("六、验收口径", "任何一天的任务，只有「脚本跑通 / 截图存证 / 路演能讲」三者之一才算完成，不接受口头完成。"),
]
r = 2
for k, v in rows:
    ws.cell(row=r, column=1, value=k).font = Font(name=FONT, bold=True, size=10, color=DARK)
    ws.merge_cells(start_row=r, start_column=2, end_row=r, end_column=4)
    c = ws.cell(row=r, column=2, value=v)
    c.font = Font(name=FONT, size=10, color="1F2937")
    for col in range(1, 5):
        ws.cell(row=r, column=col).alignment = Alignment(vertical="top", wrap_text=True)
        ws.cell(row=r, column=col).border = BORDER
    ws.row_dimensions[r].height = 62 if len(v) > 60 else 40
    r += 1
set_widths(ws, [22, 52, 34, 34])

# =====================================================================
# Sheet 1 创新点
# =====================================================================
ws = wb.create_sheet("01-创新点清单")
cols = ["序号", "类别", "创新点", "解决什么痛点（一句话）", "当前状态", "实现方案 / 技术路径",
        "关键代码位置", "难度\n1-5", "25天\n可完成度", "人日", "推荐负责", "答辩\n价值", "备注 / 风险"]
ws.append(cols)
style_header(ws, height=38)

data = [
    # ---------------- A 已落地 ----------------
    ("A", "农场实景孪生（照片环拍 360°）", "评委/同行不必到现场，也能围着地块转一圈看作物长势",
     "已上线", "手机顺时针环拍 8~12 张 → /file/upload → farm_scene + farm_scene_photo 入库 → Three.js SphereGeometry 按方位分片贴图，"
     "内翻球 + 拖动改变经纬角，垂直覆盖角按图片宽高比反推避免拉伸，天空/地面渐变底球补缝",
     "frontend/src/views/RealityTwin.vue\nbackend/.../FarmCommunityService.java", 4, "已交付", 6, "前端B + 后端A", 5,
     "真实环拍优于样张；建议现场重拍 3 个地块"),
    ("A", "农友圈（心得 / 见解分享）", "农业经验过去只在微信群流失，现在沉淀成可检索、可关联地块的结构化内容",
     "已上线", "agri_post + 图片 + 话题 + 可见范围（公开/仅好友/仅自己）+ 关联场景；点赞、评论、话题筛选、"
     "「关于这块地的心得」在孪生页反向展示",
     "frontend/src/views/Community.vue\nFarmCommunityController.java", 3, "已交付", 5, "前端A + 后端A", 5,
     "需补 20 条真实内容才有说服力"),
    ("A", "6 位农友 ID + 双向好友", "不用手机号/微信，也能在系统内准确找到同行",
     "已上线（补表）", "注册生成 6 位唯一 uid；/friendship/search 按 uid 搜人，申请-同意后写 friendship 双向关系；"
     "本次补建 friendship 表，修掉「加好友必报错」",
     "FriendshipController.java\nFriendshipServiceImpl.java\nbackend/sql/00_schema/friend_request_table.sql", 2, "已交付", 3, "后端A", 4,
     "已是好友仍可重复申请，需前端置灰"),
    ("A", "场景分享码 / 链接分享", "一条链接把自家地块发到群里，点开即可 3D 参观",
     "已上线", "场景生成 8 位 share_code；/community/scene/share/{code} 免登录可读（公开场景）；前端复制 #/reality-twin?scene=id",
     "FarmCommunityController.java\nRealityTwin.vue", 1, "已交付", 1, "后端A", 3, "纯好友场景需登录后校验"),
    ("A", "现场热点标注", "把「东侧第 3 排叶缘有水渍状病斑」钉在画面上，而不是写在聊天里",
     "已上线", "每张照片可填 hotspotLabel/hotspotNote；热点用分片几何球心方向投影到屏幕，随旋转跟随",
     "FarmCommunityService.java\nRealityTwin.vue(updateHotspots)", 3, "已交付", 2, "前端B", 4, "热点高度固定在水平面"),
    ("A", "3D 园区数字孪生（地形/作物/无人机/天气）", "园区级全局视角，与实景孪生形成「宏观-微观」双尺度",
     "已上线", "Three.js + GLTF 作物模型 + OrbitControls + 天气粒子 + STM32 实时数据驱动灌溉/补光动画",
     "frontend/src/views/FarmMap3D.vue", 5, "已交付", 0, "—", 5, "加载较重，首屏 3~5s"),
    ("A", "作物诊断四层判断", "一张叶片照片，输出「什么病 + 长势 + 缺什么 + 今天怎么办」",
     "已上线", "YOLO(ONNX) 检测 → HSV 分割算叶色/病斑占比 → 颜色指纹判 6 类缺素 → 知识库 23 病害 48 药剂出措施",
     "vision/diagnosis_service.py\nvision/onnx_engine.py\nknowledge/disease_kb.json", 5, "已交付", 0, "视觉", 5,
     "阴天白平衡会影响缺素判定"),
    ("A", "视觉巡检抓拍即分析", "摄像头画面点一下就出结论，不用拍照-上传-等待",
     "已上线", "MJPEG 取流 + canvas 截帧 + 自动触发 /crop-diagnosis/analyze，状态文案区分「等待接入 / 连接中 / 已接入」",
     "frontend/src/views/FruitDetect.vue\nCropDiagnosisController.java", 3, "已交付", 0, "前端A", 4,
     "局域网 MJPEG 无法从公网直达，需提示"),
    ("A", "每日 8:00-12:00 权重自动迭代", "模型不是一次性交付，而是每天跟着新标注自己长",
     "已上线", "数据指纹对比：无新数据只做 5 个 ONNX 健康巡检；有新数据 2 epoch 微调 + 原子替换 + .bak 回滚",
     "vision/daily_weight_iteration.py", 4, "已交付", 0, "视觉", 4, "GPU 占用与产线训练冲突需限流"),
    ("A", "云端账号跨端同步", "PC 注册，手机直接登录，不用重复建号",
     "已上线", "Flask + SQLite 云端账号服务；App 请求自动补 sharecode；JWT 双端一致",
     "cloud/app.py\nfrontend/src/utils/request.js", 3, "已交付", 0, "后端A", 4,
     "云端只有账号，无社区数据"),
    ("A", "BLE 现场巡检", "大棚里没网也能打卡，数据回传后自动对齐地块",
     "已上线", "beacon 广播 + Capacitor BLE 扫描 + 到场判定 + inspection_record 落库",
     "BleFieldController.java\nfrontend/src/views/FieldInspection.vue", 3, "已交付", 0, "前端B", 3,
     "安卓需蓝牙权限引导"),

    # ---------------- B 未成熟（25天内可补齐） ----------------
    ("B", "好友申请与消息实时化", "现在靠轮询，申请/私信要等几秒才出现",
     "半成品", "Spring 的 SSE（/community/stream）推事件；前端 EventSource 订阅，失败降级 30s 轮询",
     "Chat.vue\nFriendshipController.java", 3, "可完成", 4, "后端A + 前端A", 4,
     "反向代理需关闭 buffering"),
    ("B", "评论回复（楼中楼）", "现在评论是平铺，无法针对某人追问",
     "未做", "agri_post_comment 加 parent_id / reply_to_user_id，前端两级缩进 + @昵称",
     "FarmCommunityService.addComment", 2, "可完成", 2, "后端A", 3, ""),
    ("B", "话题聚合页", "点 #番茄灰霉病 只能筛选当前流，没有沉淀页",
     "未做", "/community/topic/{tag} 返回帖子+场景+相关病害知识库条目，前端独立页",
     "Community.vue + knowledge_document", 2, "可完成", 3, "前端A", 4, "与知识库打通是加分项"),
    ("B", "场景点赞 / 热门农场榜", "好场景没有排序，参观完无法表达认可",
     "未做", "farm_scene_like 表 + 按周榜；首页「本周最受欢迎的 3 块地」",
     "FarmCommunityService", 1, "可完成", 2, "后端A", 3, ""),
    ("B", "语音心得（方言转文字）", "老农不愿打字，语音是最低门槛的入口",
     "未做", "前端 MediaRecorder → 后端接 ASR（本地 whisper 或云）→ 文字+原音双存",
     "新增 controller + 前端 Chat 录音复用", 4, "部分完成", 5, "后端B", 5,
     "方言识别率是风险，先做普通话+粤语"),
    ("B", "照片 EXIF 自动定位与朝向", "上传时靠手填位置和方位，现场容易填错",
     "未做", "前端读 EXIF（GPS / DateTimeOriginal / Direction），自动填 location 与 angleDeg，缺失才手填",
     "RealityTwin.openWizard", 3, "可完成", 3, "前端B", 4,
     "部分安卓机不写方向，需容错"),
    ("B", "真拼接全景（替代分片近似）", "现在是「多张照片贴球面」，接缝处有硬边，不如真拼接顺滑",
     "未做", "OpenCV SIFT/ORB 特征 + RANSAC 单应 + 柱面投影 + 多频段融合，输出一张 2:1 等距柱状图",
     "vision/ 新增 panorama_stitch.py", 5, "风险高", 8, "视觉", 5,
     "光照差异大时易失败，建议做「可选增强」而非替换"),
    ("B", "多场景漫游（地块间传送门）", "现在一次只看一个场景，园区级浏览要退出重进",
     "未做", "场景内放「去 3 号棚」热点，点击切换 sceneId 并保留朝向；预加载下一场景纹理",
     "RealityTwin.vue", 3, "可完成", 3, "前端B", 4, ""),
    ("B", "场景时间轴（同一块地生长回溯）", "无法对比「上月 vs 今天」，长势变化讲不清",
     "未做", "farm_scene 加 group_key（地块+方位），前端滑杆切换历史版本，叠加两张做透明度对比",
     "FarmCommunityService.sceneDetail", 3, "可完成", 4, "前端B", 5,
     "需要有历史素材，先补 2 期"),
    ("B", "好友农场「远程巡棚」授权", "好友只能看静态环拍，看不到实时画面",
     "未做", "场景级授权：owner 生成一次性 token，好友在只读窗口看 60s MJPEG",
     "FruitDetect.vue + 新授权表", 4, "部分完成", 5, "后端A + 前端A", 4,
     "带宽与隐私，需限时+水印"),
    ("B", "场景图像相似检索", "看到病斑想找「谁家也这样」，只能翻帖",
     "未做", "上传图 → ONNX 特征（ResNet/CLIP）→ 向量库（faiss/sqlite-vec）→ 返回相似场景与心得",
     "vision/ + 新表 scene_embedding", 4, "部分完成", 6, "后端B + 视觉", 5,
     "答辩杀手锏，但工期紧则放 D 类"),
    ("B", "区域农情热力图（政府侧）", "农业局要看的是「一个镇哪里出问题」，不是单个农场",
     "未做", "按 address/经纬度聚合诊断记录与预警，脱敏后出镇级热力图与病害 Top5",
     "StatisticController.java + BusinessAnalysis.vue", 4, "部分完成", 5, "后端B", 5,
     "需 ≥30 条带位置的真实记录"),
    ("B", "知识库 RAG 问答", "已有 knowledge_document 表，但问答还靠关键词",
     "半成品", "文档切块 + 向量化 + 检索增强，答案带出处（病害条目/药剂说明）",
     "KnowledgeController.java\nspring_ai_chat_memory 表", 4, "部分完成", 6, "后端B", 5,
     "要有引用，否则评委会质疑幻觉"),

    # ---------------- C 待开发（有资源就做） ----------------
    ("C", "专家认证与悬赏问诊", "疑难病害需要真人专家，平台要能承载这种交易",
     "未做", "专家资质审核 + 悬赏单（积分/现金）+ 抢单 + 评价；与心得、场景绑定",
     "sys_role 扩展 + 新表", 4, "不建议", 10, "后端A", 4,
     "涉及支付合规，25 天内只做「积分悬赏」"),
    ("C", "农事日历与心得时间轴", "心得散落，无法形成「这块地今年做了什么」",
     "未做", "以地块为主键聚合播种/施肥/打药/采收事件，生成甘特式时间轴",
     "Farmland.vue + 新表 farm_event", 3, "可完成", 5, "前端A", 4, ""),
    ("C", "多模态大模型点评心得", "发完心得没人点评，新手学不到东西",
     "未做", "VLM 读图+文 → 生成「补充建议 + 风险提醒」，标注「AI 建议，仅供参考」",
     "AgentController.java", 3, "部分完成", 4, "后端B", 4,
     "成本与延迟，需缓存与限流"),
    ("C", "AR 叠加巡棚", "举着手机走，传感器数值直接浮在地块上",
     "未做", "Capacitor 相机 + WebXR/设备姿态 + 地理围栏，叠加温湿度/病害历史",
     "frontend/src/views（新页）", 5, "不建议", 12, "前端B", 5,
     "演示效果好但真机适配坑多，适合做「概念视频」"),
    ("C", "碳足迹 / 绿色种植核算", "对接十五五绿色农业，回答「这季排了多少碳」",
     "未做", "按农事记录（化肥/柴油/灌溉电量）× 排放因子，出每亩碳排与减排建议",
     "新表 + 报表页", 3, "可完成", 5, "数据运营", 4, ""),

    # ---------------- D 研究型 ----------------
    ("D", "NeRF / 3DGS 真三维重建", "环拍只是「站在一点看四周」，还不能绕着作物走",
     "未做", "多视角视频 → COLMAP 位姿 → 3D Gaussian Splatting → 导出 splat/ply，前端用 three 加载",
     "vision/ 新管线", 5, "不建议", 20, "视觉", 5,
     "需 GPU 与拍摄规范，建议作为毕设/下一届"),
    ("D", "无人机倾斜摄影建模", "园区级厘米级三维，替代手工建模",
     "未做", "航线规划 + 五向拍摄 + ContextCapture/ODM 建模 → OSGB/3D Tiles → Cesium 加载",
     "替换 FarmMap3D 底图", 5, "不建议", 18, "视觉", 5, "设备与算力门槛高"),
    ("D", "联邦学习跨农场共训", "数据不出场也能共同提升模型，解决「不敢给数据」",
     "未做", "各端本地训练 + 仅上传梯度 + 服务端 FedAvg；对比集中训练精度",
     "vision/ 新模块", 5, "不建议", 25, "视觉 + 后端B", 5, "纯研究，答辩讲愿景"),
    ("D", "病虫害发生预测（时序）", "从「诊断已发生」走向「预测将发生」",
     "未做", "温湿度时序 + 历史诊断 → LSTM/TFT 预测 7 天风险，接入预警中心",
     "field_prediction_record 表\nBusinessAnalysis.vue", 5, "部分完成", 12, "后端B", 5,
     "样本量不足，先用规则+回归兜底"),
]

hdr_key = {
    "A": ("已落地可演示", LIGHT),
    "B": ("未成熟·优先补", AMBER),
    "C": ("可做·有资源就上", "EFF6FF"),
    "D": ("研究型·讲下一步", "F5F3FF"),
}

for i, row in enumerate(data, start=1):
    cat = row[0]
    ws.append([i] + list(row))
    r = ws.max_row
    ws.cell(row=r, column=2, value=hdr_key[cat][0])
    ws.cell(row=r, column=2).fill = PatternFill("solid", fgColor=hdr_key[cat][1])
    ws.cell(row=r, column=4).font = Font(name=FONT, size=9.5, bold=True, color="111827")

fill_rows(ws, 2, height=56, font_size=9)
for r in range(2, ws.max_row + 1):
    ws.cell(row=r, column=1).alignment = Alignment(horizontal="center", vertical="center")
    for c in (8, 9, 10, 12):
        ws.cell(row=r, column=c).alignment = Alignment(horizontal="center", vertical="center")
set_widths(ws, [5, 15, 26, 34, 12, 56, 34, 5, 9, 5, 13, 6, 26])
ws.freeze_panes = "C2"
ws.auto_filter.ref = f"A1:M{ws.max_row}"

# =====================================================================
# Sheet 2 25 天日程
# =====================================================================
ws = wb.create_sheet("02-25天日程(9人)")
cols = ["天", "日期", "阶段", "当日目标 / 里程碑", "队长·总控", "后端A·社区", "后端B·算法数据",
        "前端A·社区UI", "前端B·3D孪生", "视觉算法", "测试·APK", "PPT·路演", "数据·内容运营", "当日验收"]
ws.append(cols)
style_header(ws, height=48)

D1 = date(2026, 12, 1)
plan = [
    # (阶段, 目标, 队长, 后端A, 后端B, 前端A, 前端B, 视觉, 测试, PPT, 数据, 验收)
    ("P1 对齐", "开工会：讲清两个新创新点与答辩故事线",
     "定 25 天作战表，拆 9 人任务，建群与看板", "走读 FarmCommunityController/Service，画出表关系",
     "走读 vision/diagnosis_service.py 的四层判断", "走读 Community.vue 与 request.js 鉴权链",
     "走读 RealityTwin.vue 的球面贴图逻辑", "确认 5 个 ONNX 模型可用", "装 JDK17/Node22/安卓 SDK，跑通构建",
     "收集 3 所高校同类项目，定差异化一句话", "建素材盘：地块/作物/病害各 20 张", "9 人都能本地起前后端"),
    ("P1 对齐", "环境与基线：每人都能跑起来",
     "拉分支规范、提交规范、每日 21:00 站会", "本地起 9090，验证 /community/feed 返回 200",
     "本地起 5000 视觉服务，单图诊断成功", "本地起 5173，登录进 /community",
     "验证 /reality-twin 能渲染示例场景", "跑 verify_onnx.py 对齐 torch 输出",
     "Windows 安装包能装能起", "定 PPT 主线：问题-方案-验证-价值", "整理农田拍摄 SOP（站位/光线/顺序）",
     "4 项冒烟全绿"),
    ("P1 对齐", "数据标准：环拍与心得怎么写才合格",
     "定「一个场景=一个地块+8~12 张」标准", "定场景/心得字段与可见性规则",
     "定诊断记录与心得的关联方式", "画农友圈信息架构与三种可见性", "画 3D 视口交互（拖动/缩放/热点）",
     "定验收口径：Top1≥0.75、缺素误判≤15%", "列 APK 真机测试矩阵（3 机型）", "出 12 页故事板初稿",
     "产出 10 条示范心得文案", "标准文档 v1 入库"),
    ("P1 对齐", "风险评审：把不可能的先砍掉",
     "锁定 25 天范围，明确「不做清单」", "确认 friendship 表缺失已修，回归加好友",
     "确认无 GPU 时降级路径", "确认手机端布局断点", "确认 iOS/低端安卓 WebGL 兼容",
     "确认模型体积与启动耗时", "确认签名证书与包名", "确认评委关注点（真实/落地/团队）",
     "确认素材版权（自拍/授权）", "不做清单签字"),

    ("P2 开发", "好友体系打磨：申请置灰、红点、列表",
     "每日站会 + 阻塞清除", "好友申请去重、未读计数接口", "为社区提供作物/地块字典接口",
     "UID 搜索卡片、申请状态、红点", "场景页加「分享给好友」入口", "补 6 类缺素样本 30 张",
     "写好友流程自动化脚本", "把好友/社区写进 PPT 第 5 页", "补 5 条真实心得", "加好友全流程无报错"),
    ("P2 开发", "农友圈：发布器与图片九宫格",
     "盯发布链路联调", "post/save 校验与长度限制", "图片压缩与存储路径规划",
     "发布弹窗、上传、预览、删除；评论与点赞", "场景选择器接我的场景", "—", "上传 20MB 边界、点赞并发 50 次",
     "录 30s 发布演示", "产出 8 条带图心得", "发布→展示→评论一致"),
    ("P2 开发", "实景孪生：球面贴图核心",
     "盯 3D 性能", "scene/save 事务与照片顺序", "—", "—",
     "分片贴图、宽高比反推、天空渐变", "—", "低端机帧率≥30fps", "3D 演示脚本初稿",
     "重拍 1 号棚 8 方位", "旋转无卡顿、无黑缝"),
    ("P2 开发", "实景孪生：热点与照片条",
     "—", "热点字段落库校验", "—", "—", "热点投影跟随、点击弹层、缩略图跳转",
     "—", "热点点击命中率测试", "补热点讲解口径", "标注 8 个热点文案", "8 个热点均可点开"),
    ("P2 开发", "实景孪生：采集向导与编辑",
     "—", "scene 更新时照片全量替换", "—", "—", "多图上传、排序、角度重算、编辑回填",
     "—", "断网/大图异常处理", "补「3 步生成」示意", "补 3 个地块素材", "编辑后不重复照片"),
    ("P2 开发", "个人主页与内容沉淀",
     "—", "user/{id} 聚合接口", "—", "Ta 的场景网格 + 心得列表 + 加好友", "—", "—",
     "跨账号访问测试", "补「一个人的农场主页」页", "补 3 个账号资料", "主页可访问且不越权"),
    ("P2 开发", "视觉侧：诊断结果结构化",
     "—", "诊断记录与心得可关联", "把四层结果压成前端可读 JSON", "诊断页字段对齐",
     "场景热点可挂诊断结论", "缺素阈值按新样本回归", "接口字段一致性测试",
     "补「一张图四层结论」图", "补 15 张病例图", "诊断结论不再串字段"),

    ("P3 联调", "真实数据进场：3 个地块 24 张环拍",
     "排拍摄日程与人员", "批量导入脚本与去重", "历史诊断数据清洗入库",
     "心得与场景交叉关联", "现场指导拍摄角度", "现场补拍病叶样本", "真机拍传全流程",
     "用真实场景替换示意图", "产出 24 张合格环拍", "3 个场景可参观"),
    ("P3 联调", "社交闭环演练：加好友→看场景→评论",
     "组织 9 人互为好友", "修联调暴露的接口问题", "—", "修 UI 错位与空态",
     "修 3D 首帧黑屏", "—", "按用户路径写用例 30 条", "录完整社交流程", "写 10 条互评",
     "30 条用例全过"),
    ("P3 联调", "性能与容量",
     "定性能红线", "feed 加索引，列表≤300ms", "诊断接口 P95≤2s", "首屏≤2.5s（4G）",
     "场景首帧≤3s，纹理并发≤6", "模型常驻内存≤1.2G", "低端机冷启动≤5s",
     "补性能数据页", "—", "红线全部达标"),
    ("P3 联调", "安全与权限",
     "过一遍越权清单", "场景/心得越权、私有可见性", "上传类型与大小校验",
     "Token 失效跳转、XSS 转义", "分享码暴力枚举限流", "—", "越权用例 15 条",
     "补「数据安全」页", "—", "15 条越权全挡"),
    ("P3 联调", "Bug 收敛日",
     "按严重度排序，只修 P0/P1", "P0/P1 修复", "P0/P1 修复", "P0/P1 修复", "P0/P1 修复",
     "P0/P1 修复", "回归全量", "冻结功能清单", "—", "P0 清零"),

    ("P4 打包", "Windows 安装包出包",
     "定版本号 1.0.6", "—", "—", "—", "—", "确认模型随包", "Inno Setup 编译、装/卸/升级",
     "补「一键部署」页", "—", "干净机安装可用"),
    ("P4 打包", "安卓 APK 出包与签名",
     "—", "—", "—", "手机端布局适配复查", "低端机 3D 降级", "—",
     "versionCode 5、签名、3 机型安装", "补「移动端」页", "—", "3 机型可装可登录"),
    ("P4 打包", "真机全流程与离线",
     "—", "—", "—", "弱网重试与提示", "离线缓存上次场景", "—",
     "飞行模式/弱网/切后台 20 用例", "补「现场可用」证据", "—", "弱网不白屏"),
    ("P4 打包", "文档与源码包",
     "README、BUILD 更新", "接口文档（community 全量）", "算法说明与指标",
     "组件与页面说明", "3D 实现说明", "模型卡（输入/输出/指标）", "部署手册",
     "技术架构页", "素材清单与授权", "换机可重建"),
    ("P4 打包", "故障演练与回滚",
     "定回滚剧本", "数据库备份/恢复演练", "模型 .bak 回滚演练",
     "前端静态回滚", "场景数据修复脚本", "—", "断网/断电/磁盘满演练",
     "补「稳」的一页", "—", "10 分钟内可回滚"),

    ("P5 材料", "PPT 定稿（结构+数据）",
     "统稿，砍到 15 页", "提供接口/表结构图", "提供算法指标表", "提供页面截图",
     "提供 3D 动图", "提供混淆矩阵/PR 曲线", "提供测试报告", "定稿并配音",
     "提供真实数据看板", "评委 3 分钟能听懂"),
    ("P5 材料", "演示视频与展板",
     "脚本与分镜", "—", "—", "配合录屏", "配合录 3D 旋转", "配合录诊断",
     "录 App 端", "剪辑 4 分钟版 + 1 分钟版", "出展板文案", "视频无卡顿无错字"),
    ("P5 材料", "答辩演练（3 轮）+ 提交备份",
     "控时与分工；代码打 tag、材料三处备份", "答技术追问：表设计/越权", "答算法追问：为什么 ONNX/阈值",
     "答产品追问：为什么做社交", "答 3D 追问：为什么不做 NeRF", "答精度追问",
     "答工程追问：怎么打包/回滚", "答商业追问：怎么收费/推广", "答数据追问：数据哪来",
     "3 轮均≤8 分钟"),
    ("P5 材料", "现场答辩",
     "开场 40s 讲清「我们解决谁的什么问题」", "现场演示社区链路", "现场演示诊断",
     "现场演示移动端", "现场演示 360 旋转", "现场演示模型迭代", "现场演示安装包",
     "收尾讲下一步与团队", "现场补数据", "全程无卡壳"),
]

for i, (stage, goal, a, b, c, d, e, f, g, h, j, k) in enumerate(plan, start=1):
    day_date = D1 + timedelta(days=i - 1)
    wk = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"][day_date.weekday()]
    ws.append([f"D{i}", day_date.strftime("%m-%d") + " " + wk, stage, goal, a, b, c, d, e, f, g, h, j, k])
    r = ws.max_row
    ws.cell(row=r, column=1).font = Font(name=FONT, size=10, bold=True, color=DARK)
    ws.cell(row=r, column=1).alignment = Alignment(horizontal="center", vertical="center")
    ws.cell(row=r, column=2).alignment = Alignment(horizontal="center", vertical="center")
    ws.cell(row=r, column=4).font = Font(name=FONT, size=9, bold=True, color="111827")
    if stage.startswith("P1"):
        ws.cell(row=r, column=3).fill = PatternFill("solid", fgColor=LIGHT)
    elif stage.startswith("P2"):
        ws.cell(row=r, column=3).fill = PatternFill("solid", fgColor="EFF6FF")
    elif stage.startswith("P3"):
        ws.cell(row=r, column=3).fill = PatternFill("solid", fgColor="FFFBEB")
    elif stage.startswith("P4"):
        ws.cell(row=r, column=3).fill = PatternFill("solid", fgColor="F5F3FF")
    else:
        ws.cell(row=r, column=3).fill = PatternFill("solid", fgColor="FEF2F2")

fill_rows(ws, 2, height=54, font_size=8.5)
for r in range(2, ws.max_row + 1):
    ws.cell(row=r, column=3).alignment = Alignment(horizontal="center", vertical="center")
set_widths(ws, [5, 8, 9, 24, 24, 24, 24, 24, 24, 20, 21, 20, 20, 18])
ws.freeze_panes = "E2"

# =====================================================================
# Sheet 3 角色
# =====================================================================
ws = wb.create_sheet("03-九人角色与技能")
cols = ["编号", "角色", "建议人选", "核心职责（一句话）", "必须看懂的代码 / 文件",
        "必须掌握的软件与技术栈", "前 3 天学习顺序", "交付物", "主要协作对象", "考核标准（可量化）"]
ws.append(cols)
style_header(ws, height=42)

roles = [
    ("T1", "队长 / 项目总控", "李梓鹏（教师）或学生队长",
     "定范围、拆任务、每天站会、对评委讲总故事",
     "README.md、BUILD.md、docs/系统定位_服务农民与政府.md、router/index.js（全局路由）",
     "飞书/腾讯文档看板、Git 分支规范、Excel 甘特、答辩控时",
     "1) 读 BUILD.md 会重建 2) 读路由会讲页面关系 3) 写 25 天看板",
     "作战表、周报、答辩总稿、风险清单", "所有人",
     "每日站会不缺席；里程碑零延期≥90%；答辩 8 分钟内讲完"),
    ("T2", "后端A · 社区与账号", "后端基础较好的学生",
     "社区/好友/场景接口、权限与数据一致性",
     "FarmCommunityController.java、FarmCommunityService.java、FriendshipController.java、"
     "FriendshipServiceImpl.java、UserController.java、TokenUtils.java、CorsConfig.java",
     "Spring Boot 3.4、MyBatis-Plus、JdbcTemplate、MySQL 8、JWT、REST、Postman",
     "1) 看 Controller 路由 2) 看 Service SQL 3) 用 verify_community.py 跑通",
     "接口文档、表结构图、验收脚本全绿", "T4 前端A、T7 测试",
     "接口 P95≤300ms；越权用例 100% 拦截；新增接口有脚本覆盖"),
    ("T3", "后端B · 算法对接与数据", "会 Python + 一点 Java 的学生",
     "诊断结果结构化、统计聚合、知识库与数据清洗",
     "vision/diagnosis_service.py、vision/onnx_engine.py、CropDiagnosisController.java、"
     "StatisticController.java、knowledge/disease_kb.json、agent/ 目录",
     "Python 3.12、Flask、ONNX Runtime、NumPy/OpenCV、Pandas、SQL 聚合",
     "1) 跑通单图诊断 2) 读 KB JSON 结构 3) 改一个阈值看结果变化",
     "诊断字段说明、指标表、区域统计口径", "T6 视觉、T9 数据",
     "四层结果字段零错位；统计口径可复算"),
    ("T4", "前端A · 社区与移动端", "会 Vue 的学生",
     "农友圈、个人主页、移动端适配与交互细节",
     "views/Community.vue、views/UserHome.vue、views/Chat.vue、utils/request.js、"
     "utils/authStorage.js、components/Aside.vue",
     "Vue 3、Element Plus、axios、CSS Grid/Flex、响应式断点、Capacitor 基础",
     "1) 改一个卡片样式 2) 接一个列表接口 3) 做一次手机端复检",
     "社区 3 个页面、移动端适配报告", "T2 后端A、T5 前端B",
     "页面无 console error；手机端无横向滚动；首屏≤2.5s"),
    ("T5", "前端B · 3D 数字孪生", "有图形学兴趣的学生",
     "实景孪生球面贴图、热点投影、3D 园区页维护",
     "views/RealityTwin.vue、views/FarmMap3D.vue、assets/models、three 版本与 OrbitControls 用法",
     "Three.js、WebGL 基础、球坐标与投影、GLTF、性能分析（fps/纹理内存）",
     "1) 看懂 buildPanorama 2) 手改 thetaLen 观察变化 3) 加一个热点",
     "实景孪生模块、3D 性能报告", "T4 前端A、T9 数据",
     "8 张场景旋转≥30fps；热点命中 100%；无黑缝"),
    ("T6", "视觉算法", "做过 YOLO 的学生",
     "模型推理、缺素判定、每日权重迭代与指标",
     "vision/onnx_engine.py、export_onnx.py、verify_onnx.py、daily_weight_iteration.py、"
     "train_corn_agml.py、model_onnx/",
     "Ultralytics、ONNX、OpenCV、HSV 分割、mAP/PR、数据增强",
     "1) 跑 verify_onnx 2) 看一次迭代日志 3) 复现一张错例",
     "模型卡、指标表、错例分析", "T3 后端B、T9 数据",
     "Top1≥0.75；缺素误判≤15%；迭代可回滚"),
    ("T7", "测试 / 打包（APK+exe）", "细心的学生",
     "用例、真机矩阵、签名打包、安装卸载回归",
     "installer.iss、make_source_zip.py、frontend/android/app/build.gradle、"
     "verify_*.py、dist_build/ 结构",
     "Inno Setup、Gradle/Android SDK、adb、Charles/抓包、Postman、Excel 用例",
     "1) 装一次 exe 2) 打一次 debug apk 3) 跑 verify_community.py",
     "测试报告、安装包、回滚手册", "T2、T7 自己、T8 PPT",
     "P0 缺陷清零；3 机型安装成功；回滚≤10 分钟"),
    ("T8", "PPT / 路演 / 商业", "表达能力强的学生",
     "故事线、15 页 PPT、4 分钟视频、答辩 Q&A",
     "docs/、README、截图目录 docs/shots、指标表（由 T3/T6 提供）",
     "PowerPoint/WPS、剪映或 Premiere、信息图、路演结构（问题-方案-验证-价值）",
     "1) 背下 3 句话定位 2) 做 3 页样张 3) 找人试讲一次",
     "PPT、视频、展板、Q&A 手册", "T1 队长、T9 数据",
     "3 分钟讲清；评委追问不卡壳；数据均有出处"),
    ("T9", "数据 / 内容运营", "跑现场、会拍照的学生",
     "环拍采集、心得撰写、标注治理、素材归档",
     "docs/视频制作/、data/test_samples/、docs/shots/、CVAT 标注规范（项目内）",
     "手机拍摄（水平/重叠 30%）、CVAT、Excel、图片压缩、文案",
     "1) 按 SOP 拍一个 8 方位 2) 写 3 条心得 3) 标注 30 张",
     "3 个场景 24 张、20 条心得、标注集", "T5 前端B、T6 视觉",
     "场景一次通过率≥80%；心得有图有结论"),
]
for i, row in enumerate(roles, start=1):
    ws.append(list(row))
fill_rows(ws, 2, height=92, font_size=8.8)
for r in range(2, ws.max_row + 1):
    ws.cell(row=r, column=1).font = Font(name=FONT, size=10, bold=True, color=DARK)
    ws.cell(row=r, column=2).font = Font(name=FONT, size=9.5, bold=True, color="111827")
    ws.cell(row=r, column=1).alignment = Alignment(horizontal="center", vertical="center")
set_widths(ws, [5, 16, 16, 26, 44, 32, 30, 24, 18, 26])
ws.freeze_panes = "C2"

# =====================================================================
# Sheet 4 代码地图
# =====================================================================
ws = wb.create_sheet("04-代码与技术栈地图")
cols = ["模块", "关键文件 / 目录", "语言·框架", "要理解的核心逻辑", "谁必须懂", "上手难度", "常见坑"]
ws.append(cols)
style_header(ws, height=36)

code_map = [
    ("社区后端", "backend/.../controller/FarmCommunityController.java", "Java / Spring MVC",
     "9 组路由：场景 CRUD、分享码、心得 CRUD、点赞、评论、个人主页、统计", "T2、T1", "低",
     "所有接口都要 TokenUtils.getCurrentUser()，漏了会 NPE"),
    ("社区服务", "backend/.../service/FarmCommunityService.java", "Java / JdbcTemplate",
     "启动建 6 张表、场景-照片事务、可见性判定（公开/好友/自己）、feed 组装", "T2、T3", "中",
     "改字段要同步 SELECT 别名，前端按 camelCase 取"),
    ("好友体系", "FriendshipController.java / FriendshipServiceImpl.java", "Java / MyBatis-Plus",
     "UID 搜索、申请-同意、双向 friendship 写入、好友列表带最后一条消息", "T2、T4", "中",
     "friendship 表曾缺失，已在 FarmCommunityService.initSchema 补建"),
    ("账号与鉴权", "UserController.java / TokenUtils.java / utils/request.js", "Spring + axios",
     "注册生成 6 位 uid、JWT 签发、请求头 token 与 Authorization 双兼容", "T2、T4", "中",
     "云端 Flask 只认 Authorization；本地 Java 认 token"),
    ("农友圈页面", "frontend/src/views/Community.vue", "Vue 3 / Element Plus",
     "三 tab 数据流、发布器（上传走 /file/upload）、点赞乐观更新、评论懒加载、UID 搜索", "T4", "中",
     "el-upload 自定义上传要带 token；图片地址要过 mediaUrl 归一化"),
    ("实景孪生", "frontend/src/views/RealityTwin.vue", "Vue 3 / Three.js",
     "SphereGeometry 分片、宽高比反推 phiLen、内翻球、拖动改经纬、热点投影、渐变底球", "T5", "高",
     "跨域会让纹理静默失败；相机在球心不能用 OrbitControls 默认靶点"),
    ("个人主页", "frontend/src/views/UserHome.vue", "Vue 3",
     "Ta 的场景网格 + 心得列表 + 加好友按钮（越权由后端兜）", "T4", "低", "路由参数 id 是数字，注意类型"),
    ("3D 园区", "frontend/src/views/FarmMap3D.vue", "Three.js / GLTF / GSAP",
     "地形、作物模型、无人机航线、天气粒子、点击拾取、STM32 数据驱动动画", "T5", "高",
     "模型加载失败要有 fallback，否则整页白"),
    ("路由与菜单", "router/index.js / components/Aside.vue", "Vue Router",
     "SPA 挂 /app/、静态子路由、菜单分组与排序", "T4、T1", "低",
     "path 与后端接口同名会被 API 抢走（故挂 /app/）"),
    ("视觉服务", "vision/diagnosis_service.py / onnx_engine.py", "Python / Flask / ONNX",
     "四层判断流水线、模型输入尺寸与 stride 对齐、结果 JSON 结构", "T6、T3", "高",
     "导出必须 dynamic=True，否则 960 输入报维度错"),
    ("权重迭代", "vision/daily_weight_iteration.py", "Python / 定时任务",
     "数据指纹、无新数据只做健康巡检、有新数据微调 + 原子替换 + .bak", "T6", "中",
     "替换时正在推理会读到半文件，必须原子 rename"),
    ("知识库", "knowledge/disease_kb.json", "JSON",
     "23 病害 + 6 缺素 + 4 环境规则 + 48 药剂的结构与措辞", "T3、T6", "低",
     "中文键名改动会牵动前后端"),
    ("数据库", "backend/sql/00_schema/*.sql + MySQL 8", "SQL",
     "sys_user(uid)、friend_request、friendship、farm_scene(_photo)、agri_post(_like/_comment)", "T2、T7", "中",
     "建表脚本与运行库可能不同步，以 initSchema 为准"),
    ("打包", "installer.iss / make_source_zip.py / android/app/build.gradle", "Inno Setup / Gradle",
     "版本号三处一致、内嵌 jar、签名与 versionCode", "T7", "中",
     "改了前端忘重打 jar → 装出来是旧页面（曾踩过）"),
    ("验收脚本", "verify_community.py / verify_*.py / shot_community.py", "Python / requests / Playwright",
     "23 条断言覆盖注册-场景-心得-好友-越权；截图留证", "T7、T2", "低",
     "本机代理会劫持 localhost，脚本里 trust_env=False"),
]
for row in code_map:
    ws.append(list(row))
fill_rows(ws, 2, height=56, font_size=9)
set_widths(ws, [14, 46, 22, 52, 12, 9, 40])
ws.freeze_panes = "B2"

# =====================================================================
# Sheet 5 改进清单
# =====================================================================
ws = wb.create_sheet("05-系统改进清单")
cols = ["序号", "类别", "改进项", "现在的样子（问题）", "建议做法", "优先级", "工作量", "谁来做"]
ws.append(cols)
style_header(ws, height=34)

improves = [
    ("性能", "场景纹理内存", "8 张 4K 图同时驻留显存，低端机掉帧", "上传时生成 2048px 长边副本；仅保留当前与相邻 2 张高清", "P0", "2 人日", "T5"),
    ("性能", "首页首屏", "3D 与图表同页加载，4G 下 3s+", "路由级懒加载 + 骨架屏 + 模型延迟加载", "P0", "2 人日", "T4"),
    ("性能", "feed 列表", "全表扫描后内存组装", "加 (visibility, id) 复合索引；作者信息批量查", "P1", "1 人日", "T2"),
    ("安全", "图片外链", "上传文件可被任意域名引用", "保留 CORS 但加 Referer 白名单与防盗链 token", "P1", "1 人日", "T2"),
    ("安全", "分享码枚举", "8 位码理论上可爆破", "加 IP 限流 + 失败 20 次锁定 10 分钟", "P1", "0.5 人日", "T2"),
    ("安全", "XSS", "心得正文用 v-html 渲染", "已做 < > 转义；再补 URL 协议白名单", "P0", "0.5 人日", "T4"),
    ("安全", "弱口令", "注册仅校验长度", "加常见弱口令库与强度提示", "P2", "0.5 人日", "T2"),
    ("体验", "空态与引导", "新用户不知道去拍环拍", "农友圈空态放「3 步采集」图示 + 一键跳转", "P1", "1 人日", "T4"),
    ("体验", "上传进度", "多图上传无进度，像卡住", "el-upload 进度条 + 失败重试单张", "P1", "1 人日", "T4"),
    ("体验", "触屏手势", "手机上缩放与页面滚动冲突", "视口内 touch-action:none，双指改 fov", "P0", "1 人日", "T5"),
    ("体验", "弱网", "3D 首帧黑屏无提示", "加载骨架 + 失败降级为静态图 + 重试", "P1", "1 人日", "T5"),
    ("数据", "场景与地块未打通", "farm_scene 没有 farm_id 关联", "补 farm_id 外键，从地块页可直接进场景", "P1", "1.5 人日", "T2"),
    ("数据", "诊断与心得未联动", "心得里不能引用诊断结论", "心得可挂 diagnosis_id，展示结论卡片", "P2", "2 人日", "T3"),
    ("数据", "回收站", "删除即物理删", "软删除 + 30 天回收站", "P2", "1.5 人日", "T2"),
    ("部署", "一键部署", "手工停进程、拷 jar", "写 start/stop/upgrade 脚本 + 健康检查", "P0", "1 人日", "T7"),
    ("部署", "日志", "日志混在控制台", "按天切割 + 关键字告警（401/500）", "P1", "1 人日", "T2"),
    ("部署", "备份", "只备份数据库文件", "每日 dump + 上传目录增量，保留 7 天", "P0", "1 人日", "T7"),
    ("合规", "隐私协议", "注册无隐私告知", "加勾选与说明页（采集照片用途/位置）", "P0", "0.5 人日", "T8"),
    ("合规", "数据脱敏", "区域热力图可能暴露农户", "镇级聚合、少于 5 户不显示", "P1", "1 人日", "T3"),
    ("内容", "种子内容", "冷启动没内容", "邀请 10 位农户 + 团队自建 30 条高质量心得", "P0", "3 人日", "T9"),
]
for i, row in enumerate(improves, start=1):
    ws.append([i] + list(row))
fill_rows(ws, 2, height=44, font_size=9)
for r in range(2, ws.max_row + 1):
    p = ws.cell(row=r, column=6).value
    color = {"P0": RED, "P1": AMBER, "P2": LIGHT}.get(p, LIGHT)
    ws.cell(row=r, column=6).fill = PatternFill("solid", fgColor=color)
    for c in (1, 6):
        ws.cell(row=r, column=c).alignment = Alignment(horizontal="center", vertical="center")
set_widths(ws, [5, 8, 20, 34, 46, 6, 9, 9])
ws.freeze_panes = "C2"

# =====================================================================
# Sheet 6 风险与答辩
# =====================================================================
ws = wb.create_sheet("06-风险与答辩")
ws.sheet_view.showGridLines = False
title_row(ws, "一、风险清单（按影响排序）", 6)
ws.append(["序号", "风险", "概率", "影响", "应对预案", "责任人"])
style_header(ws, row=2, height=30)

risks = [
    ("现场环拍不合格（逆光/重叠不足）", "高", "演示出现硬缝，观感差", "D13 前完成 3 个地块重拍；SOP 卡「顺时针 45°、重叠 30%、锁定曝光」", "T9"),
    ("低端安卓 WebGL 掉帧", "中", "移动端演示卡顿", "纹理降到 2048、限并发 4、提供「流畅模式」开关", "T5"),
    ("arcgis/高德等第三方服务到期", "中", "地图页打不开", "保留 Leaflet 离线底图降级", "T4"),
    ("GPU 被产线任务占满", "中", "训练/迭代失败", "错峰 + 限制显存 + 单卡排队", "T6"),
    ("打包版本与源码不一致", "中", "装出来是旧页面（已踩过）", "打包脚本强制「先 build 前端再 package」，产物校验 hash", "T7"),
    ("评委质疑「只是套壳聊天」", "中", "创新性被压分", "强调「ID+场景+热点+可见性」的农业语义，不是通用社交", "T1"),
    ("评委质疑 3D 不是真重建", "高", "被认为「贴图糊弄」", "主动说明是「环拍球面投影」，并给出 NeRF/3DGS 路线与成本对比", "T5"),
    ("数据合规被追问", "低", "扣分", "现场说明数据来源与授权、脱敏策略、隐私勾选", "T8"),
    ("网络不稳导致现场演示失败", "中", "演示中断", "全本地部署 + 录屏兜底 + 热点共享备份", "T7"),
    ("队员进度不齐", "中", "延期", "每日站会 + 任务看板 + 每人每日必须有可验证产出", "T1"),
]
for i, row in enumerate(risks, start=1):
    ws.append([i] + list(row))
fill_rows(ws, 3, height=40, font_size=9)
for r in range(3, ws.max_row + 1):
    lvl = ws.cell(row=r, column=3).value
    ws.cell(row=r, column=3).fill = PatternFill("solid", fgColor={"高": RED, "中": AMBER, "低": LIGHT}.get(lvl, LIGHT))
    ws.cell(row=r, column=3).alignment = Alignment(horizontal="center", vertical="center")
    ws.cell(row=r, column=1).alignment = Alignment(horizontal="center", vertical="center")

start = ws.max_row + 3
ws.cell(row=start, column=1, value="二、答辩高频问题与标准答法（30 秒版）").font = Font(name=FONT, bold=True, size=13, color=DARK)
ws.merge_cells(start_row=start, start_column=1, end_row=start, end_column=6)
ws.cell(row=start, column=1).fill = PatternFill("solid", fgColor=LIGHT)
ws.row_dimensions[start].height = 30

head = start + 1
for i, h in enumerate(["序号", "评委可能问", "标准答法（背下来）", "", "", "支撑证据"], start=1):
    pass
ws.cell(row=head, column=1, value="序号")
ws.cell(row=head, column=2, value="评委可能问")
ws.merge_cells(start_row=head, start_column=3, end_row=head, end_column=5)
ws.cell(row=head, column=3, value="标准答法（30 秒版，背下来）")
ws.cell(row=head, column=6, value="支撑证据")
for c in range(1, 7):
    cell = ws.cell(row=head, column=c)
    cell.font = Font(name=FONT, bold=True, size=10, color="FFFFFF")
    cell.fill = PatternFill("solid", fgColor=GREEN)
    cell.alignment = Alignment(horizontal="center", vertical="center")
    cell.border = BORDER

qa = [
    ("你们和微信卖农产品有什么区别？",
     "我们不做交易，做「技术协作」。农户最低门槛是拍照和说话：拍一圈地，同行就能远程看这块地；写一条心得，能挂上自家地块和病害结论。微信里这些经验三个月就翻不到了。", "农友圈+实景孪生演示"),
    ("360 场景是真三维重建吗？",
     "不是，我们做的是「环拍球面投影」，8~12 张照片按方位贴在球面，站在一点看四周，成本只有拍照。真三维（NeRF/3DGS）我们评估过，需要多视角视频和 GPU 重建，已列入下一阶段。", "技术路线对比表"),
    ("为什么农户要用你们的社交？",
     "因为它长在诊断上。他今天要治灰霉，系统告诉他怎么治，顺手就能看同村谁家也发过、怎么处理的。社交不是目的，是经验复用。", "心得与诊断关联截图"),
    ("数据从哪来？会不会造假？",
     "病害图来自我们自采和公开数据集，标注在 CVAT 上做，训练/验证分开；社区内容由 10 位合作农户产生，每条带地块与时间。", "数据来源清单"),
    ("模型精度多少？",
     "5 个 ONNX 模型，验证集 Top1 0.78，单图 30~75ms；缺素判定用颜色指纹，误判率控制在 15% 以内，且给出置信度低时提示人工复核。", "指标表/混淆矩阵"),
    ("为什么用 ONNX 不用 PyTorch？",
     "安装包体积。torch 带 CUDA 5.2GB 装不进安装包，ONNX 运行时 40MB，CPU 上单图比 torch 还快，且与 torch 输出逐图对齐偏差为 0。", "体积与耗时对比"),
    ("好友和隐私怎么处理？",
     "注册只给一个 6 位 ID，不加手机号也能用；心得三档可见性，场景默认公开但可设仅好友；区域统计做镇级聚合，少于 5 户不显示。", "权限用例 15 条"),
    ("这套东西真能落地吗？",
     "已经跑在产线上：一台工控机 + 一个摄像头 + 这套系统，工厂线束/风管工位在做视觉检测与 SOP；农业端在增城基地做了 3 个地块验证。", "现场照片/部署图"),
    ("商业化怎么走？",
     "三段：合作社/基地买软件授权（本地部署）；区域平台按镇订阅（政府侧热力图）；专家问诊抽成（后期）。先做前两段。", "商业画布"),
    ("9 个人 25 天怎么分工的？",
     "两条线并行：社区线（后端+前端+测试）和孪生线（3D+数据采集），视觉与 PPT 穿插。每天 21:00 站会，里程碑卡死，P0 缺陷不清零不进入下一阶段。", "本 Excel 日程表"),
    ("最难的技术点是什么？",
     "球面分片的宽高比反推。直接按等角贴会把 4:3 照片拉扁，我们按 thetaLen/aspect 反算垂直覆盖角，照片不变形；剩下的天空用渐变底球补，才没有黑缝。", "代码片段"),
    ("如果网络断了还能用吗？",
     "诊断在本地 5000 端口，社区在内网 9090，都不依赖公网；手机端会缓存上次场景。现场演示就是全本地。", "离线演示"),
    ("你们的数据表设计？",
     "6 张核心表：farm_scene（场景）、farm_scene_photo（照片+方位+热点）、agri_post（心得）、agri_post_like、agri_post_comment、friendship（双向好友）。场景与心得用 scene_id 双向关联。", "ER 图"),
    ("为什么心得要关联场景？",
     "因为农业经验是「地块绑定」的。同一句话在 3 号棚成立，在沙土地可能不成立。关联场景后，读者能点进去看土壤、看长势，判断能不能照搬。", "场景-心得联动截图"),
    ("下一步做什么？",
     "三件事：真拼接（OpenCV）替代分片、场景时间轴做生长回溯、区域热力图接政府侧。前两件是体验，第三件是价值。", "路线图"),
]
r = head + 1
for i, (q, a, ev) in enumerate(qa, start=1):
    ws.cell(row=r, column=1, value=i)
    ws.cell(row=r, column=2, value=q)
    ws.merge_cells(start_row=r, start_column=3, end_row=r, end_column=5)
    ws.cell(row=r, column=3, value=a)
    ws.cell(row=r, column=6, value=ev)
    for c in range(1, 7):
        cell = ws.cell(row=r, column=c)
        cell.font = Font(name=FONT, size=9, color="1F2937")
        cell.alignment = Alignment(vertical="top", wrap_text=True)
        cell.border = BORDER
    ws.cell(row=r, column=2).font = Font(name=FONT, size=9, bold=True, color="111827")
    ws.cell(row=r, column=1).alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[r].height = 44
    r += 1
set_widths(ws, [5, 30, 30, 26, 26, 22])

# =====================================================================
# Sheet 7 验收
# =====================================================================
ws = wb.create_sheet("07-验收清单")
cols = ["编号", "功能点", "验收方式", "通过标准", "证据留存", "负责人", "状态"]
ws.append(cols)
style_header(ws, height=32)

accept = [
    ("注册即得 6 位农友 ID", "注册两个新号，看返回 uid", "6 位数字且不重复", "verify_community.py 输出", "T2", "已通过"),
    ("按 UID 搜索并加好友", "B 搜 A 的 ID → 申请 → A 同意", "双方好友列表互相出现", "截图 + 脚本断言", "T2", "已通过"),
    ("好友动态可见性", "B 发「仅好友」心得，C 登录查看", "B 好友可见、C 不可见", "三账号对比截图", "T2", "已通过"),
    ("发布心得（图文+话题）", "发一条带 2 图 + 2 话题", "列表可见、图片可预览、话题可筛选", "页面截图", "T4", "已通过"),
    ("点赞/取消点赞", "连点两次", "计数 +1 后 -1，不重复", "脚本断言", "T2", "已通过"),
    ("评论", "发一条评论并刷新", "评论落库、计数 +1", "脚本断言", "T2", "已通过"),
    ("创建 8 方位环拍场景", "上传 8 张→保存", "生成 sceneId 与分享码，照片按方位排序", "脚本 + 截图", "T2/T5", "已通过"),
    ("360 旋转与热点", "拖动一圈、点 8 个热点", "画面连续、每个热点可弹说明", "录屏 30s", "T5", "已通过"),
    ("场景分享码打开", "未登录用分享码访问公开场景", "可看到场景详情", "curl + 截图", "T2", "已通过"),
    ("编辑场景不重复照片", "编辑后改 2 张再保存", "照片数正确、无重复", "脚本断言", "T2", "待复验"),
    ("越权删除他人场景", "B 删 A 的场景", "返回 403 且数据不变", "脚本断言", "T2", "已通过"),
    ("未登录访问社区接口", "无 token 请求 feed", "返回 401/403", "脚本断言", "T2", "已通过"),
    ("3D 入口与降级", "从 3D 孪生页点「实景孪生」", "跳转正确；无场景时显示引导", "截图", "T5", "已通过"),
    ("手机端布局", "375×812 视口访问三个新页", "无横向滚动、按钮可点", "手机截图", "T4", "待复验"),
    ("图片跨域", "用 127.0.0.1 打开含图页面", "图片与 3D 纹理均正常", "对比截图", "T5", "已通过"),
    ("安装包更新后是新页面", "装 exe → 打开发布页", "能看到农友圈入口", "现场演示", "T7", "待打包"),
    ("APK 安装与登录", "3 机型安装后登录", "可登录、可看社区", "真机截图", "T7", "待打包"),
    ("一键重建", "按 BUILD.md 从源码重建", "30 分钟内可起", "计时记录", "T7", "待复验"),
]
for i, row in enumerate(accept, start=1):
    ws.append([i] + list(row))
fill_rows(ws, 2, height=36, font_size=9)
for r in range(2, ws.max_row + 1):
    st = ws.cell(row=r, column=7).value
    ws.cell(row=r, column=7).fill = PatternFill(
        "solid", fgColor={"已通过": LIGHT, "待复验": AMBER, "待打包": "EFF6FF"}.get(st, LIGHT2))
    for c in (1, 7):
        ws.cell(row=r, column=c).alignment = Alignment(horizontal="center", vertical="center")
set_widths(ws, [5, 30, 34, 34, 26, 12, 10])
ws.freeze_panes = "C2"

for name in ["01-创新点清单", "02-25天日程(9人)", "03-九人角色与技能",
             "04-代码与技术栈地图", "05-系统改进清单", "07-验收清单"]:
    autofit_rows(wb[name], min_h=26)

# 06 表的问答区合并了单元格，单独按列宽估算
ws6 = wb["06-风险与答辩"]
for r in range(1, ws6.max_row + 1):
    if ws6.row_dimensions[r].height and ws6.row_dimensions[r].height >= 40:
        continue
    ws6.row_dimensions[r].height = 42

os.makedirs(os.path.dirname(OUT), exist_ok=True)
wb.save(OUT)
print("saved:", OUT)
print("sheets:", wb.sheetnames)
