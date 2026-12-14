import type { Tier } from "./types";

// Rarity tiers as hit types: the rarer the answer, the bigger the hit.
export const TIERS: Record<Tier, { ko: string; en: string; short: string; emoji: string }> = {
  1: { ko: "단타", en: "Single", short: "1B", emoji: "🟦" },
  2: { ko: "2루타", en: "Double", short: "2B", emoji: "🟩" },
  3: { ko: "3루타", en: "Triple", short: "3B", emoji: "🟨" },
  4: { ko: "홈런", en: "Home run", short: "HR", emoji: "🟧" },
  5: { ko: "만루홈런", en: "Grand slam", short: "GS", emoji: "🟥" },
};

export const MISS_EMOJI = "⬜";
