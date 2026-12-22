import assert from "node:assert/strict";
import { registerHooks } from "node:module";
import path from "node:path";
import test from "node:test";
import { fileURLToPath, pathToFileURL } from "node:url";

registerHooks({
  resolve(specifier, context, nextResolve) {
    if (specifier.startsWith("@/")) {
      const resolved = pathToFileURL(path.resolve(process.cwd(), `${specifier.slice(2)}.ts`)).href;
      return { url: resolved, shortCircuit: true };
    }
    if (
      (specifier.startsWith("./") || specifier.startsWith("../")) &&
      !specifier.endsWith(".ts") &&
      !specifier.endsWith(".js") &&
      !specifier.endsWith(".mjs") &&
      context.parentURL?.endsWith(".ts")
    ) {
      const parentDir = path.dirname(fileURLToPath(context.parentURL));
      const resolved = pathToFileURL(path.resolve(parentDir, `${specifier}.ts`)).href;
      return { url: resolved, shortCircuit: true };
    }
    return nextResolve(specifier, context);
  },
});

const { checkRateLimit, resetLocalRateLimitsForTests } = await import("../lib/rate-limit.ts");
const { validateTrustedOrigin } = await import("../lib/security/origin.ts");
const { checkOriginGuard, checkRateLimitGuard } = await import("../lib/security/route-guard.ts");

test("Origin validation allows trusted origins and rejects untrusted, malformed, and missing-in-prod", () => {
  const prevEnv = process.env.ENVIRONMENT;
  const prevNodeEnv = process.env.NODE_ENV;
  const prevAllowed = process.env.ALLOWED_ORIGINS;
  const prevAppUrl = process.env.NEXT_PUBLIC_APP_URL;

  try {
    process.env.ENVIRONMENT = "production";
    process.env.ALLOWED_ORIGINS = "https://app.intervue.example";
    process.env.NEXT_PUBLIC_APP_URL = "https://app.intervue.example";

    // Trusted origin
    const okReq = new Request("https://app.intervue.example/api/ai/feedback", {
      method: "POST",
      headers: { origin: "https://app.intervue.example", "x-forwarded-host": "evil.example" },
    });
    assert.equal(validateTrustedOrigin(okReq).ok, true);
    assert.equal(checkOriginGuard(okReq), null);

    // Untrusted origin
    const badReq = new Request("https://app.intervue.example/api/ai/feedback", {
      method: "POST",
      headers: { origin: "https://evil.example" },
    });
    assert.equal(validateTrustedOrigin(badReq).ok, false);
    assert.equal(checkOriginGuard(badReq)?.status, 403);

    // Malformed origin
    const malformedReq = new Request("https://app.intervue.example/api/ai/feedback", {
      method: "POST",
      headers: { origin: "not-a-valid-url" },
    });
    assert.equal(validateTrustedOrigin(malformedReq).ok, false);
    assert.equal(checkOriginGuard(malformedReq)?.status, 403);

    // Missing origin in production -> 403 ORIGIN_REQUIRED
    const missingReq = new Request("https://app.intervue.example/api/ai/feedback", {
      method: "POST",
    });
    const missingRes = validateTrustedOrigin(missingReq);
    assert.equal(missingRes.ok, false);
    assert.equal(missingRes.code, "ORIGIN_REQUIRED");
    assert.equal(checkOriginGuard(missingReq)?.status, 403);

    // Missing origin with cross-site sec-fetch-site -> rejected
    const crossSiteReq = new Request("https://app.intervue.example/api/ai/feedback", {
      method: "POST",
      headers: { "sec-fetch-site": "cross-site" },
    });
    assert.equal(validateTrustedOrigin(crossSiteReq).ok, false);
  } finally {
    process.env.ENVIRONMENT = prevEnv;
    process.env.NODE_ENV = prevNodeEnv;
    process.env.ALLOWED_ORIGINS = prevAllowed;
    process.env.NEXT_PUBLIC_APP_URL = prevAppUrl;
  }
});

test("Distributed rate limiter enforces atomic concurrent limits and fails closed in production", async () => {
  const prevEnv = process.env.ENVIRONMENT;
  const prevUrl = process.env.UPSTASH_REDIS_REST_URL;
  const prevToken = process.env.UPSTASH_REDIS_REST_TOKEN;
  const prevFetch = globalThis.fetch;

  resetLocalRateLimitsForTests();

  try {
    // 1. Production with missing Redis REST config -> fail closed (503)
    process.env.ENVIRONMENT = "production";
    delete process.env.UPSTASH_REDIS_REST_URL;
    delete process.env.UPSTASH_REDIS_REST_TOKEN;

    const missingRes = await checkRateLimitGuard("ai_feedback:u1", 5, 60_000);
    assert.equal(missingRes?.status, 503);

    // 2. Concurrent requests against simulated distributed Redis REST pipeline
    process.env.UPSTASH_REDIS_REST_URL = "https://mock-upstash.example";
    process.env.UPSTASH_REDIS_REST_TOKEN = "mock-token";
    const store = new Map();

    globalThis.fetch = async () => {
      const nextCount = (store.get("k") || 0) + 1;
      store.set("k", nextCount);
      return new Response(
        JSON.stringify([{ result: nextCount }, { result: 1 }, { result: 55000 }]),
        { status: 200, headers: { "Content-Type": "application/json" } }
      );
    };

    const results = await Promise.all(
      Array.from({ length: 6 }, () => checkRateLimit("concurrent:u1", 4, 60_000))
    );
    const allowedCount = results.filter((r) => r.allowed).length;
    const blockedCount = results.filter((r) => !r.allowed && !r.unavailable).length;
    assert.equal(allowedCount, 4);
    assert.equal(blockedCount, 2);

    // 3. Redis outage in production -> fail closed (503)
    globalThis.fetch = async () => {
      throw new Error("Connection refused");
    };
    const outageRes = await checkRateLimitGuard("ai_feedback:u1", 5, 60_000);
    assert.equal(outageRes?.status, 503);
  } finally {
    globalThis.fetch = prevFetch;
    process.env.ENVIRONMENT = prevEnv;
    if (prevUrl === undefined) delete process.env.UPSTASH_REDIS_REST_URL;
    else process.env.UPSTASH_REDIS_REST_URL = prevUrl;
    if (prevToken === undefined) delete process.env.UPSTASH_REDIS_REST_TOKEN;
    else process.env.UPSTASH_REDIS_REST_TOKEN = prevToken;
  }
});
