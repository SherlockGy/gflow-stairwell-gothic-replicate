# 暗黑楼梯间跨画风视频复刻实战（`gflow-cli` + 本机 `RealESRGAN` 超分）

本项目记录一次完整的 AI 视频跨画风复刻与交付工程：在保留原参考视频 **写实楼梯环境、冷暖光影、低机位运镜、迈步与抬手动作节奏及原 BGM** 的前提下，将原片中的 2D 动漫鲸鱼女仆角色替换为电影级日韩半写实 CG 哥特贵族角色，并输出通过硬指标体检的 1080p 成片。

---

## 一、核心成果与文件边界

| 对比维度 | 最原始参考视频 | 最终交付成品 |
|---|---|---|
| 文件路径 | [assets/source/DeepSeek.mp4](assets/source/DeepSeek.mp4) | [deliverables/gothic_stairwell_1080p_realesrgan_final.mp4](deliverables/gothic_stairwell_1080p_realesrgan_final.mp4) |
| 分辨率 / 帧率 / 时长 | 1080×1880，30 fps，242 帧，8.067 s | 1080×1920，24 fps，196 帧，8.167 s |
| 文件体积 | 1.33 MB | 6.39 MB |
| 角色风格与形态 | 2D 动漫蓝发鲸鱼女仆（短裙、围裙、鲸鱼尾、鳍耳） | 日韩半写实 CG 金发哥特贵族（拖尾黑金酒红礼服、精灵耳、无尾） |
| 编码与播放兼容 | HEVC / AAC 44.1 kHz | H.264 High、`yuv420p`、`bt709`、`+faststart`、最大 GOP 1.0 s |
| 有效云端视频积分 | — | 32 积分（360p 探路 8 积分 + 720p 母带 24 积分；生图走独立额度，本地超分 0 积分） |

### 仓库目录结构与上传策略

- **随仓库上传**：最原始参考视频、原始角色参考图、被选用的衍生参考图与抽帧、终检与排雷图证、每步提示词原样快照、本机超分脚本、最终 1080p 成品视频。
- **通过 `.gitignore` 仅留本地（不上传）**：静音过渡视频、`360p` 试产片、`720p` 中间母带、Flow `1080p` 切块超分母带、392 张中间序列帧 PNG、未入选的废弃候选图。

```text
stairwell-gothic/
├── README.md                                        # 全流程复盘、决策与复现指南（本文）
├── .gitignore                                       # 隔离本地中间视频、序列帧与权重文件
├── assets/
│   ├── source/                                      # 原始素材
│   │   ├── DeepSeek.mp4                             # 最原始参考视频
│   │   ├── 01-人物半身像-v1.png                      # 原始面部与上半身定妆基准
│   │   └── 02-全身三视图-v1.png                      # 原始全身三视图（正面含无脸遮罩）
│   ├── derived/                                     # 被选用的衍生素材
│   │   ├── src_frame-01-f54.png                     # 原视频 1.80s 全身亮相抽帧
│   │   ├── src_frame-03-f174.png                    # 原视频 5.80s 胸上特写抽帧
│   │   ├── char_front_body.png                      # 三视图裁切：正面全身 (0,0,580,941)
│   │   ├── char_side_body.png                       # 三视图裁切：左侧全身 (580,0,500,941)
│   │   ├── ref_scene_full.jpg                       # 选用的全身同场景定妆参考图
│   │   └── ref_scene_close_v2.jpg                   # 选用的胸上特写同场景定妆参考图
│   └── audit/                                       # 终检与 5-6s 排雷图证
│       ├── final_1080p_realesrgan_audit.png         # 最终成品 24 格综合体检联络表
│       ├── cmp_flow1080_124_144.png                 # Flow 1080p 第 128 帧断层实拍对照
│       └── cmp_720raw_124_144.png                   # 720p 原片对应时段平滑实拍对照
├── deliverables/
│   └── gothic_stairwell_1080p_realesrgan_final.mp4  # 最终交付成片
├── prompts/                                         # 每一步的完整提示词快照（含废弃与通过版）
│   ├── 01_scene_full_v0_rejected.txt
│   ├── 01_scene_full_v1_selected.txt
│   ├── 02_scene_close_v1_rejected.txt
│   ├── 02_scene_close_v2_selected.txt
│   ├── 03_video_edit_360p_v1.txt
│   └── 04_video_edit_720p_v1_selected.txt
└── scripts/
    └── upscale_seq_mps.py                           # 可复现的本机 MPS RealESRGAN 超分脚本
```

