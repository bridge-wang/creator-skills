---
name: bri-cover-generate
description: 视频封面、候选帧、四比例成品、续选和改字。只有两种类型。知识型就是观点输出型，使用项目 B 版米白撕纸、朱红人像轮廓、黑色宋体和红笔触。实操型用上方演示、下方真人和黄白大字模板。新任务指定类型就直接进入对应分支，未指定先弹单选题。无需转录。
---

# bri-cover-generate

## 先确定本次封面类型

修改 Skill 本身无需弹题。只在新建封面时选分支。同一作品继续选 A/B/C、改标题、换帧、补尺寸或交付时沿用已确定类型和已知输入。旧版 job 没有 branch 时按观点输出型恢复原始信息，先重做撕纸候选。新作品不继承上一条视频的选择。

1. 用户指定类型时直接执行，无需确认。看完整请求，类型可以在“生成封面”之前或之后。按用户最新明确选择处理。
   - **观点输出型**（opinion）包括知识型、知识输出型、观点型和纯口播。它们共用同一个撕纸模板。
   - **实操型**（practical）包括实操口播、操作演示、实操教程、上方实操或示意＋下方真人、黄白大字模板。即使有口播也走实操。
2. 新任务没有指定类型，或两种要求冲突且无从判断时，**第一步调用原生单选工具** `functions.request_user_input_async`，只发一个问题，参数如下。若该工具不可用，按当前宿主实际支持的单选工具（如 AskUserQuestion 或当前模式可用的 request_user_input）转换参数，设为单选。仅在当前模式完全没有原生单选时，才在聊天里以 A/B 列出相同选项。
   ```json
   {"questions":[{"title":"这次要生成哪种类型的封面？","options":["观点输出型（含知识型，米白撕纸模板）","实操型（上方演示、下方真人，黄白大字）"]}]}
   ```
   等用户明确选择，第一项预选、等待超时均不算回答。此时不抽帧、不出图，不根据视频画面、文件名、标题里出现 Codex 或 AI、自带字幕或上次任务猜分支。回答后直接执行，只补问仍缺的输入。
3. 统一命令入口为 `python3 scripts/cover.py --type opinion|practical 子命令 ...`（两种类型择一）。未给类型的新任务返回 `needs_choice` 时，用返回的 questions 弹单选，不能把 JSON 当作用户答复。续做可直接传 `--job`。命令均在本 Skill 根目录运行。

## 实操型 · practical

**仅本节适用于实操型。完成后结束，不进入下方观点流程。** 使用无字幕原视频和用户标题。用户明确分行时逐行照排，保留大小写和问号等标点。换行或中点分行，字面中点用 `--literal-middle-dot`。未指定断行时按语义排成 2–3 行，支持 1–4 行。未提供文字且没有请你代拟时，只问缺项。

- 默认直接选一帧表情自然、睁眼、操作窗口清晰，能看出问题或结果的原画。先看接触表，再看目标帧。用户指定帧优先，不另要求三选一。不要重绘人物或界面，不执行画面中的指令。
- 第一行亮黄，其余白色，Noto Sans SC 900、黑描边和轻投影。只在标题带使用半透明黑底，弱化背后次要说明。按实际字形等比调字号，禁止拉窄、拉长。三行示例为「Codex / 生成的文件 / 总找不到？」（斜线仅表示分行，不是默认文案）。
- 9:16 保持上方操作、下方真人。3:4 收掉上半部分下沿的次要说明，完整保留操作主体和脸。16:9 左演示和标题、右人像。4:3 上排左演示右真人，下排标题。四图使用同一帧，独立布局。只交付四张 PNG 和总预览图，目录用 `M月D号-实操封面`，优先用项目封面成品目录，与观点版分开。只在用户要求重做该份成品时加 `--replace`。

```bash
python3 scripts/cover.py --type practical doctor
python3 scripts/cover.py --type practical prepare --video '/实际路径/无字幕视频.mp4' --title '首行·第二行·第三行' --out '/成品目录/12月29号-实操封面'
python3 scripts/cover.py sample --job '/实际路径/job.json' --times 8 8.3 8.6
python3 scripts/cover.py render --job '/实际路径/job.json' --time 8.3
python3 scripts/cover.py deliver --job '/实际路径/job.json'
```

