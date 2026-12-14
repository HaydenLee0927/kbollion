export type Tier = 1 | 2 | 3 | 4 | 5;

export const TIER_POINTS: Record<Tier, number> = { 1: 10, 2: 30, 3: 60, 4: 85, 5: 100 };

export type Localized = { ko: string; en: string };

/** One valid answer to a prompt. `names` holds every accepted spelling (Hangul, romanizations, nicknames). */
export type Answer = {
  id: string;
  display: Localized;
  names: string[];
  tier: Tier;
};

export type Prompt = {
  id: string;
  text: Localized;
  answers: Answer[];
};

/** Daily card as stored on disk: answers are encoded so they are not readable in page source. */
export type EncodedCard = {
  date: string; // YYYY-MM-DD (UTC)
  sample?: boolean;
  prompts: { id: string; text: Localized; payload: string }[];
};

export type Card = { date: string; sample?: boolean; prompts: Prompt[] };

export type PromptResult = {
  promptId: string;
  guess: string | null;
  answerId: string | null;
  tier: Tier | null;
  points: number;
};
