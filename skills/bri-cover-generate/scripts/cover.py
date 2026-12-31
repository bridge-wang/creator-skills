#!/usr/bin/env python3
"""Skill entry point. A missing branch returns a single-choice request, never a default."""
import argparse
import json
from pathlib import Path
import sys

CHOICE = {
    'state': 'needs_choice',
    'questions': [{'title': '这次要生成哪种类型的封面？',
                   'options': ['观点输出型（含知识型，米白撕纸模板）', '实操型（上方演示、下方真人，黄白大字）']}],
}
TYPES = {
    'opinion': 'opinion', '观点输出型': 'opinion', '观点型': 'opinion',
    '知识型': 'opinion', '知识输出型': 'opinion', '纯口播': 'opinion',
    '实操型': 'practical', 'practical': 'practical',
}


def resolve(kind, job):
    branch = TYPES[kind] if kind else None
    if job:
        data = json.loads(Path(job).expanduser().read_text())
        if data.get('schema') != 'bri-cover-generate/1':
            raise ValueError('Unknown cover job')
        existing = data.get('branch', 'opinion')  # Pre-branch jobs were opinion covers.
        if existing not in ('opinion', 'practical') or (branch and branch != existing):
            raise ValueError('Branch mismatch. Start a new job to switch templates.')
        return existing
    return branch


def main():
    router = argparse.ArgumentParser(add_help=False, allow_abbrev=False)
    router.add_argument('--type', choices=TYPES, action='append')
    args, rest = router.parse_known_args()
    lookup = argparse.ArgumentParser(add_help=False, allow_abbrev=False)
    lookup.add_argument('--job')
    if len({TYPES[k] for k in args.type or []}) > 1:
        raise ValueError('一次只能选择一种封面类型。')
    branch = resolve(args.type[0] if args.type else None, lookup.parse_known_args(rest)[0].job)
    if branch is None:
        print(json.dumps(CHOICE, ensure_ascii=False))
        return
    if branch == 'opinion':
        import cover_pipeline
        sys.argv[1:] = rest
        cover_pipeline.main()
    else:
        import practical
        practical.main(rest)


if __name__ == '__main__':
    try:
        main()
    except (ValueError, OSError, KeyError, TypeError) as exc:
        print(f'ERROR: {exc}', file=sys.stderr)
        sys.exit(2)
