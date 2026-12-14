# kbollion

매일 7문제의 KBO 희귀 정답 퀴즈. 누구나 아는 정답보다 진짜 야구팬만 아는 정답일수록 큰 점수를 받습니다.
A daily KBO rare-answer trivia game: 7 prompts, 25 seconds each, rarer correct answers score more.

Plan: https://claude.ai/artifact/H6KPUXDFKZXd2mVFXtPfBg

## Layout

| Path | What |
| --- | --- |
| `web/` | Next.js app (Korean-first UI, English toggle). Daily cards are static JSON in `web/public/cards/`. |
| `scraper/` | Offline Python pipeline: collect KBO records → SQLite → prompts → exported cards. |
| `supabase/schema.sql` | Optional anonymous answer log for crowd rarity. |

## Scoring

Each answer has a rarity tier, shown as a hit type:

| Tier | 이름 | Points |
| --- | --- | --- |
| 1 | 단타 Single | 10 |
| 2 | 2루타 Double | 30 |
| 3 | 3루타 Triple | 60 |
| 4 | 홈런 Home run | 85 |
| 5 | 만루홈런 Grand slam | 100 |

## Run the web app

```bash
cd web
npm install
npm run dev   # http://localhost:3000
```

The game loads `public/cards/<today UTC>.json`, or the newest card in `public/cards/index.json`.
Copy `.env.example` to `.env.local` and fill in Supabase keys to turn on answer logging (optional).

## Make a card

Write a plain card JSON (see `scraper/samples/2026-12-14.json`), then export it. This validates it, encodes the answers, and updates the index:

```bash
cd scraper
python3 -m kbollion_data.export samples/2026-12-14.json
```

`web/public/cards/` holds real cards generated from open data (see Data source).

## Data pipeline

```
source records ──► build_db ──► kbo.sqlite ──► make_card ──► web/public/cards/<date>.json
```

```bash
cd scraper
pip install -r requirements.txt
python3 -m kbollion_data.build_db --csv data/records.csv --db kbo.sqlite   # or --kbo-raw data/raw/kbo
python3 -m kbollion_data.make_card 2026-12-15 2026-12-21 --db kbo.sqlite   # a week of cards
python3 -m unittest discover tests                                          # synthetic end-to-end test
```

- `build_db` takes canonical season records from any source: `kind` (batting/pitching), `player_id`, `name_ko`, optional `name_en`/`birth_date`, `season`, `team` (KBO team code like `HT` or a franchise id like `kia`), and whatever stats it has (batting `g pa ab r h h2 h3 hr rbi sb avg`; pitching `g w l sv hld outs so bb era`, where `outs` = IP × 3). Franchise lineage (해태 → KIA, OB → 두산, 삼미 → 청보 → 태평양 → 현대, …) lives in `kbollion_data/franchises.py`.
- `make_card` generates ~300 prompt templates (season feats by club or decade, career milestones, played-for-both, decade regulars), keeps those with 8–150 answers, and picks 7 per date without repeating a prompt within 60 days. Tiers come from a familiarity score (career length, counting stats, recency), ranked within each prompt. Same-name players are merged into one answer. English aliases are generated from Hangul names (`Lee Dae-ho`, `Dae-ho Lee`, …); foreign players need `name_en` from the source.
- Plain cards with readable answers are written to `scraper/cards/` for review (git-ignored).

### Data source

```bash
cd scraper
python3 -m kbollion_data.wiki        # Wikidata + Korean Wikipedia awards -> data/wiki.json (cached)
python3 -m kbollion_data.wikistats   # season tables from Wikipedia player articles, 1982-2006
python3 -m kbollion_data.daum        # Daum Sports season lines, 2007-2026, every player (~80 requests)
python3 -m kbollion_data.build_db --wiki data/wiki.json --wikistats data/wikistats.json \
    --daum-raw data/raw/daum --db kbo.sqlite
python3 -m kbollion_data.make_card 2026-12-28 2027-01-10 --db kbo.sqlite
```

| Source | What | Coverage |
| --- | --- | --- |
| Wikidata (CC0) | players, clubs, names/aliases, birth date, position, schools, birthplace, nationality, MLB/NPB, KBO player id, sitelinks (fame) | ~2,900 notable players |
| Korean Wikipedia (CC BY-SA 4.0) | MVP, ROY, Golden Glove, AVG/HR/RBI/R/SB/ERA/SO/SV/HLD title winners | complete, 1982–2026 |
| Korean Wikipedia player articles | yearly stat tables | 1982–2006, players with articles only |
| Daum Sports | season stat lines for every player who appeared | 2007–2026, complete |

Players are joined across sources by KBO's player id (Wikidata P4370/P4371 = Daum `cpPersonId`).

`make_card` uses at most 3 prompts per card whose answer list may be incomplete. Complete prompts are award/title lists and stat prompts that only cover 2007 onward, including "since 2010" variants. About 160 of the roughly 500 prompts are complete.

Collection checks (2026-12-14): koreabaseball.com, Statiz and Naver Sports all forbid automated collection (robots.txt and/or terms), so they aren't used. `kbollion_data/collect.py` is a KBO collector that refuses to run without `--i-have-permission`. Daum's robots.txt disallows only `/media-api/` and `/prx/`, and Kakao's terms have no automated-collection clause. Its stats are KBO's, so use them to derive answers and don't republish raw stat tables.
