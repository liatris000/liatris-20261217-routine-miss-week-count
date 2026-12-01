"""PR 一覧の JSON から、定期実行の成果物が出なかった週を数える。

入力は次のどちらでもよい(混在も可):
  - gh api 'repos/OWNER/REPO/pulls?state=all&per_page=100&page=N' の出力(snake_case)
  - gh pr list --state all --json number,title,createdAt,mergedAt,closedAt,state の出力(camelCase)
"""

from __future__ import annotations

import argparse
import json
import re
import statistics
import sys
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone

DEFAULT_PATTERN = r"^\[Day ([123])/3"
DEFAULT_TZ = "+09:00"


@dataclass
class PR:
    number: int
    title: str
    created: datetime
    merged: datetime | None
    closed: datetime | None


def parse_time(value: str | None) -> datetime | None:
    if not value:
        return None
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def parse_tz(text: str) -> timezone:
    m = re.fullmatch(r"([+-])(\d{2}):(\d{2})", text)
    if not m:
        raise ValueError(f"--tz は +09:00 の形で指定する: {text}")
    sign = 1 if m.group(1) == "+" else -1
    return timezone(sign * timedelta(hours=int(m.group(2)), minutes=int(m.group(3))))


def load_prs(paths: list[str]) -> list[PR]:
    prs: dict[int, PR] = {}
    for path in paths:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        for row in data:
            pr = PR(
                number=row["number"],
                title=row["title"],
                created=parse_time(row.get("created_at") or row.get("createdAt")),
                merged=parse_time(row.get("merged_at") or row.get("mergedAt")),
                closed=parse_time(row.get("closed_at") or row.get("closedAt")),
            )
            prs[pr.number] = pr  # ページが重なっても番号で 1 件にする
    return sorted(prs.values(), key=lambda p: p.created)


def week_start(moment: datetime, tz: timezone) -> date:
    local = moment.astimezone(tz).date()
    return local - timedelta(days=local.weekday())  # 月曜はじまり


def stage(pr: PR, pattern: re.Pattern[str]) -> int | None:
    m = pattern.search(pr.title)
    if not m:
        return None
    return int(m.group(1)) if m.groups() else 1


def classify(prs: list[PR], pattern: re.Pattern[str], since: date, until: date, tz: timezone) -> list[dict]:
    """since の週から until の週まで、週ごとに 1 行返す。"""
    by_week: dict[date, list[PR]] = {}
    for pr in prs:
        if stage(pr, pattern) is not None:
            by_week.setdefault(week_start(pr.created, tz), []).append(pr)

    rows = []
    week = since - timedelta(days=since.weekday())
    last = until - timedelta(days=until.weekday())
    while week <= last:
        cands = by_week.get(week, [])
        merged = [p for p in cands if p.merged]
        if merged:
            status, ref = "記事", merged[0]
        elif not cands:
            status, ref = "PRなし", None
        else:
            ref = max(cands, key=lambda p: stage(p, pattern))
            if ref.closed is None:
                status = "進行中"
            else:
                status = f"Day{stage(ref, pattern)}で停止"
        open_days = None
        if ref is not None and not ref.merged and ref.closed:
            open_days = (ref.closed - ref.created).total_seconds() / 86400
        rows.append({"week": week, "status": status, "pr": ref.number if ref else None, "open_days": open_days})
        week += timedelta(days=7)
    return rows


def longest_streak(rows: list[dict]) -> tuple[int, date | None]:
    best, best_start, run, run_start = 0, None, 0, None
    for r in rows:
        if r["status"] in ("記事", "進行中"):
            run = 0
            continue
        if run == 0:
            run_start = r["week"]
        run += 1
        if run > best:
            best, best_start = run, run_start
    return best, best_start


