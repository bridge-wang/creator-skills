# SRT 校准流程与规则

本文档是 bri-video-srt 阶段 B2「校准」的完整执行手册。目标：在会话临时目录产出语义与术语已修正的 `<basename>.draft.srt`。如果有同时间轴的最终媒体，B3 会再用真实音频把它重锚定为媒体目录中唯一交付的 `<basename>.srt`；不要把 Whisper 的句段时间直接当成最终逐句时间。

本文档中 `<SKILL_DIR>` 指 bri-video-srt skill 所在目录（即 SKILL.md 所在的目录）。

## Workflow

1. Confirm the input is a `.srt` file path. 对最终媒体流程，先保存为 `<basename>.draft.srt`；只有用户只提供 SRT、没有可对齐媒体时，才直接保存为 `<basename>.calibrated.srt`。
2. Read `<SKILL_DIR>/references/fixed_terms.tsv` before editing. Treat it as the user-maintained canonical spelling list. Read `<SKILL_DIR>/references/protected_phrases.txt` when boundary repair depends on phrases that must not be split.
3. Run the helper script for a first pass:

```bash
python3 "<SKILL_DIR>/scripts/srt_calibrate.py" auto \
  "/path/to/input.srt" \
  --output "/path/to/input.draft.srt"
```

   The default preserves Whisper cue boundaries. It must not automatically merge or split cues, or proportionally move a boundary merely to satisfy a display-length budget. Make semantic merges only after review with explicit operations. Use `--no-preserve-timing` only after reviewing the audio around every boundary that will move.

4. Review the draft in context. The script is conservative but not a replacement for semantic judgment. Use `preview` to inspect neighboring cues:

```bash
python3 "<SKILL_DIR>/scripts/srt_calibrate.py" preview \
  "/path/to/input.draft.srt" --start 35 --end 50
```

5. Do a language-continuity pass before delivery. `lint` catches timing, length, protected phrases, and known semantic-boundary patterns, but it cannot judge every Chinese phrase. Specifically inspect cues where a modifier, idiom, quantifier phrase, time phrase, or prepositional phrase is split across two subtitles. 粗剪审核与正式字幕都要按下文「引用问题」逐组核对前后问法。正式版视频还必须按下文「正式版首条字幕」检查开头，避免断句把第一条切成没有信息量的短碎片。

6. If the automatic pass misses a semantic merge or bad split, create a small operations JSON and apply it:

```json
{
  "operations": [
    {
      "type": "merge",
      "cue_ids": [38, 39],
      "text": "所以说这三者是环环相扣，逐层递进的"
    },
    {
      "type": "repartition_pair",
      "left_id": 44,
      "left_text": "最后来讲一讲物理AI",
      "right_text": "会给我们老百姓的生活"
    },
    {
      "type": "repartition_span",
      "cue_ids": [25, 26],
      "texts": [
        "并且展示我用手机",
        "同时连接一台MacBook笔记本",
        "和一台Mac mini主机的效果"
      ],
      "boundary_ms_list": [51800, 53966]
    }
  ]
}
```

```bash
python3 "<SKILL_DIR>/scripts/srt_calibrate.py" apply \
  "/path/to/input.draft.srt" "/path/to/ops.json" \
  --output "/path/to/input.draft.srt"
```

7. 对有最终媒体的流程，随后运行 `scripts/srt_audio_reanchor.py <media> <temp>/<basename>.draft.srt <media-dir>/<basename>.srt`，再对最终 `.srt` 执行 `lint`；只有 SRT 输入才直接对校准文件执行 `lint`：

```bash
python3 "<SKILL_DIR>/scripts/srt_calibrate.py" lint \
  "/path/to/input.calibrated.srt"
```

8. 错题回收（错题集闭环，收尾前必做，不可省略）：本轮校准中如果亲手改过某个识别错误，但它当时不在 `fixed_terms.tsv`（术语/别名）或 `protected_phrases.txt`（不可拆分短语）里，视为发现新错例。收尾前必须把它写回对应文件（`fixed_terms.tsv` 格式见文件头注释；是否需要 `contextual` 语境限定参考已有条目），然后重跑一次 `lint`，确认新条目已被 `find_unresolved_aliases` 之类的检查覆盖。只在正文里手动改一次、不写回词表，视为本步骤未完成。这两个文件是本 skill 唯一的错题集：下次同样的错例会被自动拦下，不必再靠人工记忆。

Return the output path and briefly mention important categories of edits. Do not paste the full subtitle unless the user asks.

## Calibration Rules

Correct obvious recognition errors only when the surrounding context supports the change. Preserve the speaker's argument, order, rhythm, and verbal style.

