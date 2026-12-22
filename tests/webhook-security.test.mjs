import assert from "node:assert/strict";
import { createHmac } from "node:crypto";
import { registerHooks } from "node:module";
import path from "node:path";
import test from "node:test";
import { pathToFileURL } from "node:url";

registerHooks({
  resolve(specifier, context, nextResolve) {
    if (specifier.startsWith("@/")) {
      const resolved = pathToFileURL(path.resolve(process.cwd(), `${specifier.slice(2)}.ts`)).href;
      return { url: resolved, shortCircuit: true };
    }
    return nextResolve(specifier, context);
  },
});

const { POST } = await import("../app/api/billing/webhook/route.ts");

function signBody(raw, secret) {
  return createHmac("sha256", secret).update(raw).digest("hex");
}

test("Razorpay webhook rejects invalid signature, invalid JSON, and amount mismatch", async () => {
  const prevSecret = process.env.RAZORPAY_WEBHOOK_SECRET;
  const prevReady = process.env.PAYMENTS_FULFILLMENT_READY;
  const prevUrl = process.env.NEXT_PUBLIC_SUPABASE_URL;
  const prevKey = process.env.SUPABASE_SERVICE_ROLE_KEY;

  process.env.RAZORPAY_WEBHOOK_SECRET = "test_webhook_secret";
  process.env.PAYMENTS_FULFILLMENT_READY = "true";
  process.env.NEXT_PUBLIC_SUPABASE_URL = "https://example.supabase.co";
  process.env.SUPABASE_SERVICE_ROLE_KEY = "test_service_role_key";

  try {
    // 1. Invalid signature -> 400
    const badSigReq = new Request("http://localhost:3000/api/billing/webhook", {
      method: "POST",
      headers: { "x-razorpay-signature": "invalid_sig" },
      body: JSON.stringify({ event: "payment.captured" }),
    });
    const badSigRes = await POST(badSigReq);
    assert.equal(badSigRes.status, 400);

    // 2. Valid signature + invalid JSON -> 400
    const rawInvalidJson = "{not-valid-json";
    const badJsonReq = new Request("http://localhost:3000/api/billing/webhook", {
      method: "POST",
      headers: { "x-razorpay-signature": signBody(rawInvalidJson, "test_webhook_secret") },
      body: rawInvalidJson,
    });
    const badJsonRes = await POST(badJsonReq);
    assert.equal(badJsonRes.status, 400);

    // 3. Valid signature + tampered payment amount -> 422 PAYMENT_VALIDATION_FAILED
    const tamperedPayload = JSON.stringify({
      event: "payment.captured",
      payload: {
        payment: {
          entity: {
            id: "pay_123",
            order_id: "order_123",
            amount: 100, // tampered (practice_1h costs 25900)
            currency: "INR",
            status: "captured",
            notes: { userId: "user-1", packageId: "practice_1h", credits: "1" },
          },
        },
      },
    });
    const tamperedReq = new Request("http://localhost:3000/api/billing/webhook", {
      method: "POST",
      headers: { "x-razorpay-signature": signBody(tamperedPayload, "test_webhook_secret") },
      body: tamperedPayload,
    });
    const tamperedRes = await POST(tamperedReq);
    assert.equal(tamperedRes.status, 422);
    const tamperedJson = await tamperedRes.json();
    assert.equal(tamperedJson.error.code, "PAYMENT_VALIDATION_FAILED");

    // 4. Valid signature + wrong currency or non-captured status -> 422 PAYMENT_VALIDATION_FAILED
    const wrongCurrencyPayload = JSON.stringify({
      event: "payment.captured",
      payload: {
        payment: {
          entity: {
            id: "pay_124",
            order_id: "order_124",
            amount: 25900,
            currency: "USD", // mismatch (expected INR)
            status: "captured",
            notes: { userId: "user-1", packageId: "practice_1h" },
          },
        },
      },
    });
    const wrongCurRes = await POST(
      new Request("http://localhost:3000/api/billing/webhook", {
        method: "POST",
        headers: { "x-razorpay-signature": signBody(wrongCurrencyPayload, "test_webhook_secret") },
        body: wrongCurrencyPayload,
      })
    );
    assert.equal(wrongCurRes.status, 422);
  } finally {
    process.env.RAZORPAY_WEBHOOK_SECRET = prevSecret;
    process.env.PAYMENTS_FULFILLMENT_READY = prevReady;
    process.env.NEXT_PUBLIC_SUPABASE_URL = prevUrl;
    process.env.SUPABASE_SERVICE_ROLE_KEY = prevKey;
  }
});
