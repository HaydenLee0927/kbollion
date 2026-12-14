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

The current card is a **sample with unverified data**. Real cards come from the scraper.

## Scraper status

`scraper/kbollion_data/collect.py` is a polite, cached fetcher (2 s between requests) for koreabaseball.com. Run it on your own machine. Its page paths and form fields haven't been checked against the live site yet. Don't scrape Statiz, and don't republish raw stat tables.
