import { createClient } from "@/lib/supabase/server";
export async function getAuthenticatedUser() {
  if (process.env.NEXT_PUBLIC_DEMO_MODE === "true") return { id: "demo-user", email: "demo@local.test" };
  const supabase = await createClient();
  if (!supabase) return null;
  const { data: { user }, error } = await supabase.auth.getUser();
  if (error || !user) return null;
  return user;
}
