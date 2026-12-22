import { createHash, createHmac, timingSafeEqual } from "crypto";
import { createClient } from "@supabase/supabase-js";
import { BILLING_PACKAGES } from "@/lib/billing/packages";

export async function POST(request: Request) {
  const secret = process.env.RAZORPAY_WEBHOOK_SECRET;
  if (!secret) {
    return Response.json({ error: { code: "WEBHOOK_NOT_CONFIGURED" } }, { status: 503 });
  }

  const raw = await request.text();
  const signature = request.headers.get("x-razorpay-signature") || "";
  const expected = createHmac("sha256", secret).update(raw).digest("hex");
  const a = Buffer.from(signature);
  const b = Buffer.from(expected);
  if (a.length !== b.length || !timingSafeEqual(a, b)) {
    return Response.json({ error: { code: "INVALID_SIGNATURE" } }, { status: 400 });
  }

  let event: Record<string, unknown>;
  try {
    event = JSON.parse(raw) as Record<string, unknown>;
  } catch {
    return Response.json({ error: { code: "INVALID_PAYLOAD" } }, { status: 400 });
  }

  const eventId =
    request.headers.get("x-razorpay-event-id") ||
    createHash("sha256").update(raw).digest("hex");
  const payloadHash = createHash("sha256").update(raw).digest("hex");

  if (process.env.PAYMENTS_FULFILLMENT_READY !== "true") {
    return Response.json({
      received: true,
      eventId,
      eventType: event.event,
      fulfillment: "pending_fulfillment_readiness_flag",
    });
  }

  const supabaseUrl = process.env.NEXT_PUBLIC_SUPABASE_URL;
  const serviceKey = process.env.SUPABASE_SERVICE_ROLE_KEY;
  if (!supabaseUrl || !serviceKey) {
    return Response.json({ error: { code: "DATABASE_NOT_CONFIGURED" } }, { status: 503 });
  }

  const admin = createClient(supabaseUrl, serviceKey, { auth: { persistSession: false } });
  const entity = (
    (event.payload as Record<string, unknown> | undefined)?.payment as
      | Record<string, unknown>
      | undefined
  )?.entity as Record<string, unknown> | undefined;
  const notes = (entity?.notes as Record<string, unknown> | undefined) ?? {};

  if (event.event === "payment.captured" && entity && notes.userId && notes.packageId) {
    const pkg = BILLING_PACKAGES[String(notes.packageId)];
    const paidAmount = Number(entity.amount || 0);
    const paidCurrency = String(entity.currency || "");
    if (!pkg || paidAmount !== pkg.amount || paidCurrency !== pkg.currency || entity.status !== "captured") {
      return Response.json(
        { error: { code: "PAYMENT_VALIDATION_FAILED", message: "Payment amount or package mismatch." } },
        { status: 422 }
      );
    }

    const { data, error } = await admin.rpc("fulfill_razorpay_payment", {
      p_provider_event_id: eventId,
      p_event_type: String(event.event),
      p_payload_hash: payloadHash,
      p_user_id: String(notes.userId),
      p_provider_payment_id: String(entity.id || ""),
      p_provider_order_id: String(entity.order_id || ""),
      p_package_id: String(notes.packageId),
      p_amount_minor: pkg.amount,
      p_currency: pkg.currency,
      p_credits: pkg.credits,
    });
    if (error) {
      return Response.json({ error: { code: "FULFILLMENT_FAILED" } }, { status: 500 });
    }
    return Response.json({ received: true, eventId, result: data });
  }

  return Response.json({ received: true, eventId, eventType: event.event, fulfillment: "ignored_event" });
}
