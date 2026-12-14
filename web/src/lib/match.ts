import type { Answer } from "./types";

const HANGUL_BASE = 0xac00;
const HANGUL_END = 0xd7a3;
const CHO = "ㄱㄲㄴㄷㄸㄹㅁㅂㅃㅅㅆㅇㅈㅉㅊㅋㅌㅍㅎ";
const JUNG = "ㅏㅐㅑㅒㅓㅔㅕㅖㅗㅘㅙㅚㅛㅜㅝㅞㅟㅠㅡㅢㅣ";
const JONG = ["", ..."ㄱㄲㄳㄴㄵㄶㄷㄹㄺㄻㄼㄽㄾㄿㅀㅁㅂㅄㅅㅆㅇㅈㅊㅋㅌㅍㅎ"];

/** Split Hangul syllables into jamo so one wrong jamo counts as a small typo. */
export function toJamo(s: string): string {
  let out = "";
  for (const ch of s) {
    const code = ch.codePointAt(0)!;
    if (code >= HANGUL_BASE && code <= HANGUL_END) {
      const idx = code - HANGUL_BASE;
      out += CHO[Math.floor(idx / 588)] + JUNG[Math.floor((idx % 588) / 28)] + JONG[idx % 28];
    } else {
      out += ch;
    }
  }
  return out;
}

/** Lowercase, strip accents, punctuation, spaces and hyphens, drop "jr", then decompose Hangul. */
export function normalize(s: string): string {
  const base = s
    .normalize("NFKD")
    .replace(/[̀-ͯ]/g, "")
    .toLowerCase()
    .replace(/\bjr\b|\bsr\b/g, "")
    .replace(/[^\p{L}\p{N}]/gu, "");
  return toJamo(base.normalize("NFC"));
}

/** Optimal string alignment distance (Damerau-Levenshtein with adjacent transpositions). */
export function editDistance(a: string, b: string): number {
  const m = a.length;
  const n = b.length;
  const d: number[][] = Array.from({ length: m + 1 }, (_, i) => [i, ...Array(n).fill(0)]);
  for (let j = 0; j <= n; j++) d[0][j] = j;
  for (let i = 1; i <= m; i++) {
    for (let j = 1; j <= n; j++) {
      const cost = a[i - 1] === b[j - 1] ? 0 : 1;
      d[i][j] = Math.min(d[i - 1][j] + 1, d[i][j - 1] + 1, d[i - 1][j - 1] + cost);
      if (i > 1 && j > 1 && a[i - 1] === b[j - 2] && a[i - 2] === b[j - 1]) {
        d[i][j] = Math.min(d[i][j], d[i - 2][j - 2] + 1);
      }
    }
  }
  return d[m][n];
}

/** Typos allowed for a name of this (normalized) length. */
function allowedTypos(len: number): number {
  if (len < 5) return 0;
  if (len < 12) return 1;
  return 2;
}

export function matchAnswer(guess: string, answers: Answer[]): Answer | null {
  const g = normalize(guess);
  if (!g) return null;
  let best: { answer: Answer; dist: number } | null = null;
  for (const answer of answers) {
    for (const name of answer.names) {
      const n = normalize(name);
      if (n === g) return answer;
      const dist = editDistance(g, n);
      if (dist <= allowedTypos(n.length) && (!best || dist < best.dist)) {
        best = { answer, dist };
      }
    }
  }
  return best?.answer ?? null;
}