---

## 二、工具链清单

| 工具 / 组件 | 版本 / 规格 | 承担环节 |
|---|---|---|
| `gflow-cli` | v0.111.0 | 终端驱动 Google Flow：项目管理（`project`）、同场景参考图生图（`image i2i` + `nano-pro`）、视频重绘（`video edit` + `omni-1.2`） |
| `media-tools` (`media.py`) | 本地确定性媒体工具箱 | 视频元信息解析、按秒/帧精确抽帧、图片像素裁切、序列帧完整性校验（`image check-seq`）、音画无损合流（`video mux`）、合规交付编码（`video deliver`）、两版逐帧回归对比（`video diff`）与全片综合体检（`video audit`） |
| `ffmpeg` | 系统 CLI | 剥离原视频音轨生成静音输入（`-c:v copy -an`）、提取原 BGM（`-vn -c:a copy`）、将 720p 母带无损拆为 PNG 序列帧 |
| 本机超分管线 | PyTorch 2.15.0 (Apple MPS FP16) + `spandrel` + `RealESRGAN_x4plus.pth` | 替代 Flow 存在 128 帧切块断层的云端超分，执行全片 196 帧逐帧稳态 4× 超分并 Lanczos 下采样至 1080×1920 |

---

## 三、核心思考与技术路线决策

### 1. 候选路线对比与淘汰依据

本次需求明确将 **环境、运镜、动作节奏** 放在最高优先级（BGM 直接复用）。围绕 `gflow-cli` 的实际能力边界，评估了 4 条路线：

| 候选路线 | 核心机制 | 优点 | 致命短板 / 淘汰原因 | 结论 |
|---|---|---|---|---|
| 路线 1：`video r2v` | 纯参考图 + 文本生视频 | 角色细节可控 | 无像素级运镜与时间轴约束，复刻特定墙后迈出与匀速推镜抽卡成本高 | 淘汰 |
| 路线 2：`image i2i` + 两段 `video i2v` | 先出 3 张关键帧，再首尾帧插值两段视频拼接 | 画风零污染、静态细节稳 | `i2v` 只看静态首尾帧，丢失原片迈步重心转移、推镜加速度与慢眨眼节拍；中间拼接处易出现速度停顿 | 留作退路 |
| 路线 3：灰度深度图视频 → Flow `video edit` | 先把原视频转为深度图，再送入 Flow 参考重绘 | 直观上可去掉 2D 动漫颜色 | 查证 `gflow-cli docs flow-wire-rpcs` 确认 `jIps6` 接口无 ControlNet 深度通道，仅接常规 RGB 视频；转灰度深度图会同步销毁本就写实的楼梯光影和眨眼微表情，却仍保留鲸鱼尾与短裙的 3D 轮廓，得不偿失 | 淘汰 |
| **路线 4（选定）：无声原视频 + 同场景参考图 → `video edit`** | 先用 0 视频积分的 `image i2i` 生成 2 张“新角色已在原楼梯冷暖光里”的定妆参考图，再连同静音原视频送入 Omni 1.2 `video edit` | **逐帧继承原片运镜、动作与节拍**；同场景参考图提前解好了重打光、无鲸鱼尾、左手改扶栏杆的视觉目标，大幅压低 2D 残留；即使失败，这两张图也可直接复用为路线 2 的关键帧，沉没成本为零 | 原视频含版权 BGM 会触发音频拦截；云端 1080p 超分在 128 帧处有切块断层（均在实操中解决） | **采纳** |

### 2. 端到端落地架构

