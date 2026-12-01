# 定期実行のAIが記事を出さなかった週を数え直す

週 1 本の成果物を定期実行の AI エージェントに作らせているとき、成果物が出なかった週を GitHub の PR 一覧だけから数える CLI です。標準ライブラリだけで動きます。

- `count`: 週(月曜はじまり)ごとに「記事 / DayN で停止 / PRなし / 進行中」に分け、空振りの週数・最長の連続空振り・止まった PR が close されるまでの日数を出す
- `check`: 今週の PR が曜日ごとに期待する段階(月曜 Day 1、火曜 Day 2、水曜以降 Day 3)まで進んでいなければ終了コード 1 を返す

成果物の PR はタイトルの正規表現で見分けます。既定は `^\[Day ([123])/3`(`[Day 2/3 WIP]` のような印)で、1 つ目のグループを段階として読みます。違う命名なら `--pattern` で渡してください。

## 前提

- Python 3.11 以上(3.11.18 で確認)。実行時の依存は無し
- テストに pytest 8.3.4(`requirements.txt`)
- 自分のリポジトリで数えるときは GitHub CLI(`gh`)

## 動かし方

```bash
git clone https://github.com/liatris000/liatris-20261217-routine-miss-week-count.git
cd liatris-20261217-routine-miss-week-count
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python -m pytest -q

# 同梱の標本(記事を書いたリポジトリの PR 143 件。タイトルは段階の印だけ残してある)で数える
python3 miss_weeks.py count data/sample_prs.json --since 2026-05-04 --until 2026-11-29

# 2026-10-26(月)12:00 JST の時点で確認したことにする
python3 miss_weeks.py check data/sample_prs.json --now 2026-10-26T03:00:00Z
```

自分のリポジトリで数えるときは、PR 一覧を 100 件ずつページを分けて取ってから渡します。1 ページは最大 100 件なので、ページ番号を明示して全部取ります(標本の 143 件は 2 ページに収まった)。

```bash
for p in 1 2 3; do
  gh api "repos/OWNER/REPO/pulls?state=all&per_page=100&page=$p" > prs_$p.json
done
python3 miss_weeks.py count prs_*.json --since 2026-05-04 --until 2026-11-29
```

`gh pr list --state all --limit 500 --json number,title,createdAt,mergedAt,closedAt` の出力もそのまま読めます。

毎日確かめるなら、GitHub Actions の schedule で `check` を回し、失敗の通知を受けます(このリポジトリには入れていません。例です)。

```yaml
on:
  schedule:
    - cron: "0 3 * * 1-3"  # 月〜水 12:00 JST
jobs:
  check:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - env:
          GH_TOKEN: ${{ github.token }}
        run: |
          gh api "repos/${{ github.repository }}/pulls?state=all&per_page=100" > prs.json
          python3 miss_weeks.py check prs.json
```

## 期待される出力

`count`(先頭と末尾の抜粋):

```text
| 週(月曜) | 状態 | PR | 開いていた日数 |
|---|---|---|---|
| 2026-05-04 | 記事 | #38 | - |
| 2026-05-11 | Day2で停止 | #39 | 31.6 |
| 2026-05-18 | 記事 | #40 | - |
| 2026-05-25 | 記事 | #41 | - |
| 2026-06-01 | PRなし | - | - |
| 2026-06-08 | 記事 | #42 | - |
...
対象の週: 30
  Day1で停止: 1
  Day2で停止: 3
  PRなし: 4
  記事: 22
空振りの週: 8
最長の連続空振り: 4 週(2026-07-20 の週から)
止まった PR が close されるまでの日数: 中央値 7.2 / 最大 31.6(n=4)
PR 一覧に痕跡が無く、気づいた日を測れない週: 4
```

`check`:

```text
NG: 2026-10-26 の週の PR が無い(期待 Day1)
exit=1
```

## 確かめていない範囲

- PR 一覧は「今の」タイトルと状態しか持たない。そのため `check` に過去の時刻を渡しても当時の判定は再現できない。たとえば止まった週は当時 open だったが、今の標本では close 済みとして判定される
- 誰が close したかは分けていない。この標本では close した人がすべて同じアカウントで、ルーティンも同じアカウントのトークンで動くため、PR の情報からは区別できなかった
- PR が 1 本も無い週は、いつ気づいたかを PR 一覧から測れない
- 上の GitHub Actions の例は動かしていない
- 週の区切りは既定で JST(`--tz +09:00`)。ほかの時差は単体テストでしか確かめていない

## 記事

https://zenn.dev/liatris/articles/20261217-routine-miss-week-count

## License

MIT
