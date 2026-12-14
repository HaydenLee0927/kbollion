export type Lang = "ko" | "en";

export const STRINGS = {
  tagline: { ko: "아무나 아는 선수 말고, 진짜 야구팬만 아는 선수를 대세요.", en: "Skip the obvious names. Rare answers score big." },
  rules: {
    ko: "하루 7문제 · 문제당 25초 · 오답 감점 없음 · 희귀한 정답일수록 큰 점수",
    en: "7 prompts a day · 25 seconds each · no penalty for wrong guesses · rarer answers score more",
  },
  start: { ko: "플레이 볼!", en: "Play ball!" },
  placeholder: { ko: "선수 또는 팀 이름", en: "Player or team name" },
  submit: { ko: "입력", en: "Enter" },
  notValid: { ko: "정답 목록에 없어요. 다시 시도!", en: "Not on the list. Try again!" },
  timeUp: { ko: "시간 초과", en: "Time's up" },
  next: { ko: "다음 문제", en: "Next prompt" },
  results: { ko: "오늘의 결과", en: "Today's results" },
  total: { ko: "총점", en: "Total" },
  share: { ko: "결과 복사", en: "Copy result" },
  copied: { ko: "복사됨!", en: "Copied!" },
  allAnswers: { ko: "가능했던 정답", en: "All valid answers" },
  yourAnswer: { ko: "내 답", en: "Your answer" },
  loading: { ko: "불러오는 중…", en: "Loading…" },
  noCard: { ko: "오늘의 카드가 아직 없어요.", en: "No card for today yet." },
  sample: { ko: "샘플 카드 (검증 전 데이터)", en: "Sample card (unverified data)" },
  playedAlready: { ko: "오늘은 이미 플레이했어요. 내일 새 카드가 열려요.", en: "You've played today. A new card opens tomorrow." },
} as const;

export function t(key: keyof typeof STRINGS, lang: Lang): string {
  return STRINGS[key][lang];
}