```text
[assets/source/DeepSeek.mp4]
   ├── ffmpeg (-c:v copy -an) ──> DeepSeek_muted.mp4（静音，绕过音频版权拦截）
   ├── ffmpeg (-vn -c:a copy) ──> orig_bgm.m4a（保留原 BGM）
   └── 抽 2 帧：f=54 (1.80s 全身) / f=174 (5.80s 特写)
                │
                ▼
[原始角色图 01 + 裁切 02 正面全身] ──> gflow-cli image i2i (nano-pro, 0 视频积分)
                │                         ├── ref_scene_full.jpg     (全身同场景定妆)
                │                         └── ref_scene_close_v2.jpg (特写同场景定妆)
                ▼
[DeepSeek_muted.mp4 + ref_scene_full + ref_scene_close_v2 + 01半身像]
                │
                ├──> 阶段 A：gflow-cli video edit (omni-1.2, 360p, 8 积分) ──> 验证路线并发现抬手偏高
                ▼
                └──> 阶段 B：gflow-cli video edit (omni-1.2, 720p, 24 积分) ──> 产出 196 帧无断层母带
                                │
                                ├── [实测对比] Flow 1080p 超分在 f=128 (5.33s) 出现 -25% 锐度断层且丢 2 帧 -> 放弃
                                ▼
                     阶段 C：ffmpeg 拆 196 帧 PNG ──> scripts/upscale_seq_mps.py (RealESRGAN_x4plus, 85/15 融合)
                                │
                                ▼
                     阶段 D：media.py image check-seq ──> video deliver --seq-dir (合流 orig_bgm.m4a) ──> video audit
                                │
                                ▼
                     [deliverables/gothic_stairwell_1080p_realesrgan_final.mp4]
```

---

## 四、原始素材排雷与中间关键帧挑选逻辑

### 1. 原始角色资产排雷

原始角色资产库共 4 张设定图，读图排查后只选用了其中 2 张，并做了预处理：

- **选用 [01-人物半身像-v1.png](assets/source/01-人物半身像-v1.png)**：3:4 正面半身像，作为面部五官、淡香槟金长发、月牙尖冠、对称蝙蝠翼发结与酒红内衬立领的核心基准。
- **裁切后选用 [02-全身三视图-v1.png](assets/source/02-全身三视图-v1.png)**：该图正面视角刻意做了**灰底无脸遮罩**（用于角色表防低清脸污染）。直接整图喂给模型会引入无脸异常与三视角拼图干扰，因此先按精确坐标裁出单视角 [char_front_body.png](assets/derived/char_front_body.png)（`0,0,580,941`）与 [char_side_body.png](assets/derived/char_side_body.png)（`580,0,500,941`），仅在生成全身同场景图时与 `01` 联合使用，**不直接喂给视频模型**。
- **排除 `03-服装细节-v1.png`**：服装拆解拼版图塞入视频参考易挤占 `--ref` 槽位并产生浮空衣物。
- **排除 `04-道具细节-v1.png`**：该图包含大型 X 战斧，本片徒手出场，传入会导致模型强行生成武器。

### 2. 中间关键帧是怎么选出来的

将 [DeepSeek.mp4](assets/source/DeepSeek.mp4)（30 fps，8.067 s）按动作与运镜结构拆为三段：

1. **00:00.00 – 00:01.00（墙后半露）**：角色藏在右侧斑驳绿灰墙后，仅露单侧裙边与鞋。此帧几乎无角色身份信息，**不作为 `video edit` 的定妆参考帧**，交给原视频运动场自然驱动即可。
2. **00:01.00 – 00:03.00（全身迈出亮相）**：从 1.80s（`f=54`）与 2.50s（`f=75`）两张候选中对比，最终选中 **[src_frame-01-f54.png](assets/derived/src_frame-01-f54.png)（1.80s）**——该帧从皇冠到双脚高跟鞋完整入画，同时覆盖了左侧墙面暖橙斜光、右侧前景剥落绿灰墙、双侧金属扶手与右后方暖红背光，是全身造型与环境打光信息量最全的一帧。
3. **00:03.00 – 00:08.00（低机位推近胸上特写）**：选中 **[src_frame-03-f174.png](assets/derived/src_frame-03-f174.png)（5.80s）**——镜头已推入最终景别，清晰定义了 3/4 侧身朝左、明显向左歪头、右手轻抬至锁骨下方、左侧背景纯黑、右上方暗墙暖红聚光以及右下角斜向金属扶手。

