import { z } from "zod";
import { generateStarFeedback } from "@/lib/ai/provider";
import { jsonError } from "@/lib/utils";
import { getAuthenticatedUser } from "@/lib/auth-guard";
import { checkOriginGuard, checkRateLimitGuard } from "@/lib/security/route-guard";
import { createClient } from "@/lib/supabase/server";
const Body = z.object({ question: z.string().min(5).max(1000), answer: z.string().min(20).max(12000) });
export async function POST(request: Request) {
 try {
  const originError = checkOriginGuard(request);
  if (originError) return originError;
  const user = await getAuthenticatedUser();
  if (!user) return jsonError("UNAUTHENTICATED", "Sign in to use interview coaching.", 401);
  const rlError = await checkRateLimitGuard(`ai_feedback:${user.id}`, 15, 60_000);
  if (rlError) return rlError;
  const parsed = Body.safeParse(await request.json());
  if (!parsed.success) return jsonError("VALIDATION_ERROR", "Provide a question and an answer of at least 20 characters.", 422);
  const result = await generateStarFeedback(parsed.data);
  let savedReportId: string | null = null;
  if (process.env.NEXT_PUBLIC_DEMO_MODE !== "true") {
   const supabase = await createClient();
   if (!supabase) return jsonError("DATABASE_NOT_CONFIGURED", "Database connection is not configured.", 503);
   const { data: session, error: sessionError } = await supabase.from("practice_sessions").insert({ user_id: user.id, session_type: "star_practice", status: "completed", configuration: { question: parsed.data.question }, started_at: new Date().toISOString(), completed_at: new Date().toISOString() }).select("id").single();
   if (sessionError || !session) return jsonError("PRACTICE_SAVE_FAILED", "Feedback was generated but the practice session could not be saved.", 500);
   const { data: responseRow, error: responseError } = await supabase.from("responses").insert({ session_id: session.id, user_id: user.id, sequence_number: 1, response_text: parsed.data.answer }).select("id").single();
   if (responseError || !responseRow) return jsonError("PRACTICE_SAVE_FAILED", "Feedback was generated but the answer could not be saved.", 500);
   const { data: report, error: reportError } = await supabase.from("feedback_reports").insert({ user_id: user.id, session_id: session.id, response_id: responseRow.id, status: "completed", summary: result.feedback.summary, strengths: result.feedback.strengths, improvements: result.feedback.improvements, rubric_results: result.feedback.rubricResults, next_steps: result.feedback.nextSteps, uncertainties: result.feedback.uncertainties, ai_metadata: { mode: result.mode, model: process.env.AI_MODEL || "demo-heuristic", promptVersion: "star-coach-v1" } }).select("id").single();
   if (reportError || !report) return jsonError("PRACTICE_SAVE_FAILED", "Feedback was generated but the report could not be saved.", 500);
   savedReportId = report.id;
  }
  return Response.json({ data: { ...result, savedReportId } });
 } catch (error) {
  const message = error instanceof Error ? error.message : "Feedback could not be generated.";
  return jsonError("AI_FEEDBACK_FAILED", message, 502);
 }
}
