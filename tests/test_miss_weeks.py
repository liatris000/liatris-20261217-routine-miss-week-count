import json
from datetime import date, timezone, timedelta

import miss_weeks as mw


def write(tmp_path, rows, name="prs.json"):
    path = tmp_path / name
    path.write_text(json.dumps(rows), encoding="utf-8")
    return str(path)


def pr(number, title, created, merged=None, closed=None):
    return {"number": number, "title": title, "created_at": created, "merged_at": merged, "closed_at": closed}


ROWS = [
    pr(1, "[Day 3/3 Ready for Review] a", "2026-05-04T00:10:00Z", "2026-05-06T10:00:00Z", "2026-05-06T10:00:00Z"),
    pr(2, "[Day 2/3 WIP] b", "2026-05-11T00:10:00Z", None, "2026-05-18T12:00:00Z"),
    pr(3, "chore: something", "2026-05-18T01:00:00Z", "2026-05-18T02:00:00Z", "2026-05-18T02:00:00Z"),
    pr(4, "[Day 1/3 WIP] d", "2026-05-25T00:10:00Z"),
]


def test_count_classifies_each_week(tmp_path, capsys):
    path = write(tmp_path, ROWS)
    assert mw.main(["count", path, "--since", "2026-05-04", "--until", "2026-05-31"]) == 0
    out = capsys.readouterr().out
    assert "| 2026-05-04 | 記事 | #1 | - |" in out
    assert "| 2026-05-11 | Day2で停止 | #2 | 7.5 |" in out
    assert "| 2026-05-18 | PRなし | - | - |" in out  # 記事以外の PR は数えない
    assert "| 2026-05-25 | 進行中 | #4 | - |" in out
    assert "対象の週: 3" in out  # 進行中の週は集計から外す
    assert "空振りの週: 2" in out
    assert "最長の連続空振り: 2 週" in out


def test_week_boundary_uses_given_timezone():
    jst = timezone(timedelta(hours=9))
    sunday_utc = mw.parse_time("2026-05-10T23:55:00Z")  # JST では月曜 08:55
    assert mw.week_start(sunday_utc, jst) == date(2026, 5, 11)
    assert mw.week_start(sunday_utc, timezone.utc) == date(2026, 5, 4)


def test_accepts_gh_pr_list_camelcase_and_dedupes_pages(tmp_path):
    camel = [{"number": 1, "title": "[Day 1/3 WIP] a", "createdAt": "2026-05-04T00:10:00Z", "mergedAt": None,
              "closedAt": None}]
    a = write(tmp_path, camel, "a.json")
    b = write(tmp_path, camel, "b.json")
    assert len(mw.load_prs([a, b])) == 1


def test_check_fails_when_stage_is_behind(tmp_path, capsys):
    path = write(tmp_path, ROWS)
    # 2026-05-26 12:00 JST は火曜。Day 2 を期待するが #4 は Day 1 のまま
    assert mw.main(["check", path, "--now", "2026-05-26T03:00:00Z"]) == 1
    assert "Day1 で止まっている" in capsys.readouterr().out


def test_check_passes_on_monday_with_day1(tmp_path):
    path = write(tmp_path, ROWS)
    assert mw.main(["check", path, "--now", "2026-05-25T03:00:00Z"]) == 0


def test_check_fails_when_week_has_no_pr(tmp_path, capsys):
    path = write(tmp_path, ROWS)
    assert mw.main(["check", path, "--now", "2026-05-18T03:00:00Z"]) == 1
    assert "PR が無い" in capsys.readouterr().out


def test_check_grace_days(tmp_path):
    path = write(tmp_path, ROWS)
    assert mw.main(["check", path, "--now", "2026-05-26T03:00:00Z", "--grace-days", "1"]) == 0