### 3. 动作适配决策

- 原片女仆左手插在围裙口袋里，目标哥特礼服无围裙也无口袋。强行按原姿势会让手掌穿模进裙摆，因此在 `ref_scene_full.jpg` 与视频提示词中统一改写为 **左手自然搭扶右侧金属扶手并随推镜顺滑下放**，右手抬至锁骨与慢眨眼则按原片保留。

### 4. 同场景参考图的两轮迭代（附排雷）

| 参考图 | 迭代记录 | 触发问题与修正动作 | 选用产物 |
|---|---|---|---|
| **全身同场景图** | v0 失败 → v1 通过 | v0 提示词过长且含 `thigh-high / garter / corset / choker / vampire / young adult / weapons` 等敏感词，触发 `PUBLIC_ERROR_UNSAFE_GENERATION`（exit 5）；精简为中性影视服饰描述后 v1 一次过审且细节对齐 | [ref_scene_full.jpg](assets/derived/ref_scene_full.jpg) |
| **特写同场景图** | v1 废弃 → v2 通过 | v1 错误地把全身图 `ref_scene_full.jpg` 作为第 3 参考传入，导致模型把全景绿墙/左橙墙拉回特写并吸回正面对称站姿；v2 去掉全景图，仅传入 `src_frame-03-f174.png` + `01-人物半身像-v1.png` 并强约束“紧致特写、3/4 侧身、左倾歪头、不出现绿墙”，出 2 选 1 锁中角度与脸型 | [ref_scene_close_v2.jpg](assets/derived/ref_scene_close_v2.jpg) |

| 全身抽帧基准 (`f=54`) | 全身同场景定妆图（已选用） | 特写抽帧基准 (`f=174`) | 特写同场景定妆图 v2（已选用） |
| :---: | :---: | :---: | :---: |
| ![src_full](assets/derived/src_frame-01-f54.png) | ![ref_full](assets/derived/ref_scene_full.jpg) | ![src_close](assets/derived/src_frame-03-f174.png) | ![ref_close](assets/derived/ref_scene_close_v2.jpg) |

---

## 五、中间视频演进与关键排雷实录（中间视频不上传）

以下中间产物保留在本地未随仓库上传，此处完整记录推进思路与问题定位：

### 1. 首次上传拦截与音频版权拦截

- **一次性版权确认窗（`flow-upload-consent-dialog`，exit 27，0 扣费）**：Flow 将本地视频上传版权同意状态存在浏览器 profile 目录而非 Google 账号下，`gflow-cli` 不代点。需用 `--user-data-dir=<profile_dir> --password-store=basic` 启动 Chrome 手动同意一次（注意：强杀 Chrome 会导致 cookie 失效触发 `FlowAppError`，需通过 `gflow-cli auth login --profile <name>` 正常重登恢复）。
- **BGM 版权过滤（`PUBLIC_ERROR_AUDIO_FILTERED`）**：直接传带电子舞曲 BGM 的 `DeepSeek.mp4` 会在生成阶段失败。由于 BGM 本就打算后期本地合流，先用 `ffmpeg -c:v copy -an` 生成无声版 `DeepSeek_muted.mp4` 并在提示词末尾加 `Keep the audio completely silent with no music and no dialogue.`，问题得以解决。

### 2. `360p` 探路版（8 积分）→ `720p` 正式母带（24 积分）

- **360p 试跑目的**：用 8 积分最低成本验证两件事——跨画风是否残留 2D/鲸鱼尾，以及运镜与 BGM 节拍是否严丝合缝。实测环境、墙后迈出、推镜、左手扶栏杆和去尾均达标；仅发现 00:04.0–00:04.5 右手抬起经过下巴偏高、尾段歪头幅度收小。
- **720p 正式版修正**：基于 360p 审片结果，在 [prompts/04_video_edit_720p_v1_selected.txt](prompts/04_video_edit_720p_v1_selected.txt) 中增加三处约束——压低右手停在锁骨下方（`not near the chin`）、歪头保持至特写结束、补充左腿腿环描述。实测 196 帧（720×1280 @ 24 fps，8.167 s）全部修正到位，作为最终母带。