Fixed spellings:
- Use canonical spellings from `references/fixed_terms.tsv`, such as `ChatGPT`, `Claude`, `harness engineering`, and `孙宇晨`.
- Apply `always` rules directly when the alias is clearly the same term.
- Apply `contextual` rules only when the surrounding cues make the meaning clear. For example, change `cloud` to `Claude` in an LLM/model/Anthropic/code-assistant context, but leave it alone when the speaker means cloud computing or the cloud.
- If a name is ambiguous and not in the fixed list, prefer leaving it unchanged and mention the uncertainty.
- 词表会持续增长：转录里出现新的专名/术语误识别时，不是"这次顺手改对就行"，而是必须按 Workflow 第 8 步写回 `fixed_terms.tsv`（格式见文件头注释），下次自动生效。

Timing integrity:
- If a manual edit only corrects words inside a cue, `replace_text` is safe.
- If a manual edit moves any word across a cue boundary, changes two cues into three cues, three cues into two cues, or otherwise changes segmentation across adjacent cues, do not use isolated `replace_text` operations. Use `repartition_pair`, `split`, or `repartition_span` over the entire affected contiguous time span so the new cue starts and ends are recalculated together.
- Preserve the combined start time of the first affected cue and the combined end time of the last affected cue. Prefer an audible pause or a user-provided reference for internal boundaries. Proportional text weights are only a provisional fallback; when final media exists, the mandatory audio re-anchor pass will repair boundaries that fall in verified silence, but it cannot promise word-level timing in continuous speech.
- After any segmentation edit, run `preview` on the affected range and compare against the original neighboring cues. Watch specifically for words that were moved before or after an existing timestamp boundary; those words require the boundary to move with them.
- Manual `boundary_ms` and `boundary_ms_list` values must be strictly inside the affected cue span and in increasing order. If they fall outside that span, re-check cue ids before applying.

Merging:
- Merge adjacent short cues when they form one continuous idea, especially when the first cue lacks sentence-ending punctuation and the next cue is a short continuation.
- Do not leave a bare conjunction or discourse connector as its own subtitle, such as `但`、`而`、`所以`、`然后`; merge it into the following semantic unit when timing allows.
- When the second cue is a directional/result complement or completes an unfinished object phrase, merge without inserting punctuation. Examples of this abstract pattern include `从...` followed by `搬到...`, or an action phrase followed by its result complement.
- Use `，` only for a natural mid-sentence pause. Use stronger punctuation only when the sentence boundary is explicit.
- Keep merged cue durations from the first cue start to the last cue end.

Language continuity:
- Preserve complete semantic chunks even when each half is individually readable. Examples: `包括我在内` must not become `包括我` / `在内...`; `一年时间内` must not become `一年` / `时间内...`.
- For inclusive modifier phrases like `包括我在内很多人...`, prefer splitting before the whole modifier if length allows: `但它还是引发了` / `包括我在内很多人的共鸣`.
- For time-span phrases, keep the preposition + duration + suffix together when possible: `如果你想在一年时间内` / `成长为一名AI博主`.
- Treat `在...内`、`从...开始`、`把...变成`、`给...带来`、`包括...在内` as boundary-sensitive patterns. If the existing boundary cuts through the pattern, use `repartition_pair` or `repartition_span`, not isolated `replace_text`.
- A coordinator like `和`、`与`、`跟`、`及` should not start a subtitle when doing so orphans the first conjunct on the previous cue. Patterns like `X和Y的Z`、`X和Y一起做W` describe one joint subject and must stay in a single cue. Example: `这种人` / `和AI协作的技巧` is wrong because `这种` modifies the whole `人和AI协作的技巧`; the correct split is `这种` / `人和AI协作的技巧`, or merge if length allows. When you see a cue starting with `和/与/跟/及` + 名词, check the previous cue's tail — if it ends with a bare noun that is the matched first conjunct, repartition so the coordinator stays with both conjuncts.
- Do not let display-length splitting create dangling fragments such as `包括我`、`在内`、`一年`、`时间内`、`在一年`. If a split produces one, merge to recover the phrase, then split again at the nearest complete semantic boundary.

Repartitioning:
- Repair splits that break a lexical unit, product name, person name, or semantic phrase, such as `物` / `理AI`.
- Repair splits that place a result/completion phrase on the wrong side of a boundary. Prefer keeping the action and its immediate result together, then split before the next contrasted topic or subject if the combined subtitle is too long.
- Preserve the original combined time span for the affected cues.
- Place the new boundary proportionally by text weight unless the user provides an exact timestamp. The helper script does this for `repartition_pair` and `split` operations.

Cue-boundary punctuation:

