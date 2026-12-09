# Pong-Sensei MVP 产品需求文档 (PRD v0.2)

> **版本**：v0.2（基于 Milestone 0 PoC 实测结论完成的架构迭代稿）  
> **仓库**：`pong-sensei`  
> **定位**：面向进阶业余乒乓球爱好者的「自动去死球 + 极速复盘打标 + AI 战术报告」Web 应用

---

## 0. Milestone 0 实测复盘与 v0.2 核心转向

在 v0.1 PoC（[outputs/test1/report.md](file:///Users/zheyangcen/Repo/pong-sensei/outputs/test1/report.md)）的真实比赛实测中，我们验证了三条关键事实：
1. **有效能力**：视觉模型识别“哪些时间段在打球（去除捡球死球）”非常准确；
2. **物理瓶颈**：乒乓球球速 60–100 km/h，通用 VLM 在 4 fps 下看不清球的落点与擦网，逐分自动判“胜负 / 正反手 / 擦网”准确度不可靠；
3. **商业账本**：逐回合调用 `gemini-4-hydrogen` @ 4 fps 导致 3 分钟单局成本达 **\$0.50**（整晚 League 约 \$10），远超合理成本线（目标：**五局一场 ≤ \$0.20，整晚 5 场 ≤ \$1.00**）。

**v0.2 核心解法（重新划分“机器”与“人”的职责）**：
- **机器干最擅长且极便宜的事**：用 **`gemini-3.5-flash-lite`（1 fps 低清分段粗扫）**自动过滤 60–70% 捡球死球，切出整场比赛的所有有效回合（约 **\$0.005/局**，五局一场仅约 **\$0.025**）；
- **人做 100% 准确的极速真相标注**：在网页端像刷短视频一样自动连播纯回合，2 步/回合（约 3 秒/分，单局 60 秒）完成胜负与快捷原因打标（支持语音备注与自动发球轮推导）；
- **纯确定性统计 + 纯文本 AI 战术报告**：纯 Python 计算单局与整场精确统计，再用 1 次纯文本 `gemini-4-hydrogen` 调用生成证据化战术报告（约 **\$0.005–\$0.01/场**）。
- **最终账本**：五局一场总计约 **\$0.03–\$0.05**，整晚 5 场 League 仅约 **\$0.15–\$0.25**，远低于 \$1.00 红线，且统计数据 **100% 可信**。

---

## 1. 产品愿景与目标用户

### 1.1 目标用户画像
- **核心用户**：进阶业余爱好者 / 俱乐部积分赛（开球网 / USATT 1200–2000 分）选手，通常在 League 夜晚连续对阵 4–5 个对手，每个对手打五局三胜（10–25 分钟录像）。
- **核心刚需**：
  1. **秒看纯回合**：不想花 20 分钟拖动进度条找打球画面，想直接连播去死球后的 5 分钟纯回合；
  2. **低阻力复盘**：打完比赛花 2–3 分钟就能标完一场 5 局球的得失分规律，而不是像专业球探软件那样标半小时；
  3. **可信赖的战术建议**：用自己确认过的 100% 准确数据，生成直指丢分黑洞的复盘报告与失分集锦。

---

## 2. 核心用户流程 (Core User Flow)

```mermaid
flowchart LR
    A["1. 导入整场/单局视频<br/>本地 MP4/MOV 或 YouTube 链接<br/>(含 30 秒最佳机位速查卡)"] --> B["2. 超低价自动切回合<br/>gemini-3.5-flash-lite @ 1fps<br/>分片粗扫去死球 (~$0.025/场)"]
    B --> C["3. 刷短视频式极速打标<br/>纯回合自动连播 + 自动建议局分界<br/>W/L 胜负 + 1 键原因/语音备注"]
    C --> D["4. 复盘工作台 & 失分集锦<br/>单局/整场比分走势 + 统计看板<br/>一键连播纯回合 / 只看失分球"]
    D --> E["5. 证据化 AI 战术报告<br/>gemini-4-hydrogen 纯文本合成<br/>引用 [#回合号] 点击即跳视频"]
```

---

## 3. MVP 核心功能需求 (Functional Requirements)

### 3.1 视频导入与组织粒度 (Match-First Ingestion)
- **组织单位**：以 **一场比赛（Match）** 为核心单位，原生支持一次导入 **10–25 分钟整场多局录像**，同时也完美兼容 **1–10 分钟单局短片**。
- **双入口导入（零本地 FFmpeg / yt-dlp 强依赖）**：
  1. **本地文件上传**：由用户使用手机原生相机（建议 1080p 60fps）拍完后上传 `MP4` / `MOV` / `WebM`，浏览器通过 HTML5 `<video>` 直接按时间戳瞬时 seek 播放；
  2. **YouTube 链接导入**：直接粘贴公开 YouTube 链接并可选填起止区间（如 `05:00`–`22:00`），后端直连 Gemini 读取链接切回合，前端通过 YouTube IFrame Player 按时间戳无缝跳转与跳过死球。
- **极简赛前信息（5 秒完成）**：
  - 比赛标题 / 对手名称（选填，如 `Dec 2 League vs Mike`）；
  - 我的打法 / 对手打法备注（选填，如 `右手横板双反 vs 反手长胶`，用于提升最终战术报告针对性）；
  - 输出语言：`中文` / `English`。
- **拍摄机位指引（上传页内置速查卡）**：
  - 提示三脚架摆在**斜后方 30°–45°、高度 1.5–1.8m**、拍全整张球台、推荐 1080p 60fps、避开逆光窗户。

### 3.2 Stage 1：超低价自动去死球切回合 (Flash-Lite Segmentation)
- **模型与参数**：使用 `gemini-3.5-flash-lite` + `processing={"type": "static", "fps": 1.0}`（默认低分辨率 ~100 tokens/s）。
- **长视频分段防漂移策略**：
  - 当视频时长超过 5 分钟时，后端自动按 **5 分钟窗口（带 15 秒重叠防截断）** 并发调用 `gemini-3.5-flash-lite`，合并去重后得到整场比赛所有候选回合的 `(start_sec, end_sec)` 时间轴；
  - 对连续两个回合之间空档 **> 45 秒** 的位置，自动标记为建议的 **“新的一局开始（Game Divider）”**（对应局间休息/换边）。
- **成本与耗时**：3 分钟单局约 ~\$0.005；15 分钟 5 局整场约 ~\$0.025；处理进度实时反馈给前端。

### 3.3 核心交互：“刷短视频式”极速打标工作台 (60-Second Rapid Tagging)
针对 MVP 最核心的体验瓶颈，打标必须做到**单手/键盘盲操、每分约 3 秒**：
- **纯回合自动连播**：播放器自动在当前回合 `[start_sec - 0.5s, end_sec + 0.5s]` 区间播放并自动跳过所有死球空档；播完后默认暂停（或循环）等待打标，标完即**自动无缝跳入下一回合**。
- **2 步极速标完一分**：
  - **第 1 步（必选）**：按 **`W` / 点「我赢」** 或按 **`L` / 点「我输」**；
    - 只需在每局开始时选一次“谁先发球”（默认我先发，1 键切换），系统按乒乓球规则（每 2 分换发，10-10 平后每 1 分换发）**自动推导每一分的发球方与实时比分**（支持任意回合 1 键手动修正发球方）。
  - **第 2 步（可选，1 键直达并自动下一分）**：根据刚才选的“我赢/我输”，动态弹出最常用的快捷原因胶囊：
    - 当选 **我输 (`L`)** 时：`[1] 吃发球` | `[2] 正手进攻失误` | `[3] 反手进攻失误` | `[4] 防守丢分` | `[5] 发球失误` | `[6] 运气球/其他`
    - 当选 **我赢 (`W`)** 时：`[1] 发球/接发直接得分` | `[2] 正手制胜分` | `[3] 反手制胜分` | `[4] 对手失误` | `[5] 相持得分` | `[6] 运气球/其他`
    - 可按 **`Space`** 跳过第 2 步直接进下一分（支持极速只标胜负）。
- **快捷辅助与纠错**：
  - **语音备注（零成本）**：复杂回合可按住麦克风按钮（或按 `V` 键）口述一句备注（如“反手接对方侧下旋搓高了被爆冲”），通过浏览器原生 Web Speech API 实时转文字写入该回合 `note`；
  - **局分界管理**：按 **`N`** 键在当前回合前插入/取消「第 k 局开始」分界线（自动将小分重置为 `0-0`，记录大比分如 `2-1`）；
  - **增删/微调回合**：按 **`X`** 一键删除误检的练球/捡球片段；支持拖动调整当前回合起止时间、在当前播放位置手动新增漏检回合；支持 **`R`** 重播本回合、**`0.5x`** 慢放切换。

### 3.4 互动复盘工作台与网页内集锦连播 (Review & Highlight Reel)
- **网页内无缝集锦播放（零等待、免导出）**：
  - **纯回合模式**：整场自动跳过所有死球连续观看；
  - **筛选集锦连播**：支持按局（全部 / 第 1 局 / 第 2 局…）、按胜负（**只看我的失分球**）、按原因标签（如“只看吃发球”）筛选并一键连播；
  - 点击报告中的任意回合锚点（如 `[#14]`），播放器立刻跳转并循环播放该回合。
- **单局 & 整场双维度统计看板（纯确定性计算）**：
  - **大比分与各局小分总览**（如 `2 - 3`：`11-8, 9-11, 11-7, 8-11, 9-11`）；
  - **逐分分差走势曲线**（按局切换，直观定位连续丢分崩盘段）；
  - **发球轮 vs 接发轮得分率**；
  - **得失分原因与正反手分布图**（横向柱状/饼图，任意标签修改实时刷新）。

### 3.5 证据化 AI 战术复盘报告 (Text-Only Gemini 4 Synthesis)
- **触发时机**：用户打标完单局或整场后，一键点击「生成 AI 战术报告」（修改标签或补充备注后可随时一键重新生成，单次仅 ~\$0.005–\$0.01）。
- **输入数据**：确定性算出的单局+整场统计 JSON + 每一分的结构化标签 + 用户口述/填写的语音文字备注 + 双方打法上下文。
- **报告结构（支持中英双语）**：
  1. **整场核心结论 (TL;DR)**：点出关键转折局与决定胜负的头号变量；
  2. **Top 3 丢分黑洞**：量化失分占比 + 绑定可点击跳转的证据回合 `[#n]` + 结合用户备注的教练级诊断；
  3. **有效得分武器（优势项）**：指出最稳的发球轮/正反手得分模式；
  4. **下场对阵该对手的战术调整建议**；
  5. **针对性训练处方**（2–3 项具体可落地的多球/单球练习）。

### 3.6 历史记录与双语支持
- **免登录本地持久化**：SQLite 保存所有历史 Match（缩略图/来源、对手、大比分、创建时间、打标进度），表结构预留 `user_id` 便于后续加 OAuth；
- **中英双语 (i18n)**：顶部一键切换 `中文 / EN`，界面文案、快捷标签与 AI 战术报告完整支持双语。

---

## 4. 技术架构与数据模型 (Technical Architecture)

### 4.1 轻量高效率技术栈
- **前端**：Next.js (App Router, React, TypeScript) + Tailwind CSS + Recharts + 键盘快捷键引擎 + 浏览器 Web Speech API（免费语音备注）+ HTML5 `<video>` / YouTube IFrame Player
- **后端**：Python 3.12 + FastAPI + SQLite（SQLModel / SQLAlchemy）+ 异步后台任务（推送 Stage 1 分片切分进度）
- **AI 服务（Google Gemini Interactions API，`google-genai >= 3.5.0`）**：
  - Stage 1 去死球切回合：`gemini-3.5-flash-lite`（1 fps，5 分钟分段防漂移，支持本地文件 Files API 上传与公开 YouTube 链接直传）
  - Stage 3 战术报告合成：`gemini-4-hydrogen`（纯文本输入 + 严格 JSON Schema `response_format` 输出）

### 4.2 核心数据模型 (ER Diagram)

```mermaid
erDiagram
    MATCH {
        string id PK
        string user_id "Nullable, reserved for OAuth"
        string title
        string opponent_name
        string source_type "upload | youtube"
        string source_ref "local path or youtube url"
        float clip_start_sec
        float clip_end_sec
        float duration_sec
        string my_style
        string opponent_style
        string language "zh | en"
        string status "queued | segmenting | ready_to_tag | failed"
        string error_message
        datetime created_at
    }

    RALLY {
        string id PK
        string match_id FK
        int sequence_no
        int game_no "1, 2, 3, 4, 5"
        float start_sec
        float end_sec
        string server "me | opponent"
        boolean server_overridden
        string winner "me | opponent | untagged"
        string tag_code "receive_error | fh_error | bh_error | defense_error | serve_fault | fh_winner | bh_winner | serve_ace | opp_error | rally_win | luck | null"
        string note "Optional voice/text note"
        boolean is_deleted
    }

    TACTICAL_REPORT {
        string id PK
        string match_id FK
        int game_no "Nullable: null means full-match report"
        string language "zh | en"
        json stats_snapshot
        json report_json
        boolean is_stale
        datetime generated_at
    }

    MATCH ||--o{ RALLY : contains
    MATCH ||--o{ TACTICAL_REPORT : has
```

---

## 5. MVP 范围边界 (Out of Scope / v0.2+)

以下功能明确暂不做，以保持 MVP 极快研发节奏与极低运行成本：
- ❌ 逐回合视觉 AI 自动判胜负 / 正反手 / 擦网（已在 Milestone 0 证实性价比与准确度均不达标）
- ❌ 精选单回合高帧率 AI 视觉精诊（“Ask Sensei”单球动作诊断，留待 v0.2 按需加入）
- ❌ 后端调用 FFmpeg 拼接导出纯回合 / 失分集锦 MP4 文件下载（MVP 先用网页内零等待集锦连播，留待 v0.2）
- ❌ 本地音频+CV 算法去死球切回合（留待用户量扩大后替代 \$0.005/局的 Flash-Lite）
- ❌ B站链接直接下载解析（MVP 支持本地 MP4/MOV 与公开 YouTube 链接；B站视频可下载后本地上传）
- ❌ App 内置摄像头录制、账号注册/OAuth、跨场次趋势曲线与球友社区

---

## 6. 成本预算与验收标准 (Unit Economics & DoD)

### 6.1 目标单位成本（实测可控）
| 场景 | Stage 1 切回合 (`gemini-3.5-flash-lite`) | 极速打标 & 语音 | 战术报告 (`gemini-4-hydrogen` 纯文本) | 预估总成本 |
| :--- | :---: | :---: | :---: | :---: |
| 单局（3 分钟） | ~\$0.005 | \$0 | ~\$0.005 | **~\$0.01** |
| 一场五局三胜（15 分钟） | ~\$0.025 | \$0 | ~\$0.010 | **~\$0.035** |
| 一整晚 League（5 场 / 25 局） | ~\$0.125 | \$0 | ~\$0.050 | **~\$0.18**（目标 ≤ \$1.00） |

### 6.2 分阶段实施计划
1. **Phase 1（后端升级与 Flash-Lite 分片切分验证）**：升级现有 `backend/pong_sensei`——切回合换用 `gemini-3.5-flash-lite` + 5 分钟分段防漂移 + 自动局分界检测 + 实际 Token/费用统计日志，并用刚刚同一条视频实测验证成本降到 **< \$0.01**；
2. **Phase 2（FastAPI + SQLite 接口层）**：暴露比赛创建、本地视频上传流式播放、后台切回合任务状态、回合批量/单条极速更新、自动发球轮与统计重算、报告生成 API；
3. **Phase 3（Next.js 刷短视频式极速复盘工作台）**：落地导入页（含机位指南）、双播放器（本地 `<video>` + YouTube IFrame）纯回合无缝连播、键盘/点击 2 步极速打标 + 浏览器语音备注、单局/整场统计看板与证据化战术报告页、中英双语切换。