### 3. 第 5–6 秒清晰度突变根因排查与本机超分替代

早期用 `gflow-cli video upscale --scale 1080p`（0 积分）导出并合流编码后，主观审片发现 **第 5–6 秒出现一次明显的“先糊后清”突变**。通过逐帧拉普拉斯锐度方差（Laplacian Variance）与两版回归对比定位根因：

1. **排除本地交付编码**：`media.py video diff` 对比 Flow 1080p 原母带与 `video deliver` 编码版，194 帧检出 **0 个变化帧**（最大均差 2.805）。
2. **锁定主因在 Flow 1080p 超分的 `f=128`（5.33 s）切块边界**：Flow 1080p 超分不仅比 720p 原片少了 2 帧（196 → 194 帧），且在 `f=128` 处锐度骤降约 25%，紧接着在 5.83s–6.17s 恢复并叠加角色睁眼后的锐度抬升，0.8 秒内回弹 +49%，肉眼观感跳变明显。
3. **本机稳态超分替代方案**：绕过 Flow 1080p 超分，直接将无断层的 196 帧 720p 母带无损拆帧，通过 [scripts/upscale_seq_mps.py](scripts/upscale_seq_mps.py) 调用本机 `PyTorch MPS (FP16) + spandrel + RealESRGAN_x4plus.pth` 做分块羽化 4× 超分（`tile=640, overlap=32`），Lanczos 下采样至 1080×1920，并与原帧 Lanczos 缩放结果按 **85% / 15%** 混合（兼顾发丝金线锐度与半写实丝绒肤质，避免高频闪烁）。

#### 5.00 s – 6.25 s 锐度平滑度复测对比

| 时间（帧号） | Flow 1080p 全幅锐度 | Flow 1080p 人脸区锐度比 | 本机 RealESRGAN 1080p 全幅锐度 | 本机版人脸区锐度比 |
|---|---|---|---|---|
| 5.00 s (f=120) | 348.5 | 2.12× | 168.2 | 1.00× |
| 5.17 s (f=124) | 378.7 | 2.24× | 163.6 | 1.00× |
| **5.33 s (f=128)** | **297.4（骤降断层）** | **1.88×（明显变糊）** | **170.3（平稳无降）** | **1.01×（无断层）** |
| 5.58 s (f=134) | 308.2 | 2.00× | 170.5 | 1.05× |
| 5.83 s (f=140) | 375.8 | 2.15× | 178.0 | 1.06× |
| 6.00 s (f=144) | 384.0 | 1.99× | 192.9 | 1.07× |
| 6.17 s (f=148) | 422.1（猛弹 +42%） | 2.12× | 189.2 | 1.06× |

> 指标说明：Laplacian 方差对单像素高频锐化与噪点敏感。Flow 1080p 叠加了较强锐化滤波，因此绝对基线更高，但在 `f=128` 处出现相对前帧约 -21% 的骤降与随后 +42% 的猛弹；本机版由 4× 超分经 Lanczos 抗锯齿下采样并与 15% 原图基底融合，单像素高频噪点更低，曲线单调平稳，实片观感连贯无清晰度跳变。

*排雷图证对照*：[Flow 1080p 边界 6 帧](assets/audit/cmp_flow1080_124_144.png) vs [720p 原片对应 6 帧](assets/audit/cmp_720raw_124_144.png)。

---

## 六、每一步提示词索引与复现命令

全部 6 份提示词原样存放在 `prompts/` 目录：

1. [prompts/01_scene_full_v0_rejected.txt](prompts/01_scene_full_v0_rejected.txt) — 初版全身图提示词（因敏感词触发安全拦截，留档反例）
2. [prompts/01_scene_full_v1_selected.txt](prompts/01_scene_full_v1_selected.txt) — 精简中性版全身图提示词（生成 `ref_scene_full.jpg`）
3. [prompts/02_scene_close_v1_rejected.txt](prompts/02_scene_close_v1_rejected.txt) — 初版特写提示词（混入全身图导致景别和姿势跑偏，留档反例）
4. [prompts/02_scene_close_v2_selected.txt](prompts/02_scene_close_v2_selected.txt) — 修正版特写提示词（生成 `ref_scene_close_v2.jpg`）
5. [prompts/03_video_edit_360p_v1.txt](prompts/03_video_edit_360p_v1.txt) — 360p 探路版 `video edit` 提示词
6. [prompts/04_video_edit_720p_v1_selected.txt](prompts/04_video_edit_720p_v1_selected.txt) — 720p 正式母带 `video edit` 提示词

