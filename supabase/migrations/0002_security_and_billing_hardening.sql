-- Phase 7 Security & Billing Hardening Migration
-- Fixes missing RLS on audit_events, adds webhook idempotency table,
-- and provides transactional idempotent payment credit fulfillment.

-- 1. Enable RLS on audit_events (service-role only; no client read/write policies)
alter table public.audit_events enable row level security;

-- 2. Immutable webhook event log for idempotency & replay protection
create table if not exists public.billing_webhook_events (
  id uuid primary key default gen_random_uuid(),
  provider text not null,
  provider_event_id text not null,
  event_type text not null,
  payload_hash text not null,
  processed_at timestamptz not null default now(),
  unique (provider, provider_event_id)
);

alter table public.billing_webhook_events enable row level security;

-- 3. Transactional idempotent Razorpay credit fulfillment RPC
create or replace function public.fulfill_razorpay_payment(
  p_provider_event_id text,
  p_event_type text,
  p_payload_hash text,
  p_user_id uuid,
  p_provider_payment_id text,
  p_provider_order_id text,
  p_package_id text,
  p_amount_minor bigint,
  p_currency char(3),
  p_credits integer
)
returns jsonb
language plpgsql
security definer
set search_path = public
as $$
declare
  v_payment_id uuid;
  v_inserted_event uuid;
begin
  if p_credits <= 0 then
    raise exception 'Credits must be positive';
  end if;

  insert into public.billing_webhook_events (provider, provider_event_id, event_type, payload_hash)
  values ('razorpay', p_provider_event_id, p_event_type, p_payload_hash)
  on conflict (provider, provider_event_id) do nothing
  returning id into v_inserted_event;

  if v_inserted_event is null then
    return jsonb_build_object('status', 'duplicate_ignored');
  end if;

  insert into public.payments (
    user_id, provider, provider_payment_id, provider_order_id,
    package_id, amount_minor, currency, status, idempotency_key
  )
  values (
    p_user_id, 'razorpay', p_provider_payment_id, p_provider_order_id,
    p_package_id, p_amount_minor, p_currency, 'succeeded', p_provider_event_id
  )
  on conflict (provider, provider_payment_id) where provider_payment_id is not null
  do update set status = 'succeeded', updated_at = now()
  returning id into v_payment_id;

  insert into public.credit_ledger_entries (
    user_id, payment_id, entry_type, units_delta,
    reference_type, reference_id, idempotency_key, description
  )
  values (
    p_user_id, v_payment_id, 'purchase', p_credits,
    'razorpay_payment', p_provider_payment_id, p_provider_event_id,
    format('Purchased %s credits (%s)', p_credits, p_package_id)
  )
  on conflict (idempotency_key) do nothing;

  return jsonb_build_object('status', 'fulfilled', 'payment_id', v_payment_id);
end;
$$;

revoke all on function public.fulfill_razorpay_payment(text, text, text, uuid, text, text, text, bigint, char, integer) from public, anon, authenticated;
