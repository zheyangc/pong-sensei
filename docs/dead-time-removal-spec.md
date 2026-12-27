# Pong-Sensei 自动去死球切回合引擎 — 技术规格说明书 (Spec v1.0)

> **状态**：v1.0 Verified（双端人工 Golden GT 实测达标）  
> **仓库**：[https://github.com/zheyangc/pong-sensei](https://github.com/zheyangc/pong-sensei)  
> **核心代码**：`backend/pong_sensei/media.py` · `backend/pong_sensei/hybrid_segmenter.py` · `backend/pong_sensei/eval_framework.py`

---

## 1. 目标、范围与验收指标 (Scope & SLA)

### 1.1 产品定位
构建一个高精度、可扩展的乒乓球视频**自动去死球切回合引擎**，从包含大量捡球、擦汗、暂停与局间休息的原始比赛录像中，精准提取每一个真实有效回合的时间区间。

### 1.2 输入输出契约 (I/O Contract)
- **输入 (Input)**：
  1. **本地视频文件**：支持 `MP4` / `MOV` / `WebM`，最长 **1 小时**，`1080p 30–60fps`，单文件体积 **≤ 5 GB**（支持指定可选子区间 `[clip_start_sec, clip_end_sec]`）。
  2. **公开 YouTube 链接**：支持传入 YouTube URL 及目标起止时间 `(clip_start_sec, clip_end_sec)`。
- **输出 (Output)**：
  1. 按时间升序排列的纯净回合区间列表：`[(start_sec, end_sec), ...]`（附带可选极简备注与自动局分界编号）。
  2. 透明的 API 用量与成本账单：`UsageRecord`（`model`、`input_tokens`、`output_tokens`、`estimated_cost_usd`）。

### 1.3 硬性验收指标 (SLA)
| 维度 | 达标红线 | 说明 |
| :--- | :--- | :--- |
| **主准确率 (F1 @ tIoU ≥ 0.50)** | **≥ 90%** | 同时要求 `Precision ≥ 90%` 且 `Recall ≥ 90%` |
| **边界精度 (Start / End MAE)** | **≤ 1.0 秒** | 匹配成功回合的起止点平均误差，确保不截断抛球发球、不拖入捡球 |
| **长视频稳定性** | **1 小时 / ≤ 5 GB 无漂移** | 不触发 2 GB API 限制（413）、不发生后半段漏检、内存峰值 < 1.5 GB |

### 1.4 明确非目标 (Non-Goals / 后续迭代)
- ❌ 逐回合技战术识别（胜负 / 正反手 / 旋转 / 擦网）
- ❌ 拼接导出新的无死球 MP4 视频文件
- ❌ 独立前端交互界面优化（现有 `frontend/` 仅作为可选核对/导出 GT 工具保留）

---

## 2. 系统架构与数据流 (Architecture)

本引擎经消融实验精简为 **3 个高内聚纯 Python 模块 + 4 步极简主干**：

```mermaid
flowchart LR
    IN_LOC["本地视频\n(<=1h, 1080p, <=5GB)"] --> STEP1
    IN_YT["YouTube URL\n+ (start, end)"] --> STEP1

    subgraph M1["media.py (Layer 0: 统一摄入与时间码代理)"]
        STEP1["1. yt-dlp 区间下载 480p\n(仅 YouTube 走此步)"] --> STEP2["2. ffmpeg VideoToolbox\n生成 360p/2fps 代理 (~100MB/h)\n左上角烧录黄色时间码 T=XXXX.Xs"]
    end

    subgraph M2["hybrid_segmenter.py (核心切分引擎)"]
        STEP2 --> STEP3["3. 75s 重叠短窗 (重叠10s)\n4线程并发调 gemini-4-hydrogen @ 2fps\n强制读取画面像素时间码"]
        STEP3 --> STEP4["4. 边缘防截断跨窗去重\n过滤 <1.0s 噪点与 >60s 异常"]
    end

    STEP4 --> OUT["输出\n[(start_sec, end_sec), ...] + UsageRecord"]

    subgraph M3["eval_framework.py (离线量化评测)"]
        GT["人工锁定 Golden GT\n(.gt.json)"] --> EVAL["scipy 匈牙利 1-to-1 匹配\nF1@0.50/0.70 · MAE · 死球剔除率"]
        OUT -. "预测结果" .-> EVAL
        EVAL --> ART["history.jsonl + 可视化 diff.html"]
    end
```

### 核心组件职责
1. **[media.py](file:///Users/zheyangcen/Repo/pong-sensei/backend/pong_sensei/media.py)**：
   - `resolve_ffmpeg_binary()`：自动定位系统 `ffmpeg` 或内置 `imageio-ffmpeg`（跨平台零配置）；
   - `probe_video_duration(video_path)`：通过 `ffmpeg` 探测精确时长（兼容 iPhone `.MOV`）；
   - `download_youtube_segment(url, out, start, end)`：通过 `yt-dlp --download-sections` 仅拉取目标区间 480p 流；
   - `create_timecoded_proxy(...)`：macOS 自动启用 Apple Silicon `videotoolbox` 硬件解码（失败自动回退 CPU），**先降帧 `fps=2.0` 再缩放 `360p`**（速度提升 10x+），左上角通过 `drawtext` 烧录高对比黄色绝对时间码 `T=XXXX.Xs`。
2. **[hybrid_segmenter.py](file:///Users/zheyangcen/Repo/pong-sensei/backend/pong_sensei/hybrid_segmenter.py)**：
   - `build_short_windows(duration_sec, 75.0, 10.0)`：将长片切分为步长 65s、重叠 10s 的短窗口；
   - `HybridRallySegmenter.segment(...)`：一次性上传代理至 Gemini Files API，并发扫描所有短窗，请求结束后自动删除云端临时文件；
   - `deduplicate_short_window_rallies(...)`：对重叠区重复检测按 `overlap_ratio >= 0.35` 或 `gap <= 0.6s` 合并，**优先保留未贴近窗口边缘（`edge_margin >= 1.5s`）的完整检测**。
3. **[eval_framework.py](file:///Users/zheyangcen/Repo/pong-sensei/backend/pong_sensei/eval_framework.py)**：
   - `evaluate_predictions(...)`：基于 `scipy.optimize.linear_sum_assignment`（匈牙利算法）做严格 1 对 1 最优匹配，产出全量评测报告；
   - `append_eval_history(...)` & `render_html_diff(...)`：沉淀实验账本并生成零依赖单文件 HTML 误差时间轴图。

---

## 3. 核心数据模型 (Core Data Models)

所有模型基于 Pydantic v2 定义并执行运行时强校验：

### 3.1 切分管线模型（`backend/pong_sensei/models.py`）
| Model | 字段 | 类型与约束 | 说明 |
| :--- | :--- | :--- | :--- |
| **`RawRallyWindow`** | `start_sec` | `float (ge=0.0)` | 回合开始秒数（抛球发球），自动保证 `end_sec >= start_sec` |
| | `end_sec` | `float (ge=0.0)` | 回合结束秒数（死球落地/出界/停拍） |
| | `brief_note` | `str = ""` | 可选超短备注（≤ 4 词） |
| **`RallySegmentationOutput`** | `rallies` | `list[RawRallyWindow]` | 直接作为 Gemini `response_format.schema` 强制约束结构化 JSON 输出 |
| **`UsageRecord`** | `stage` / `model` | `str` | 阶段名与实际模型 ID |
| | `input_tokens` / `output_tokens` / `total_tokens` | `int` | 来自 `interaction.usage` 的真实 Token 消耗 |
| | `estimated_cost_usd` | `float` | 按模型单价表自动折算的美元估算费用 |

### 3.2 量化评测模型（`backend/pong_sensei/eval_framework.py`）
| Model | 核心字段 | 说明 |
| :--- | :--- | :--- |
| **`TimeInterval`** | `start_sec: float`, `end_sec: float`, `note: str`, `duration` (property) | 评测层通用时间区间 |
| **`GroundTruthDataset`** | `name`, `split ("dev"\|"holdout")`, `source_type`, `source_ref`, `clip_start_sec`, `clip_end_sec`, `rallies: list[TimeInterval]`, `notes`, `created_at` | 冻结的人工黄金标准集（`.gt.json`） |
| **`MatchedPair`** | `gt_index`, `pred_index`, `gt`, `pred`, `tiou`, `start_err_sec`, `end_err_sec` | 1-to-1 命中配对详情 |
| **`EvalReport`** | `f1`, `precision`, `recall`, `strict_f1_07`, `tp`, `fp`, `fn`, `start_mae_sec`, `end_mae_sec`, `dead_time_reduction_pct`, `active_coverage_pct`, `runtime_sec`, `estimated_cost_usd`, `matches`, `false_positives`, `false_negatives` | 单次评测完整成绩单 |

---

## 4. 关键工程决策与消融实验依据 (Design Rationale)

| 决策项 | 最终选择 | 实验证据与原因 |
| :--- | :--- | :--- |
| **大文件处理（≤ 5 GB）** | 360p @ 2fps 轻量代理（~100 MB/h） | 2.4 GB 原片直传触发 Gemini 2 GB `413` 错误；先降帧再缩放 + VideoToolbox 使 3 分钟 60fps 压缩仅需 ~20s（4.9 MB） |
| **消除长片时钟漂移** | 左上角烧录黄色绝对时间码 `T=XXXX.Xs` | 模型直接读取像素时间码，在 24.6 分钟录像后段 `18:00–23:00` 依然零漂移、检出全部 19 个回合（旧版为 0） |
| **窗口长度与帧率** | `75s`（重叠 `10s`）@ `2.0 fps` | 彻底解决 `300s` 长窗输出截断与短发接发漏检问题 |
| **底层视觉模型** | 默认 **`gemini-4-hydrogen`** | 消融对比：`gemini-3.5-flash-lite` 即使配时间码与 75s 短窗，在 `img1634_0_5m` 上 F1 仅 `37.2%`；`gemini-4-hydrogen` 达 `100.0%` |
| **移除本地音频 & OpenCV** | **移除 `scipy` 音频检测与 `OpenCV`** | 消融证明：加入音频吸附与 OpenCV 后，在多台球馆录像上严苛 F1@0.70 从 `95.7%` 跌至 `71.1%`、MAE 从 `0.13s` 恶化至 `0.62s`、耗时慢 2.6 倍 |
| **异常降级策略** | 双重自动回退 | macOS VideoToolbox 失败自动回退 CPU 编码；`yt-dlp` 下载失败自动回退直传 YouTube URL 短窗扫描 |

---

## 5. 接口规格 (CLI & Python API)

### 5.1 CLI 命令
```bash
# 1. 切分本地视频（支持 ≤1h / 5GB，可选起止时间）
pong-sensei segment --video /path/to/match.MOV --start 00:00 --end 05:00 --out-json pred.json

# 2. 切分 YouTube 区间视频
pong-sensei segment --url "https://www.youtube.com/watch?v=Tx8ylwTUj5U" --start 00:00 --end 03:20 --out-json pred.json

# 3. 对照冻结 GT 运行客观评测（输出控制台报告 + history.jsonl + diff.html）
pong-sensei eval --gt eval/datasets/img1634_0_5m.gt.json --run-live --model gemini-4-hydrogen --label run-v1

# 4. 将网页端人工核对好的比赛冻结导出为 Golden GT
pong-sensei export-gt --match-id <match_id> --name <dataset_name> --split holdout --out eval/datasets/<name>.gt.json
```

### 5.2 Python 编程调用
```python
from pong_sensei.hybrid_segmenter import HybridRallySegmenter

segmenter = HybridRallySegmenter(model="gemini-4-hydrogen", proxy_fps=2.0, window_size_sec=75.0)
rallies_with_games, usage = segmenter.segment(
    source_type="upload",  # or "youtube"
    source_ref="/path/to/match.MOV",
    clip_start_sec=0.0,
    clip_end_sec=300.0,
)
intervals = [(w.start_sec, w.end_sec) for _, w in rallies_with_games]
```

---

## 6. 实测基准结果 (v1.0 Verified Benchmarks)

| 基准集 | Split | 视频来源 | F1@0.50 | F1@0.70 | TP / FP / FN | Start / End MAE | 死球剔除率 | 估算费用 |
| :--- | :---: | :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **`img1634_0_5m`** | `dev` | 本地 2.4 GB `.MOV` (`00:00–05:00`) | **100.0%** | **95.7%** | 23 / 0 / 0 | `0.13s` / `0.13s` | **97.9%** | \$0.0384 |
| **`yt_tx8_0_200s`** | `holdout` | YouTube `Tx8ylwTUj5U` (`00:00–03:20`) | **100.0%** | **100.0%** | 18 / 0 / 0 | `0.00s` / `0.03s` | **100.0%** | \$0.0249 |

---

## 7. 数据集扩充与未来新模型选型规范 (Eval Governance)

1. **GT 扩充矩阵**：保持 `Dev`（调优）与 `Holdout`（盲测验收）严格分离，按场景逐步扩充至 6–8 段（涵盖：长片后段、WTT/奥运慢动作回放与切镜、逆光/暗光/多台嘈杂球馆、热身练球与频繁擦网重发）。
2. **模型选型门禁（Accuracy vs \$/hr 帕累托最优）**：
   - 新模型发布后直接用 `--model <new_id>`（跨厂商模型只需替换 `_scan_window` Adapter）在全部 Holdout 集上跑 `pong-sensei eval`；
   - **硬红线过滤**：必须同时满足 `平均 F1@0.50 ≥ 90%`、`最差单集 F1 ≥ 85%`、`平均 MAE ≤ 1.0s`；
   - **成本最优选择**：在全部过线模型中直接选择 **`$/hour` 最低** 的模型上线为默认配置。