### 端到端 CLI 复现流程

```bash
# 1. 登录并检查可用积分
gflow-cli auth login
gflow-cli credits user

# 2. 创建共享 Flow 项目（记下返回的 <PROJECT_ID>）
gflow-cli project create --name "stairwell-gothic-replicate" --json

# 3. 剥离原视频音轨、提取原 BGM、抽关键帧与裁切三视图
mkdir -p work/frames_720p work/frames_1080p work/derived
ffmpeg -v error -i assets/source/DeepSeek.mp4 -c:v copy -an work/DeepSeek_muted.mp4
ffmpeg -v error -i assets/source/DeepSeek.mp4 -vn -c:a copy work/orig_bgm.m4a

uv run <media-tools>/scripts/media.py video frames \
  --input assets/source/DeepSeek.mp4 --at 1.8,5.8 --out-dir work/derived --prefix src_frame

uv run <media-tools>/scripts/media.py image crop \
  --input assets/source/02-全身三视图-v1.png --output work/derived/char_front_body.png --box 0,0,580,941

# 4. 生成同场景定妆参考图（提示词正文见 prompts/01 与 prompts/02）
gflow-cli image i2i "<prompts/01_scene_full_v1_selected.txt 正文>" \
  --ref assets/derived/src_frame-01-f54.png \
  --ref assets/source/01-人物半身像-v1.png \
  --ref assets/derived/char_front_body.png \
  --model nano-pro --aspect 9:16 -n 1 --project <PROJECT_ID> --out work/scene_full --json

gflow-cli image i2i "<prompts/02_scene_close_v2_selected.txt 正文>" \
  --ref assets/derived/src_frame-03-f174.png \
  --ref assets/source/01-人物半身像-v1.png \
  --model nano-pro --aspect 9:16 -n 2 --project <PROJECT_ID> --out work/scene_close_v2 --json

# 5. 提交 Omni 1.2 720p 视频重绘（建议先用 --resolution 360p --max-credits 20 低成本探路）
gflow-cli video edit work/DeepSeek_muted.mp4 "<prompts/04_video_edit_720p_v1_selected.txt 正文>" \
  --ref assets/derived/ref_scene_full.jpg \
  --ref assets/derived/ref_scene_close_v2.jpg \
  --ref assets/source/01-人物半身像-v1.png \
  --model omni-1.2 --aspect 9:16 --resolution 720p --max-credits 60 \
  --project <PROJECT_ID> --out-file work/gothic_stairwell_720p_v1.mp4 --json

# 6. 无损拆帧并运行本机 MPS RealESRGAN_x4plus 稳态超分
#    注：若本机已有 ComfyUI 虚拟环境，可直接用其 python 避免重复安装 PyTorch
ffmpeg -v error -i work/gothic_stairwell_720p_v1.mp4 -fps_mode passthrough work/frames_720p/frame_%05d.png
uv run scripts/upscale_seq_mps.py \
  --model /path/to/RealESRGAN_x4plus.pth \
  --in-dir work/frames_720p \
  --out-dir work/frames_1080p \
  --width 1080 --height 1920 --esrgan-weight 0.85

# 7. 序列帧体检、合规编码合流原 BGM 与终检
uv run <media-tools>/scripts/media.py image check-seq \
  --in-dir work/frames_1080p --expected-count 196 --size 1080x1920 --check-black

uv run <media-tools>/scripts/media.py video deliver \
  --seq-dir work/frames_1080p --fps 24 --pattern "frame_%05d.png" \
  --audio work/orig_bgm.m4a \
  --output deliverables/gothic_stairwell_1080p_realesrgan_final.mp4 \
  --preset web-1080p

uv run <media-tools>/scripts/media.py video audit \
  --input deliverables/gothic_stairwell_1080p_realesrgan_final.mp4 \
  --sheet assets/audit/final_1080p_realesrgan_audit.png --roi 0,0,1,1
```