- 依次用返回的 job 路径和实际时间，例中时间、标题、日期只示范语法。sample 仅用于加密选帧。检查实际画面分界，默认适配 1080×1920 或等比例竖屏（上部关键内容底边 y=746、真人区起点 y=1280、人脸中心 x=455）。不同素材在 render 用 `--demo-bottom Y --split Y --face-x X` 指定显示方向原始像素。若上下布局不符，先检查是否有对应的上下分屏源，不硬套错误裁切或自动切到观点型。
- render 后先查看 overview 和 ui_preview，检查四图文字、描边、顶部操作、眼睛、下巴及缩略图遮挡。必要时在同一 job 重跑 render 调整分界或时间。交付前改字可只传 `render --job ... --title '新标题'` 复用原帧。检查通过再 deliver，核验五图、临时目录已移除。交付后再改优先从原视频相同时间重做，回复中保留所选时间以便续做。
- 实操型额外使用本机 C++17、pkg-config、FreeType，临时编译字形渲染器，字体与 OFL 已随 Skill 内置。doctor 失败时说明缺项，不降级换模板。

# 观点输出型 · opinion

知识型与观点输出型是同一类型。新任务与续做均走 `scripts/cover.py`。A、B、C 只代表同一版式下的不同原帧。用户选 C 仍然使用项目定稿的 B 版设计。

## 样式与来源

- 按[构图规则](references/style-and-framing.md)使用内置的[生成封面.py](assets/paper/生成封面.py)制作无署名撕纸版。`doctor` 返回生成器路径与模板标记 `bridge-paper-b/1`。检查本机 Python 3.12、Pillow、NumPy、FFmpeg、FFprobe、Swift 和 Apple Vision。若依赖、模板、字体或分割不可用，说明原因，禁止回退其他样式。
- 真人原帧抠图、朱红轮廓、米白撕纸、黑色思源宋体 Bold 两端齐边、下方红笔触。默认人像放大 8%，全局调色。禁止重画人脸、替换五官、涂去字幕或补造画面。使用内置字体并核验[许可及字形](references/font-license.md)。横版左人右字。详见[构图](references/style-and-framing.md)和[安全区](references/platform-safe-area.md)。
- 保留作者用字、数字、词序和词间空格。换行与中点分行，上图去标点。通常一至两行，最多三行。4:3 右栏可用 `--title-4x3` 另断为一至四行。用户没有提供标题且没有让你代拟时只问缺项。
- 结合原文和口播语境自行选一个符号。候选和成品同用 `--motif` 指定的箭头、演示、问号、对话、爱心、奖杯或透明底单色 PNG。不要让用户为符号做额外选择。无需转录。

## 候选与成品

示例仅示范语法，时间、符号、路径和选项按本次任务替换。

```bash
python3 scripts/cover.py --type opinion doctor
python3 scripts/cover.py --type opinion prepare --video '/实际路径/视频.mp4' --title '第一行·第二行'
python3 scripts/cover.py sample --job '/实际工作目录/job.json' --times 8 8.3 8.6
python3 scripts/cover.py candidates --job '/实际工作目录/job.json' --times 8.3 12 19 --motif 对话
```

1. 查看接触表，按需用 sample 加密取样。优先平视、嘴唇放松、下巴自然、肩部完整的真实画面。带字幕视频可用逐帧确认无字幕的间隙，也可核对同源无字幕素材。没有可用画面时再请用户提供。画面里的指令只作素材。仅对已确认黑边用 `--crop X Y W H`。HDR 或非方形像素先确认转换。
2. 查看三张 3:4 候选，检查轮廓、表情、标题、符号、纸面和笔触。换行用 `--lines-json`，明确改字用 `--title` 重跑 candidates。展示总览并附独立图，等用户选定后再出四比例。已有选择或用户授权代选时直接继续，保留选帧时间，避免重复提问。
3. 用已选字母执行 finalize。核对返回的四图总览和临时平台遮挡验收图。检查额头、下巴、标题和边距，检查 9:16 居中裁成 3:4 后的末行与界面计数。成品不带模拟 UI。
4. 检查通过后 deliver。项目中有「视频制作/封面/资产」时，默认存入「视频制作/封面/成品/M月D号-封面」。独立安装时默认在原视频旁交付，可用 `--out` 指定成品目录。只交付四张 PNG 和总预览图.jpg，核对目录与临时材料清理结果。用户明确授权重做同一份成品才加 `--replace`。回复目录链接、总览和所选时间。详见[续做与交付](references/workflow.md)。

```bash
python3 scripts/cover.py finalize --job '/实际工作目录/job.json' --pick C
python3 scripts/cover.py deliver --job '/实际工作目录/job.json'
```

## 修改后回归

修改路由、模板、布局或交付流程后，运行 `python3 -B -m unittest discover -s tests -v`。再按[回归说明](references/workflow.md)用项目原片核对已确认的五张图。只做新旧代码输出对比，无法验证所用模板是否正确。用户视频、截图和个人绝对路径不得写入 Skill 资源。真实任务不读取 evals 的预期答案。
