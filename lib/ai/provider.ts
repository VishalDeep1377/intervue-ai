import { z } from "zod";
const FeedbackSchema = z.object({
 summary: z.string().max(1200),
 strengths: z.array(z.object({ observation: z.string(), evidence: z.string().nullable() })).max(6),
 improvements: z.array(z.object({ gap: z.string(), suggestion: z.string() })).max(6),
 rubricResults: z.array(z.object({ criterion: z.string(), level: z.enum(["present","partial","missing"]), rationale: z.string(), evidence: z.string().nullable() })).max(8),
 nextSteps: z.array(z.string()).max(5),
 uncertainties: z.array(z.string()).max(5)
});
export type Feedback = z.infer<typeof FeedbackSchema>;
function demoFeedback(answer: string): Feedback {
 const lower = answer.toLowerCase();
 const hasSituation = /when|during|project|team|at my|in my/.test(lower);
 const hasAction = /i (built|created|led|implemented|analysed|analyzed|fixed|designed|worked|decided|communicated)/.test(lower);
 const hasResult = /result|improved|reduced|increased|delivered|completed|learned|achieved/.test(lower);
 return {
  summary: "This is a practice-only coaching estimate. Your response has been reviewed for structure and clarity; add specific evidence where it is missing.",
  strengths: hasAction ? [{ observation: "You describe an action you personally took.", evidence: answer.slice(0,180) }] : [{ observation: "You have started explaining your experience.", evidence: answer.slice(0,140) || null }],
  improvements: [
   ...(!hasSituation ? [{ gap: "The situation is not sufficiently clear.", suggestion: "Add one or two sentences describing the context and why it mattered." }] : []),
   ...(!hasAction ? [{ gap: "Your personal contribution is difficult to identify.", suggestion: "Use clear first-person statements to explain the decisions and actions you took." }] : []),
   ...(!hasResult ? [{ gap: "The outcome is missing or unclear.", suggestion: "Explain what changed. Add a metric only if you can verify it." }] : []),
   { gap: "Specificity can improve credibility.", suggestion: "Include a concrete example and explain the reasoning behind your choices." }
  ].slice(0,5),
  rubricResults: [
   { criterion:"Situation", level:hasSituation?"present":"missing", rationale:hasSituation?"Some context is present.":"The context is not explicit.", evidence:hasSituation?answer.slice(0,120):null },
   { criterion:"Task", level:/responsib|task|goal|needed to|asked me/.test(lower)?"present":"partial", rationale:"Make your responsibility and success criteria explicit.", evidence:null },
   { criterion:"Action", level:hasAction?"present":"partial", rationale:"Describe your own actions and decisions.", evidence:hasAction?answer.slice(0,140):null },
   { criterion:"Result", level:hasResult?"present":"missing", rationale:"State a verifiable outcome or learning.", evidence:null }
  ],
  nextSteps:["Rewrite the answer in four short STAR sections.","Make your individual contribution explicit.","Add a result only when it is accurate and supportable."],
  uncertainties:["Demo feedback uses simple text heuristics, not an AI model or human assessment.","This output is for practice and is not a hiring prediction."]
 };
}
export async function generateStarFeedback(input: { question: string; answer: string }): Promise<{ feedback: Feedback; mode: "demo"|"provider" }> {
 const apiKey = process.env.AI_API_KEY;
 if (!apiKey) return { feedback: demoFeedback(input.answer), mode: "demo" };
 const base = (process.env.AI_BASE_URL || "https://api.openai.com/v1").replace(/\/$/, "");
 const response = await fetch(`${base}/chat/completions`, {
  method:"POST", headers:{"Authorization":`Bearer ${apiKey}`,"Content-Type":"application/json"},
  body:JSON.stringify({ model:process.env.AI_MODEL || "gpt-4o-mini", temperature:0.2, response_format:{type:"json_object"}, messages:[
   { role:"system", content:"You are an ethical interview coach for practice sessions. Evaluate only the supplied candidate answer. Never invent achievements, metrics, employers, projects or facts. Separate observed evidence from suggestions. Return JSON with summary, strengths[{observation,evidence}], improvements[{gap,suggestion}], rubricResults[{criterion,level:present|partial|missing,rationale,evidence}], nextSteps[string[]], uncertainties[string[]]. Do not estimate hiring probability." },
   { role:"user", content:`Question: ${input.question}\nCandidate answer: ${input.answer}` }
  ]})
 });
 if (!response.ok) throw new Error(`AI provider request failed (${response.status}).`);
 const data = await response.json();
 const content = data?.choices?.[0]?.message?.content;
 if (typeof content !== "string") throw new Error("AI provider returned an empty response.");
 const parsed = FeedbackSchema.parse(JSON.parse(content));
 return { feedback: parsed, mode:"provider" };
}
