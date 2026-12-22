import { z } from "zod";
import { jsonError } from "@/lib/utils";
import { getAuthenticatedUser } from "@/lib/auth-guard";
import { checkOriginGuard, checkRateLimitGuard } from "@/lib/security/route-guard";
import { createClient } from "@/lib/supabase/server";
const Body = z.object({ role: z.string().min(2).max(100), level: z.enum(["student","early_career","experienced"]), focus: z.array(z.string().max(60)).max(8).default([]), minutesPerDay: z.number().int().min(10).max(300).default(45) });
export async function POST(request: Request) {
 const originError = checkOriginGuard(request);
 if (originError) return originError;
 const user = await getAuthenticatedUser();
 if (!user) return jsonError("UNAUTHENTICATED", "Sign in to generate a preparation plan.", 401);
 const rlError = await checkRateLimitGuard(`plan_gen:${user.id}`, 10, 60_000);
 if (rlError) return rlError;
 const parsed = Body.safeParse(await request.json().catch(() => null));
 if (!parsed.success) return jsonError("VALIDATION_ERROR", "Invalid preparation plan inputs.", 422);
 const { role, level, focus, minutesPerDay } = parsed.data;
 const tasks = [
  { day:1, title:"Baseline and role expectations", detail:`List the core skills expected for ${role}; identify your strongest and weakest areas.`, minutes:minutesPerDay },
  { day:2, title:"Core technical foundations", detail:`Review one high-priority concept for ${role} and explain it aloud in your own words.`, minutes:minutesPerDay },
  { day:3, title:"Problem-solving practice", detail:"Solve one appropriately difficult problem. Explain complexity and edge cases.", minutes:minutesPerDay },
  { day:4, title:"Behavioral story practice", detail:"Draft one STAR answer using only accurate personal experience.", minutes:minutesPerDay },
  { day:5, title:"Role-focused mock interview", detail:"Complete a short mock interview and review evidence-linked feedback.", minutes:minutesPerDay },
  { day:6, title:"Targeted improvement", detail:"Repeat the weakest topic from your feedback report.", minutes:minutesPerDay },
  { day:7, title:"Review and reflect", detail:"Compare attempts using the same rubric and set the next weekly goal.", minutes:minutesPerDay }
 ];
 if (process.env.NEXT_PUBLIC_DEMO_MODE !== "true") {
  const supabase = await createClient();
  if (!supabase) return jsonError("DATABASE_NOT_CONFIGURED", "Database connection is not configured.", 503);
  await supabase.from("target_roles").update({ is_primary: false }).eq("user_id", user.id).eq("is_primary", true);
  const { data: targetRole, error: roleError } = await supabase.from("target_roles").insert({ user_id: user.id, role_title: role, seniority: level, is_primary: true }).select("id").single();
  if (roleError || !targetRole) return jsonError("PLAN_SAVE_FAILED", "Could not save target role.", 500);
  const { data: plan, error: planError } = await supabase.from("preparation_plans").insert({ user_id: user.id, target_role_id: targetRole.id, title: `${role} preparation plan`, status: "active", generation_metadata: { source: "starter_template", focus, minutesPerDay } }).select("id").single();
  if (planError || !plan) return jsonError("PLAN_SAVE_FAILED", "Could not save preparation plan.", 500);
  const { error: itemsError } = await supabase.from("plan_items").insert(tasks.map(t => ({ plan_id: plan.id, title: t.title, description: t.detail, activity_type: "practice_question", topic: focus[0] || "general", sort_order: t.day })));
  if (itemsError) return jsonError("PLAN_SAVE_FAILED", "Plan created but activities could not be saved. Contact support before retrying.", 500);
 }
 return Response.json({ data:{ role, level, focus, tasks, note:"Starter plan: refine it after a baseline assessment. It is not a prediction of hiring outcomes." } });
}
