import type { Answer, Card, EncodedCard } from "./types";

// Light obfuscation, not security: keeps answers out of plain view in the JSON.
// Must match scraper/kbo_trivia/export.py.
const KEY = "kbo-trivia";

function xor(bytes: Uint8Array): Uint8Array {
  const k = new TextEncoder().encode(KEY);
  return bytes.map((b, i) => b ^ k[i % k.length]);
}

function fromBase64(s: string): Uint8Array {
  const bin = atob(s);
  return Uint8Array.from(bin, (c) => c.charCodeAt(0));
}

function toBase64(bytes: Uint8Array): string {
  let bin = "";
  bytes.forEach((b) => (bin += String.fromCharCode(b)));
  return btoa(bin);
}

export function decodeAnswers(payload: string): Answer[] {
  return JSON.parse(new TextDecoder().decode(xor(fromBase64(payload))));
}

export function encodeAnswers(answers: Answer[]): string {
  return toBase64(xor(new TextEncoder().encode(JSON.stringify(answers))));
}

export function decodeCard(card: EncodedCard): Card {
  return {
    date: card.date,
    sample: card.sample,
    prompts: card.prompts.map((p) => ({ id: p.id, text: p.text, answers: decodeAnswers(p.payload) })),
  };
}