def cmd_count(args: argparse.Namespace) -> int:
    tz = parse_tz(args.tz)
    prs = load_prs(args.files)
    rows = classify(prs, re.compile(args.pattern), date.fromisoformat(args.since), date.fromisoformat(args.until), tz)

    print("| 週(月曜) | 状態 | PR | 開いていた日数 |")
    print("|---|---|---|---|")
    for r in rows:
        pr = f"#{r['pr']}" if r["pr"] else "-"
        days = f"{r['open_days']:.1f}" if r["open_days"] is not None else "-"
        print(f"| {r['week']} | {r['status']} | {pr} | {days} |")

    done = [r for r in rows if r["status"] != "進行中"]
    misses = [r for r in done if r["status"] != "記事"]
    counts: dict[str, int] = {}
    for r in done:
        counts[r["status"]] = counts.get(r["status"], 0) + 1
    streak, streak_start = longest_streak(done)
    gaps = [r["open_days"] for r in misses if r["open_days"] is not None]

    print()
    print(f"対象の週: {len(done)}")
    for key in sorted(counts):
        print(f"  {key}: {counts[key]}")
    print(f"空振りの週: {len(misses)}")
    print(f"最長の連続空振り: {streak} 週" + (f"({streak_start} の週から)" if streak_start else ""))
    if gaps:
        print(
            f"止まった PR が close されるまでの日数: 中央値 {statistics.median(gaps):.1f} / 最大 {max(gaps):.1f}"
            f"(n={len(gaps)})"
        )
    no_trace = sum(1 for r in misses if r["status"] == "PRなし")
    if no_trace:
        print(f"PR 一覧に痕跡が無く、気づいた日を測れない週: {no_trace}")
    return 0


def cmd_check(args: argparse.Namespace) -> int:
    """今週の PR が、曜日ごとに期待する段階まで進んでいなければ 1 を返す。"""
    tz = parse_tz(args.tz)
    now = parse_time(args.now) if args.now else datetime.now(timezone.utc)
    pattern = re.compile(args.pattern)
    this_week = week_start(now, tz)
    elapsed = (now.astimezone(tz).date() - this_week).days  # 月曜=0
    expected = min(args.start_stage + elapsed - args.grace_days, 3)
    if expected < 1:
        print(f"OK: {this_week} の週はまだ期待する段階が無い")
        return 0

    cands = [
        p for p in load_prs(args.files) if stage(p, pattern) is not None and week_start(p.created, tz) == this_week
    ]
    if any(p.merged for p in cands):
        print(f"OK: {this_week} の週の PR は merge 済み")
        return 0
    open_ = [p for p in cands if p.closed is None]
    reached = max((stage(p, pattern) for p in open_), default=0)
    if reached >= expected:
        print(f"OK: {this_week} の週は Day{reached} まで進んでいる(期待 Day{expected})")
        return 0
    if not cands:
        print(f"NG: {this_week} の週の PR が無い(期待 Day{expected})")
    elif not open_:
        print(f"NG: {this_week} の週の PR は merge されずに close 済み(期待 Day{expected})")
    else:
        print(f"NG: {this_week} の週は Day{reached} で止まっている(期待 Day{expected})")
    return 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)

    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("files", nargs="+", help="PR 一覧の JSON(複数ページを並べてよい)")
    common.add_argument("--pattern", default=DEFAULT_PATTERN, help="成果物の PR を見分けるタイトルの正規表現")
    common.add_argument("--tz", default=DEFAULT_TZ, help="週の区切りに使う時差(既定 +09:00)")

    p_count = sub.add_parser("count", parents=[common], help="週ごとに分類して空振りを数える")
    p_count.add_argument("--since", required=True, help="数え始める日(その週から)YYYY-MM-DD")
    p_count.add_argument("--until", required=True, help="数え終わる日(その週まで)YYYY-MM-DD")
    p_count.set_defaults(func=cmd_count)

    p_check = sub.add_parser("check", parents=[common], help="今週の PR が期待する段階にあるか確かめる")
    p_check.add_argument("--now", help="判定の時刻(ISO 8601)。省略時は現在")
    p_check.add_argument("--start-stage", type=int, default=1, help="月曜に期待する段階(既定 1)")
    p_check.add_argument("--grace-days", type=int, default=0, help="期待を何日遅らせるか(既定 0)")
    p_check.set_defaults(func=cmd_check)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
