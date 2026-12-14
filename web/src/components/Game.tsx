"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { decodeCard } from "@/lib/encode";
import { t, type Lang } from "@/lib/i18n";
import { matchAnswer } from "@/lib/match";
import { logAnswer } from "@/lib/supabase";
import { MISS_EMOJI, TIERS } from "@/lib/tiers";
import { TIER_POINTS, type Card, type EncodedCard, type PromptResult } from "@/lib/types";

const SECONDS = 25;

type Phase = "loading" | "missing" | "intro" | "playing" | "reveal" | "done";

function todayUTC(): string {
  return new Date().toISOString().slice(0, 10);
}

async function loadCard(): Promise<Card | null> {
  const today = todayUTC();
  let res = await fetch(`/cards/${today}.json`);
  if (!res.ok) {
    // Fall back to the newest card listed in the index (useful in development).
    const idx = await fetch("/cards/index.json");
    if (!idx.ok) return null;
    const { dates } = (await idx.json()) as { dates: string[] };
    const latest = dates.filter((d) => d <= today).sort().pop() ?? dates.sort().pop();
    if (!latest) return null;
    res = await fetch(`/cards/${latest}.json`);
    if (!res.ok) return null;
  }
  return decodeCard((await res.json()) as EncodedCard);
}

export default function Game() {
  const [lang, setLang] = useState<Lang>("ko");
  const [phase, setPhase] = useState<Phase>("loading");
  const [card, setCard] = useState<Card | null>(null);
  const [index, setIndex] = useState(0);
  const [timeLeft, setTimeLeft] = useState(SECONDS);
  const [guess, setGuess] = useState("");
  const [wrong, setWrong] = useState(false);
  const [results, setResults] = useState<PromptResult[]>([]);
  const [copied, setCopied] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);

  const storageKey = card ? `kbollion:${card.date}` : null;

  useEffect(() => {
    loadCard()
      .then((c) => {
        if (!c) return setPhase("missing");
        setCard(c);
        const saved = localStorage.getItem(`kbollion:${c.date}`);
        if (saved) {
          setResults(JSON.parse(saved));
          setPhase("done");
        } else {
          setPhase("intro");
        }
      })
      .catch(() => setPhase("missing"));
  }, []);

  const finishPrompt = useCallback(
    (result: PromptResult) => {
      if (!card) return;
      const next = [...results, result];
      setResults(next);
      setPhase("reveal");
      void logAnswer({
        card_date: card.date,
        prompt_id: result.promptId,
        answer_id: result.answerId,
        guess: result.guess,
      });
      if (next.length === card.prompts.length && storageKey) {
        localStorage.setItem(storageKey, JSON.stringify(next));
      }
    },
    [card, results, storageKey],
  );

  // Countdown while a prompt is live.
  useEffect(() => {
    if (phase !== "playing" || !card) return;
    const id = setTimeout(() => {
      if (timeLeft <= 1) {
        setTimeLeft(0);
        finishPrompt({ promptId: card.prompts[index].id, guess: null, answerId: null, tier: null, points: 0 });
      } else {
        setTimeLeft((s) => s - 1);
      }
    }, 1000);
    return () => clearTimeout(id);
  }, [phase, timeLeft, card, index, finishPrompt]);

  useEffect(() => {
    if (phase === "playing") inputRef.current?.focus();
  }, [phase, index]);

  function startPrompt(i: number) {
    setIndex(i);
    setTimeLeft(SECONDS);
    setGuess("");
    setWrong(false);
    setPhase("playing");
  }

  function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!card || phase !== "playing") return;
    const prompt = card.prompts[index];
    const hit = matchAnswer(guess, prompt.answers);
    if (!hit) {
      setWrong(true);
      setGuess("");
      return;
    }
    finishPrompt({ promptId: prompt.id, guess, answerId: hit.id, tier: hit.tier, points: TIER_POINTS[hit.tier] });
  }

  function advance() {
    if (!card) return;
    if (index + 1 < card.prompts.length) startPrompt(index + 1);
    else setPhase("done");
  }

  const total = results.reduce((sum, r) => sum + r.points, 0);

  async function share() {
    if (!card) return;
    const grid = results.map((r) => (r.tier ? TIERS[r.tier].emoji : MISS_EMOJI)).join("");
    const text = `kbollion ${card.date}\n${grid}\n${t("total", lang)} ${total}/${card.prompts.length * 100}`;
    await navigator.clipboard.writeText(text);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  }

  return (
    <main className="mx-auto flex w-full max-w-xl flex-1 flex-col gap-6 px-4 py-8">
      <header className="flex items-center justify-between">
        <h1 className="text-2xl font-black tracking-tight">kbollion</h1>
        <button
          className="rounded border border-current px-2 py-1 text-sm"
          onClick={() => setLang(lang === "ko" ? "en" : "ko")}
        >
          {lang === "ko" ? "English" : "한국어"}
        </button>
      </header>

      {card?.sample && (
        <p className="rounded bg-amber-100 px-3 py-2 text-sm text-amber-900">{t("sample", lang)}</p>
      )}

      {phase === "loading" && <p>{t("loading", lang)}</p>}
      {phase === "missing" && <p>{t("noCard", lang)}</p>}

      {phase === "intro" && card && (
        <section className="flex flex-col gap-4">
          <p className="text-lg">{t("tagline", lang)}</p>
          <p className="text-sm opacity-70">{t("rules", lang)}</p>
          <ul className="grid grid-cols-5 gap-2 text-center text-xs">
            {([1, 2, 3, 4, 5] as const).map((tier) => (
              <li key={tier} className="rounded border border-current/20 p-2">
                <div className="text-lg">{TIERS[tier].emoji}</div>
                <div className="font-bold">{TIERS[tier][lang]}</div>
                <div className="opacity-70">{TIER_POINTS[tier]}</div>
              </li>
            ))}
          </ul>
          <button
            className="rounded bg-emerald-700 px-4 py-3 text-lg font-bold text-white"
            onClick={() => startPrompt(0)}
          >
            {t("start", lang)}
          </button>
        </section>
      )}

      {(phase === "playing" || phase === "reveal") && card && (
        <section className="flex flex-col gap-4">
          <div className="flex justify-between text-sm opacity-70">
            <span>
              {index + 1} / {card.prompts.length}
            </span>
            <span className={timeLeft <= 5 ? "font-bold text-red-600" : ""}>{timeLeft}s</span>
          </div>
          <h2 className="text-xl font-bold">{card.prompts[index].text[lang]}</h2>

          {phase === "playing" && (
            <form onSubmit={submit} className="flex gap-2">
              <input
                ref={inputRef}
                value={guess}
                onChange={(e) => {
                  setGuess(e.target.value);
                  setWrong(false);
                }}
                placeholder={t("placeholder", lang)}
                autoComplete="off"
                className="flex-1 rounded border border-current/30 bg-transparent px-3 py-2"
              />
              <button className="rounded bg-emerald-700 px-4 py-2 font-bold text-white">{t("submit", lang)}</button>
            </form>
          )}
          {phase === "playing" && wrong && <p className="text-sm text-red-600">{t("notValid", lang)}</p>}

          {phase === "reveal" && (
            <RevealPanel card={card} index={index} result={results[index]} lang={lang} onNext={advance} />
          )}
        </section>
      )}

      {phase === "done" && card && (
        <section className="flex flex-col gap-4">
          <h2 className="text-xl font-bold">{t("results", lang)}</h2>
          <p className="text-3xl font-black">
            {t("total", lang)} {total} <span className="text-base opacity-60">/ {card.prompts.length * 100}</span>
          </p>
          <ol className="flex flex-col gap-2">
            {card.prompts.map((p, i) => {
              const r = results[i];
              const answer = p.answers.find((a) => a.id === r?.answerId);
              return (
                <li key={p.id} className="flex items-start justify-between gap-2 border-b border-current/10 pb-2">
                  <span className="text-sm">{p.text[lang]}</span>
                  <span className="shrink-0 text-right text-sm">
                    {r?.tier ? `${TIERS[r.tier].emoji} ${answer?.display[lang]} +${r.points}` : `${MISS_EMOJI} ${t("timeUp", lang)}`}
                  </span>
                </li>
              );
            })}
          </ol>
          <button className="rounded bg-emerald-700 px-4 py-3 font-bold text-white" onClick={share}>
            {copied ? t("copied", lang) : t("share", lang)}
          </button>
          <p className="text-sm opacity-70">{t("playedAlready", lang)}</p>
        </section>
      )}
    </main>
  );
}

