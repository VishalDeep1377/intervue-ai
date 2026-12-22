import { getAuthenticatedUser } from "@/lib/auth-guard";
import { createClient } from "@/lib/supabase/server";

export type RecentPracticeItem = {
  id: string;
  sessionType: string;
  status: string;
  durationMinutes: number;
  createdAt: string;
};

export type WorkspaceSummary = {
  source: "supabase" | "demo";
  authenticated: boolean;
  completedSessions: number;
  totalMinutes: number;
  planCompletionPct: number;
  activePlanTitle: string | null;
  recentSessions: RecentPracticeItem[];
  feedbackCount: number;
};

const EMPTY_DEMO_SUMMARY: WorkspaceSummary = {
  source: "demo",
  authenticated: false,
  completedSessions: 0,
  totalMinutes: 0,
  planCompletionPct: 0,
  activePlanTitle: null,
  recentSessions: [],
  feedbackCount: 0,
};

export async function getWorkspaceSummary(): Promise<WorkspaceSummary> {
  if (process.env.NEXT_PUBLIC_DEMO_MODE === "true") {
    return { ...EMPTY_DEMO_SUMMARY, authenticated: true };
  }

  const user = await getAuthenticatedUser();
  if (!user) {
    return EMPTY_DEMO_SUMMARY;
  }

  const supabase = await createClient();
  if (!supabase) {
    return EMPTY_DEMO_SUMMARY;
  }

  const [sessionsRes, plansRes, feedbackRes] = await Promise.all([
    supabase
      .from("practice_sessions")
      .select("id, session_type, status, duration_seconds, created_at")
      .eq("user_id", user.id)
      .order("created_at", { ascending: false })
      .limit(10),
    supabase
      .from("preparation_plans")
      .select("id, title, plan_items(status)")
      .eq("user_id", user.id)
      .eq("status", "active")
      .order("created_at", { ascending: false })
      .limit(1),
    supabase
      .from("feedback_reports")
      .select("id", { count: "exact", head: true })
      .eq("user_id", user.id),
  ]);

  const sessions = sessionsRes.data ?? [];
  const completedSessions = sessions.filter((s) => s.status === "completed").length;
  const totalSeconds = sessions.reduce(
    (sum, s) => sum + (typeof s.duration_seconds === "number" ? s.duration_seconds : 0),
    0
  );

  const activePlan = plansRes.data?.[0];
  const planItems = Array.isArray(activePlan?.plan_items) ? activePlan.plan_items : [];
  const completedItems = planItems.filter((item) => item.status === "completed").length;
  const planCompletionPct =
    planItems.length > 0 ? Math.round((completedItems / planItems.length) * 100) : 0;

  return {
    source: "supabase",
    authenticated: true,
    completedSessions,
    totalMinutes: Math.round(totalSeconds / 60),
    planCompletionPct,
    activePlanTitle: activePlan?.title ?? null,
    recentSessions: sessions.slice(0, 5).map((s) => ({
      id: s.id,
      sessionType: s.session_type,
      status: s.status,
      durationMinutes: Math.round((s.duration_seconds ?? 0) / 60),
      createdAt: s.created_at,
    })),
    feedbackCount: feedbackRes.count ?? 0,
  };
}
