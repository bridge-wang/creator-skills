#!/usr/bin/env python3
import importlib.util
import sys
import json
import subprocess
import tempfile
import unittest
from pathlib import Path


SCRIPT = Path(__file__).parents[1] / "scripts" / "srt_calibrate.py"
FIXED_TERMS = Path(__file__).parents[1] / "references" / "fixed_terms.tsv"
PROTECTED_PHRASES = Path(__file__).parents[1] / "references" / "protected_phrases.txt"
SPEC = importlib.util.spec_from_file_location("srt_calibrate", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
# srt_calibrate.py uses `from __future__ import annotations`, so its
# dataclasses resolve annotations via sys.modules[cls.__module__] at
# decoration time; the module must be registered before exec_module runs.
sys.modules[SPEC.name] = MODULE
SPEC.loader.exec_module(MODULE)


def make_rules(rows):
    rules = []
    for canonical, aliases, mode, context_regex in rows:
        rules.append(MODULE.Rule(canonical, aliases, mode, context_regex, ""))
    return rules


class QuestionMarkTests(unittest.TestCase):
    def test_auto_and_apply_strip_marks_without_changing_timing(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "input.srt"
            output = Path(tmp) / "output.srt"
            ops = Path(tmp) / "ops.json"
            timing = "1\n00:00:00,100 --> 00:00:02,400\n"
            path.write_text(timing + "怎么做？？试试?！\n", encoding="utf-8")
            ops.write_text(json.dumps([dict(type="replace_text", cue_id=1,
                                           text="你说「可以吗？」?")]), encoding="utf-8")
            for command, expected in [(["auto", path], "怎么做试试！"),
                                      (["apply", path, ops], "你说「可以吗」")]:
                subprocess.run([sys.executable, SCRIPT, *command, "--output", output],
                               capture_output=True, check=True)
                self.assertEqual(output.read_text(encoding="utf-8"), timing + expected + "\n")

    def test_lint_detects_both_forms_in_unmodified_input(self):
        for text in ["为什么？", "Why? Now", "你说「可以吗？」"]:
            warnings = MODULE.lint_cues([MODULE.Cue(1, 0, 2000, text)])
            self.assertTrue(any("问号" in message for message in warnings))
        self.assertEqual(MODULE.lint_cues([MODULE.Cue(1, 0, 2000, "可以吗，试试！")]), [])

    def test_marks_alone_require_review_instead_of_empty_subtitle(self):
        with self.assertRaisesRegex(ValueError, "字幕为空"):
            MODULE.remove_question_marks([MODULE.Cue(1, 0, 1000, "？?")])


class QuestionQuoteTests(unittest.TestCase):
    @staticmethod
    def check_lines(*lines):
        return MODULE.lint_cues([
            MODULE.Cue(i + 1, i * 2000, (i + 1) * 2000, line)
            for i, line in enumerate(lines)
        ])

    def test_one_pair_per_quoted_question_across_cues(self):
        lines = [
            "你问出的是", "「该不该日更」", "这种表象问题",
            "还是「我现在的最大瓶颈", "是更新频率", "还是我缺乏",
            "值得表达的东西」", "这种底层问题",
        ]
        self.assertEqual(self.check_lines(*lines), [])
        lines[3] = lines[3].replace("「", "")
        lines[6] = lines[6].replace("」", "")
        warnings = self.check_lines(*lines)
        self.assertEqual(len(warnings), 1)
        self.assertIn("cue 4: 并列引用", warnings[0])

    def test_incomplete_or_repeated_pairs_do_not_pass(self):
        for second in ["「问谁」还是怎么问", "「问谁」还是「怎么问」", "问谁还是怎么问"]:
            warnings = self.check_lines("你问的是「去哪」", "这种小问题", "还是" + second, "这种大问题")
            self.assertTrue(any("并列引用" in w for w in warnings))

    def test_detects_first_missing_and_unmatched_marks(self):
        warnings = self.check_lines("你问的是去哪", "这种小问题", "还是「怎么做」", "这种大问题")
        self.assertIn("cue 1: 并列引用", warnings[0])
        for lines in [("「去哪", "怎么走"), ("去哪」",), ("「去哪", "「怎么走」"),
                      ("我问「", "怎么走」"), ("「怎么走", "」更合适")]:
            self.assertTrue(self.check_lines(*lines))

    def test_direct_questions_and_other_quotes(self):
        self.assertEqual(self.check_lines("你想去哪", "今天还是明天", "我说「明天」"), [])
        self.assertEqual(self.check_lines("我问 AI", "「为什么要日更」", "我又问 AI", "「为什么不日更」"), [])

    def test_auto_split_keeps_marks_with_their_text(self):
        for text in ["我问的问题是「去哪旅游」", "「今天到底要不要出去玩」这个问题"]:
            pieces = MODULE.split_text_to_display_limit(text, 11)
            self.assertEqual("".join(pieces), text)
            self.assertEqual(self.check_lines(*pieces), [])


class UnresolvedAliasTests(unittest.TestCase):
    """Regression coverage for the 2026-08-14 incident: a final SRT was
    delivered straight from raw whisper output, skipping term calibration
    entirely, and lint had no way to detect that."""

    def test_flags_an_always_rule_alias_left_uncalibrated(self):
        rules = make_rules([("Claude", ["Cloud"], "always", "")])
        cues = [MODULE.Cue(1, 0, 1000, "旗舰模型Cloud表现很好")]
        hits = MODULE.find_unresolved_aliases(cues, rules)
        self.assertEqual(hits, [(1, "Cloud", "Claude")])

    def test_flags_a_contextual_rule_alias_when_context_matches(self):
        rules = make_rules([("Claude", ["Cloud"], "contextual", "模型|AI")])
        cues = [MODULE.Cue(1, 0, 1000, "旗舰模型Cloud表现很好")]
        hits = MODULE.find_unresolved_aliases(cues, rules)
        self.assertEqual(hits, [(1, "Cloud", "Claude")])

    def test_does_not_flag_contextual_alias_without_matching_context(self):
        rules = make_rules([("Claude", ["Cloud"], "contextual", "模型|AI")])
        cues = [MODULE.Cue(1, 0, 1000, "今天天气不错，白云朵朵")]
        hits = MODULE.find_unresolved_aliases(cues, rules)
        self.assertEqual(hits, [])

    def test_does_not_false_positive_on_already_correct_case_insensitive_canonical(self):
        # canonical "AI" vs alias "ai": case-insensitive matching must not
        # treat the already-correct capitalized form as unresolved.
        rules = make_rules([("AI", ["ai"], "always", "")])
        cues = [MODULE.Cue(1, 0, 1000, "这是一个AI工具")]
        hits = MODULE.find_unresolved_aliases(cues, rules)
        self.assertEqual(hits, [])

    def test_still_flags_the_actual_lowercase_alias(self):
        rules = make_rules([("AI", ["ai"], "always", "")])
        cues = [MODULE.Cue(1, 0, 1000, "这是一个ai工具")]
        hits = MODULE.find_unresolved_aliases(cues, rules)
        self.assertEqual(hits, [(1, "ai", "AI")])

    def test_lint_cues_surfaces_unresolved_alias_warning(self):
        rules = make_rules([("Claude", ["Cloud"], "always", "")])
        cues = [MODULE.Cue(1, 0, 2000, "旗舰模型Cloud表现很好")]
        warnings = MODULE.lint_cues(cues, rules=rules)
        self.assertTrue(any("unresolved alias" in w for w in warnings))

    def test_lint_cues_clean_after_calibration(self):
        rules = make_rules([("Claude", ["Cloud"], "always", "")])
        cues = [MODULE.Cue(1, 0, 2000, "模型Claude很好")]
        warnings = MODULE.lint_cues(cues, rules=rules)
        self.assertEqual(warnings, [])


class DanglingConnectorTests(unittest.TestCase):
    """Regression coverage for cues left ending in a bare 、/，/； after a
    manual split boundary was chosen right at the connector."""

    def test_lint_flags_a_cue_ending_in_a_dangling_pause_mark(self):
        cues = [
            MODULE.Cue(1, 0, 1000, "我脑海中的思路、"),
            MODULE.Cue(2, 1000, 2000, "想法说清楚"),
        ]
        warnings = MODULE.lint_cues(cues)
        self.assertTrue(any("dangling connector" in w for w in warnings))

    def test_split_operation_strips_dangling_connector_automatically(self):
        cues = [MODULE.Cue(1, 0, 4000, "我脑海中的思路、想法说清楚")]
        ops = [
            {
                "type": "split",
                "cue_id": 1,
                "texts": ["我脑海中的思路、", "想法说清楚"],
            }
        ]
        result = MODULE.apply_operations(cues, ops)
        self.assertEqual(result[0].text, "我脑海中的思路")
        self.assertEqual(MODULE.lint_cues(result), [])

    def test_repartition_pair_strips_dangling_connector_automatically(self):
        cues = [
            MODULE.Cue(1, 0, 2000, "所以这节课我想借助这样一个场景、"),
            MODULE.Cue(2, 2000, 3000, "一个demo"),
        ]
        ops = [
            {
                "type": "repartition_pair",
                "left_id": 1,
                "right_id": 2,
                "left_text": "所以这节课我想借助这样一个场景、",
                "right_text": "一个demo",
            }
        ]
        result = MODULE.apply_operations(cues, ops)
        self.assertFalse(result[0].text.endswith("、"))


class DisplayLimitTests(unittest.TestCase):
    def test_first_and_later_cues_have_the_same_limit(self):
        cues = [MODULE.Cue(7, 0, 3000, "字" * 11), MODULE.Cue(8, 3000, 6000, "AI 2026，测试字幕")]
        self.assertEqual(MODULE.lint_cues(cues), [])
        for cue in cues:
            cue.text += "字"
        expected = ["cue 1: over display length (12>11)", "cue 2: over display length (12>11)"]
        self.assertEqual(MODULE.lint_cues(cues), expected)
        self.assertEqual(MODULE.lint_cues(cues, max_chars=19), expected)

    def test_cli_rejects_overrides_above_limit(self):
        for command in [["auto", "in.srt"], ["apply", "in.srt", "ops.json"], ["lint", "in.srt"]]:
            result = subprocess.run([sys.executable, SCRIPT, *command, "--max-chars", "12"],
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode, 2)
            self.assertIn("--max-chars", result.stderr)

    def test_automatic_split_preserves_text_and_total_time(self):
        cue = MODULE.Cue(1, 100, 4000, "今天我们一起来看这个例子")
        parts, splits = MODULE.split_long_cues([cue], MODULE.DEFAULT_MAX_DISPLAY_CHARS)
        self.assertEqual(splits, 1)
        self.assertEqual("".join(c.text for c in parts), cue.text)
        self.assertEqual((parts[0].start_ms, parts[-1].end_ms), (100, 4000))
        self.assertEqual(parts[0].end_ms, parts[1].start_ms)
        self.assertEqual(MODULE.lint_cues(parts), [])

    def test_short_prefix_before_protected_name(self):
        parts = MODULE.split_text_to_display_limit("我用Claude Code写代码", 11, ["Claude Code"])
        self.assertEqual(parts, ["我用", "Claude Code", "写代码"])

    def test_indivisible_overlong_term_requires_review(self):
        name = "Stable Diffusion"
        parts, _ = MODULE.split_long_cues([MODULE.Cue(1, 0, 3000, name)], 11, [name])
        self.assertEqual([cue.text for cue in parts], [name])
        self.assertEqual(MODULE.lint_cues(parts), ["cue 1: over display length (15>11)"])

    def test_timing_density_and_boundary_checks_still_run(self):
        cues = [
            MODULE.Cue(1, 0, 200, "字" * 10 + "，"),
            MODULE.Cue(2, 100, 2000, "余下内容"),
        ]
        warnings = MODULE.lint_cues(cues)
        self.assertTrue(any("high text density" in warning for warning in warnings))
        self.assertTrue(any("dangling connector" in warning for warning in warnings))
        self.assertTrue(any("overlaps previous cue" in warning for warning in warnings))
        self.assertFalse(any("over display length" in warning for warning in warnings))


class LessonFiveVocabularyTests(unittest.TestCase):
    def test_real_asr_errors_normalize_from_the_shared_error_log(self):
        rules = MODULE.load_rules(FIXED_TERMS)
        cues = [
            MODULE.Cue(1, 0, 2000, "从道与数的角度来讲，前面更多讲的是数，也就是方法、技巧和工具"),
            MODULE.Cue(2, 2000, 4000, "WorkerBody发现Snipe Paste解脱的快捷键失效了"),
            MODULE.Cue(3, 4000, 6000, "健身训练时记录弹带课数、做了几组和没组几个"),
            MODULE.Cue(4, 6000, 8000, "确诊了强制性脊柱炎"),
            MODULE.Cue(5, 8000, 10000, "积累负利资产，做到知情合一，再填起一份问卷"),
        ]
        MODULE.apply_rules(cues, rules)
        text = "\n".join(cue.text for cue in cues)
        for expected in (
            "道与术", "讲的是术", "WorkBuddy", "Snipaste", "截图",
            "强直性脊柱炎", "弹力带克数", "每组几个", "复利资产",
            "知行合一", "填写一份",
        ):
            self.assertIn(expected, text)

    def test_lesson_five_fixed_phrases_are_protected(self):
        rules = MODULE.load_rules(FIXED_TERMS)
        phrases = MODULE.load_phrases(PROTECTED_PHRASES, rules)
        for phrase in ("强直性脊柱炎", "弹力带克数", "道与术", "复利资产", "知行合一"):
            self.assertIn(phrase, phrases)


if __name__ == "__main__":
    unittest.main()
