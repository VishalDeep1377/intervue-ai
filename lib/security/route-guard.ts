import { checkRateLimit } from "../rate-limit";
import { validateTrustedOrigin } from "./origin";

export function checkOriginGuard(request: Request): Response | null {
  const originCheck = validateTrustedOrigin(request);
  if (!originCheck.ok) {
    return Response.json(
      { error: { code: originCheck.code, message: originCheck.message } },
      { status: 403 }
    );
  }
  return null;
}

export async function checkRateLimitGuard(
  key: string,
  limit: number,
  windowMs = 60_000
): Promise<Response | null> {
  const rl = await checkRateLimit(key, limit, windowMs);
  if (rl.unavailable) {
    return Response.json(
      { error: { code: "RATE_LIMITER_UNAVAILABLE", message: "Rate-limiting service unavailable." } },
      { status: 503 }
    );
  }
  if (!rl.allowed) {
    return Response.json(
      { error: { code: "RATE_LIMIT_EXCEEDED", message: "Too many requests. Please wait a moment." } },
      { status: 429, headers: { "Retry-After": String(rl.retryAfterSeconds) } }
    );
  }
  return null;
}
