import { createClient, type SupabaseClient } from "@supabase/supabase-js";

let client: SupabaseClient | null | undefined;

function getClient(): SupabaseClient | null {
  if (client !== undefined) return client;
  const url = process.env.NEXT_PUBLIC_SUPABASE_URL;
  const key = process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY;
  client = url && key ? createClient(url, key) : null;
  return client;
}

/** Anonymous answer log used for crowd rarity. No-op until Supabase env vars are set. */
export async function logAnswer(row: {
  card_date: string;
  prompt_id: string;
  answer_id: string | null;
  guess: string | null;
}): Promise<void> {
  const supabase = getClient();
  if (!supabase) return;
  const { error } = await supabase.from("answer_log").insert(row);
  if (error) console.warn("answer_log insert failed", error.message);
}