---

## 七、分阶段验收标准与终检结果

### 1. 同场景参考图验收标准（`image i2i`）

- **构图与光影**：视角仰角、楼梯级数、扶手位置、冷暖双侧光分布与抽帧基准对齐，无棚拍灰底残留。
- **角色设定**：面部五官、淡香槟金双马尾、月牙皇冠朝向（月牙位于画面左侧）、对称蝙蝠翼、酒红立领与黑金哥特礼服结构无明显错位。
- **排异项**：零鲸鱼尾、零鳍状耳、零女仆头饰与围裙、零 2D 赛璐璐描边、零战斧武器。

### 2. 中间视频审片验收标准（`360p` / `720p`）

- **三段节奏**：00:00.50 墙后探脚、00:01.00–00:01.50 平滑迈出、00:02.00–00:08.00 连续低机位推近胸上特写。
- **肢体自然度**：左手平稳扶靠右侧金属扶手（无凭空插兜穿模），右手稳停于锁骨下方（不遮挡下巴），特写尾段保持轻歪头与自然慢眨眼。

### 3. 最终成品硬指标验收清单（实测全部达标）

| 验收维度 | 验收标准 | 终检实测值 | 状态 |
|---|---|---|---|
| 序列帧完整性 | 196 帧连续无缺帧、无 0 字节、无损坏 PNG、无全黑帧 | 196/196 校验通过 | 通过 |
| 规格与兼容 | 1080×1920、24 fps、H.264 `yuv420p`、`bt709`、`+faststart` | 1080×1920、24 fps、`yuv420p`、`bt709`、`+faststart` | 通过 |
| 码率与拖动体验 | 无滑窗码率暴涨（< 3.5× 均值），最大 GOP ≤ 1.0 s | 均值 6.06 Mbps / 峰值 6.82 Mbps（1.13×），最大 GOP 1.0 s | 通过 |
| 画面异常 | 死帧 = 0、黑帧 = 0、白闪 = 0 | 死帧 0、黑帧 0、白闪 0 | 通过 |
| 音画同步 | 合流后音画时长差 = 0.000 s | 8.167 s，音画差 0.000 s | 通过 |
| 时域清晰度连续性 | 5.0 s – 6.2 s 无切块骤降断层 | f=128 人脸区锐度比 1.01×，曲线平稳递增 | 通过 |

### 4. 终检联络表与已知微小遗留项

![final_audit](assets/audit/final_1080p_realesrgan_audit.png)

- **服饰微小偏移**：720p 生成母带在 00:02–00:04 中段出现短暂双侧腿环（原设定仅左大腿单侧），属可接受的微小细节偏差。
- **原 BGM 响度提示**：按需求原样复用 [DeepSeek.mp4](assets/source/DeepSeek.mp4) 音轨未做响度改写，终检实测为 -8.69 LUFS / +0.89 dBTP（短视频常见压限母带）；若投放对响度有平台规范要求，可用 `media.py audio normalize` 降至 -16 LUFS 后重新封装。

---

## 【说人话】

- 要在 Google Flow 里把 2D 动漫视频高保真复刻成半写实 CG，**不要走纯图生视频，也不要强喂灰度深度图**；最稳的打法是先用不花视频积分的 `image i2i` 做 2 张“新角色已在原楼梯冷暖光里”的全身+特写参考图，再把**去掉 BGM 的无声原视频**连同参考图一起喂给 Omni 1.2 `video edit`。
- 实操中真正卡住体验的两个坑，一个是原片带 BGM 会触发音频版权拦截（先剥音轨、成片后再合流即可），另一个是 Flow 云端 1080p 超分在正好第 128 帧（5.33 秒）切块变糊（改用本机 `RealESRGAN_x4plus` 逐帧稳态超分直接根治）。
- 整条管线从 360p 低成本探路（8 积分）到 720p 定稿（24 积分）再到本机 1080p 稳态超分和合规封装，每一步都有客观数据和逐帧对照兜底，可直接复用迁移到其他角色资产。
