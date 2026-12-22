const localBuckets = new Map<string, { count: number; resetAt: number }>();

export type RateLimitResult = {
  allowed: boolean;
  unavailable?: boolean;
  retryAfterSeconds: number;
};

function isProductionEnv(): boolean {
  return process.env.ENVIRONMENT === "production" || process.env.NODE_ENV === "production";
}

export function resetLocalRateLimitsForTests(): void {
  localBuckets.clear();
}

export async function checkRateLimit(
  key: string,
  limit: number,
  windowMs = 60_000
): Promise<RateLimitResult> {
  const restUrl = process.env.UPSTASH_REDIS_REST_URL?.replace(/\/$/, "");
  const restToken = process.env.UPSTASH_REDIS_REST_TOKEN;
  const prod = isProductionEnv();

  if (restUrl && restToken) {
    const redisKey = `intervue:next_rl:${key}`;
    try {
      const res = await fetch(`${restUrl}/pipeline`, {
        method: "POST",
        headers: {
          Authorization: `Bearer ${restToken}`,
          "Content-Type": "application/json",
        },
        body: JSON.stringify([
          ["INCR", redisKey],
          ["PEXPIRE", redisKey, String(windowMs), "NX"],
          ["PTTL", redisKey],
        ]),
        signal: AbortSignal.timeout(1500),
      });

      if (!res.ok) {
        throw new Error(`Redis REST status ${res.status}`);
      }

      const data = (await res.json()) as Array<{ result?: number }>;
      const count = Number(data?.[0]?.result ?? 0);
      const pttl = Number(data?.[2]?.result ?? windowMs);
      const retryAfterSeconds = Math.max(1, Math.ceil((pttl > 0 ? pttl : windowMs) / 1000));

      return {
        allowed: count <= limit,
        retryAfterSeconds: count <= limit ? 0 : retryAfterSeconds,
      };
    } catch {
      if (prod) {
        return { allowed: false, unavailable: true, retryAfterSeconds: 60 };
      }
    }
  } else if (prod) {
    return { allowed: false, unavailable: true, retryAfterSeconds: 60 };
  }

  const now = Date.now();
  const entry = localBuckets.get(key);
  if (!entry || now > entry.resetAt) {
    localBuckets.set(key, { count: 1, resetAt: now + windowMs });
    return { allowed: true, retryAfterSeconds: 0 };
  }
  entry.count += 1;
  if (entry.count > limit) {
    return {
      allowed: false,
      retryAfterSeconds: Math.max(1, Math.ceil((entry.resetAt - now) / 1000)),
    };
  }
  return { allowed: true, retryAfterSeconds: 0 };
}
