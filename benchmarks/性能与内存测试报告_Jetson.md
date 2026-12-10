# Jetson 板载模型性能与内存测试报告

> 测试时间：2026-12-10 13:14–13:18
> 目标：`192.168.1.123`（Jetson Orin Nano Super，JetPack R36.4.7）
> 方式：通过既有 HTTP 接口只读压测，未改服务配置、未重启任何进程
> 原始数据：`bench_result.json` / `bench_concurrent.json` / `bench_voice.json`

---

## 一、模型清单（8 个，全部在线）

| 类别 | 模型 | 类别数 | 权重大小 |
|---|---|---|---|
| 核心 | tomato_best.onnx | 9 | ~11 MB |
| 核心 | corn_best.onnx | 4 | ~11 MB |
| 核心 | rice_best.onnx | 3 | ~11 MB |
| 核心 | strawberry_best.onnx | 7 | ~11 MB |
| 核心 | ripeness_best.onnx | 成熟度 | ~12 MB |
| 扩展 | StrawDet-YOLO.onnx | 12（虫害/缺素/病害） | 18.7 MB |
| 扩展 | sugarcane_yolov8.onnx | 1（虫害） | 44.7 MB |
| 扩展 | tomato10_best.onnx | 10（病害/虫害/病毒） | 80.4 MB |

`/api/extra/models` 实测三个扩展模型 `deployed=true`；`/api/health` 五个核心模型全部加载。

---

## 二、单模型推理延迟（6 轮热启动，毫秒）

| 模型 | 冷启动 | 客户端平均 | 客户端 P95 | 服务端平均 | 服务端 P95 |
|---|---:|---:|---:|---:|---:|
| tomato（核心） | 266 | **176.6** | 187.4 | 140.2 | 147 |
| corn（核心） | 196 | **207.6** | 214.1 | 147.8 | 152 |
| rice（核心） | 201 | **201.1** | 229.9 | 150.8 | 160 |
| strawberry（核心） | 218 | **210.5** | 229.5 | 152.3 | 165 |
| StrawDet-YOLO（扩展） | 325 | **302.4** | 318.2 | — | — |
| sugarcane_yolov8（扩展） | 628 | **547.0** | 574.8 | — | — |
| tomato10_best（扩展） | 1378 | **1207.3** | 1280.8 | — | — |

**结论**
- 5 个核心模型稳定在 **176–211 ms**，服务端推理约 140–152 ms，开销主要是 HTTP multipart 传输（约 30–60 ms）。
- 扩展模型随权重体积线性变慢：18 MB→302 ms，43 MB→547 ms，77 MB→1207 ms。**tomato10_best 是最重的模型，约为核心模型的 6 倍**。
- 冷启动比热启动慢 30–170 ms（载入 ONNX session / 预热），但幅度可接受。

---

## 三、并发压力测试（吞吐 rps / 平均延迟 / P95 / 错误数）

| 并发 | 核心 corn rps | 核心 avg | 核心 P95 | 扩展 StrawDet rps | 扩展 avg | 扩展 P95 | 错误 |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | 4.68 | 213 ms | 262 ms | 3.22 | 309 ms | 331 ms | 0 |
| 2 | 6.76 | 292 ms | 328 ms | 4.25 | 467 ms | 502 ms | 0 |
| 4 | 7.33 | 535 ms | 697 ms | 4.51 | 852 ms | 1103 ms | 0 |
| 8 | 7.69 | 1008 ms | 1378 ms | 4.88 | 1513 ms | 2084 ms | 0 |

**结论**
- **吞吐在 4 路后饱和**：核心约 7.3 rps，扩展约 4.5 rps。继续加并发只增延迟、不增吞吐。
- 8 路并发下 P95 达 1.4 s（核心）/ 2.1 s（扩展），但仍 **零错误、无崩溃**，说明服务稳定。
- 扩展模型并发能力明显弱于核心模型（约 60%），瓶颈在更大的权重与 longer inference。
- 建议：生产环境单路部署控制在 **2–4 并发**，超过则用多实例或模型分级（默认只跑核心，扩展按需）。

---

## 四、语音 / VLM 服务延迟

| 检查项 | 延迟 |
|---|---:|
| ASR health（SenseVoiceSmall） | 41.2 ms |
| TTS health（Piper zh_CN-huayan-medium） | 5.7 ms |
| VLM health（SmolVLM2-500M，CUDA+CPU 混合） | 8.2 ms |
| 现场网关 health | 27.2 ms |

| 语音对话场景 | 延迟 | 返回 WAV |
|---|---:|---:|
| 文本→语音（热启动，问虫害） | 92.8 / 53.9 ms | ~399 KB |
| 文本→语音（**首次触发 VLM 冷启动**） | **5646 ms** | ~387 KB |
| 文本→语音（VLM 预热后复测 ×3） | 80.4 / 49.7 / 53.9 ms | — |

**关键发现**：首次请求触发 VLM 冷启动约 **5.6 秒**，热启动后降到 **50–80 ms**（约 70 倍差距）。
建议在网关启动时预热 VLM，或在 UI 上给首次对话加"正在初始化"提示。

---

## 五、内存 / GPU / 温度（板子级，需 SSH）

**本轮未能实测**：当前会话对 Jetson 的 SSH 免密登录不通（`nvidia@192.168.1.123`、专用密钥、Tailscale SSH 均被拒），
且服务未暴露 `/metrics`、`/api/stats` 等系统指标接口。按"只读、不干扰现场服务"的边界，**未尝试任何绕过手段**。

已提供采集脚本 `jetson_resource_probe.sh`，在 Jetson 上执行即可拿到：

```bash
bash jetson_resource_probe.sh
# 采集：free -h / swap / MemInfo / tegrastats / 温度 sysfs / GPU 频率 / df -h / 各服务进程 RSS
# 输出同时写入 /tmp/jetson_resource_probe.txt
```

从 HTTP 间接推断：
- VLM 服务 `providers` 显示 `CUDAExecutionProvider` 在前，说明 **GPU 可用且被优先使用**；
- VLM 加载耗时 4.134 s，与 5.6 s 首请求冷启动吻合，说明冷启动主要来自 VLM 初始化；
- 8 路并发零错误、无 OOM，说明在 8 并发内内存压力可控。

---

## 六、总体结论与建议

1. **核心模型性能达标**：单路 ~180–210 ms，4 路并发 ~7.3 rps，满足现场叶片实时诊断。
2. **扩展模型需按需加载**：tomato10_best 单路 1.2 s、并发 4.5 rps，不适合高频调用；建议默认只跑核心模型，用户显式选择时再跑扩展。
3. **并发上限建议 4**：4→8 并发吞吐仅 +5%，延迟翻倍，收益递减。
4. **VLM 必须预热**：否则首次语音对话 5.6 s，体验差。
5. **内存实测待补**：执行 `jetson_resource_probe.sh` 后即可补齐 RAM/GPU/温度/进程 RSS 数据，报告可再更新。

---

## 附：原始数据文件

- `bench_result.json` — 8 模型单路延迟（冷/热、client/server）
- `bench_concurrent.json` — 1/2/4/8 并发压测
- `bench_voice.json` — 语音/VLM 延迟与健康检查
- `bench_jetson_models.py` / `bench_jetson_concurrent.py` / `bench_jetson_voice.py` — 压测脚本
- `jetson_resource_probe.sh` — 板子级资源采集脚本