function RevealPanel({
  card,
  index,
  result,
  lang,
  onNext,
}: {
  card: Card;
  index: number;
  result: PromptResult | undefined;
  lang: Lang;
  onNext: () => void;
}) {
  const prompt = card.prompts[index];
  const sorted = [...prompt.answers].sort((a, b) => b.tier - a.tier);
  return (
    <div className="flex flex-col gap-3">
      {result?.tier ? (
        <p className="text-2xl font-black">
          {TIERS[result.tier].emoji} {TIERS[result.tier][lang]} +{result.points}
        </p>
      ) : (
        <p className="text-2xl font-black">{t("timeUp", lang)}</p>
      )}
      <details>
        <summary className="cursor-pointer text-sm opacity-70">
          {t("allAnswers", lang)} ({prompt.answers.length})
        </summary>
        <ul className="mt-2 grid grid-cols-2 gap-1 text-sm">
          {sorted.map((a) => (
            <li key={a.id} className={a.id === result?.answerId ? "font-bold" : ""}>
              {TIERS[a.tier].emoji} {a.display[lang]}
            </li>
          ))}
        </ul>
      </details>
      <button className="rounded bg-emerald-700 px-4 py-2 font-bold text-white" onClick={onNext}>
        {t("next", lang)}
      </button>
    </div>
  );
}