- 粗剪审核字幕和精剪正式字幕都不使用中文或英文问号。保留疑问句原话和语气词，句末不补句号。句中连续提问需要分隔时按语义断句。自动校准和手动改稿后都要检查，任何位置残留问号都不能交付。
- Never leave a cue ending in a dangling connector such as `、`、`，`、`；`. A trailing `、` usually means a coordinate pair (`X、Y`) got cut exactly at the comma. Either drop the trailing punctuation (the cue break itself already signals the pause), or better, move the whole `、`-joined pair into the same cue if the display-length budget allows, and choose a different split point instead (e.g. before the shared modifier, not between the two coordinated items).
- The `split`/`repartition_pair`/`repartition_span` operations automatically strip a dangling leading/trailing `、，,；;：:` from the pieces you provide, and `lint` flags any surviving one — but prefer picking a split point that avoids the problem in the first place rather than relying on the strip.

### 引用问题

- 先连读上下文，分清谁在问、哪几句是被引用的原话。把一个问题当成例子、转述具体问法或比较几种问法时，每个完整问题各用一对「」。同组前后全部核对，即使相隔多条字幕也要统一。说话人直接向观众发问或自问自答时，不因有疑问词就加引号。
- 提示语、连接不同问题的“还是”和“这种……问题”等说明放在引号外。一个问题内部的备选项和连接词都放在同一对引号内。问题跨条时，只在第一条的引文起点加「，最后一条的引文末尾加」。中间不重复开合，不让引号单独落在上一条末尾或下一条开头。两侧引号各计 1 字，超长就按语义分条，不省引号，不加问号。
- 例如，以下每行是一条字幕。前后各引用一个问题，第二问包含两种可能。

```text
你问出的是
「该不该日更」
这种表象问题
还是「我现在的最大瓶颈
是更新频率
还是我缺乏
值得表达的东西」
这种底层问题
```

- 交付前把同组问题连起来读一遍，逐项确认引文完整、位置对称。若引用了两次问 AI 的原话，两次都标。脚本检查跨条配对和有明确分类词的并列问法，其他语境由全文复核判断。

Display length:
- 粗剪审核字幕和正式字幕每条只显示一行，**每行最多 11 个字**，首条也一样。按 `display_length` 计数，空白不计，汉字、标点、字母、数字各计 1 个字符。`--max-chars` 只能调低上限。
- 合并后超长时，在完整语义边界重新分条并核对时间。受保护短语本身超过上限时，保留原文并标记复核，解决前不得交付。不要截字或删词凑长度。
- Prefer split points at existing soft punctuation, before contrast/progression connectors such as `才`、`以及`、`然后`、`但是`, and before a new topic/subject introduced after a result phrase. Avoid splitting inside product names, fixed terms, person names, or protected phrases.
- When the best text-length split would cut through a protected phrase such as `Mac mini`, move the split to before or after the whole phrase, even if that produces a less visually balanced pair.
- For parallel noun phrases with the same repeated head word and no punctuation between them, insert `、` rather than leaving the two items glued together. This applies to list-like phrases such as `A无人机B无人机` without being tied to that exact noun.

### 正式版首条字幕

- 正式版视频的第一条字幕必须优先承载原话中能吸引观众继续看的有效信息，例如明确的主题、冲突、结果、收益或问题。断句时尽可能保住完整的开头信息，避免首条只剩引导词、空泛铺垫或过短而没有信息量的碎片；必要时与后续相邻原话合并或重新分段，并按 Timing integrity 同步调整字幕边界，保持锁定的视频时间轴与原话顺序。
- 在 11 字以内保留尽可能完整的开头信息。放不下时按语义分条，不设最低字数，不改写或补造原话。

### Quality bar

- Keep cue order monotonic and non-overlapping.
- Avoid over-polishing. This is subtitle calibration, not article rewriting.
- Prefer local edits around the broken cues instead of large rewrites.
- For long files, inspect representative changed ranges and run `lint`; do not rely on visual intuition alone. `lint` should fail when any cue exceeds its applicable display-length budget.

## Operation Types

Use operations for precise post-pass fixes:

- `replace_text`: `{ "type": "replace_text", "cue_id": 12, "text": "..." }`
- `merge`: `{ "type": "merge", "cue_ids": [38, 39], "text": "..." }`
- `repartition_pair`: `{ "type": "repartition_pair", "left_id": 44, "left_text": "...", "right_text": "..." }`
- `split`: `{ "type": "split", "cue_id": 9, "texts": ["第一段", "第二段"] }`
- `repartition_span`: `{ "type": "repartition_span", "cue_ids": [25, 26], "texts": ["第一段", "第二段", "第三段"] }`

For `repartition_pair` and `split`, optional `boundary_ms` or `boundary_ms_list` can override proportional timing.
For `repartition_span`, optional `boundary_ms_list` can override proportional timing; it must contain one fewer boundary than the number of output texts.
