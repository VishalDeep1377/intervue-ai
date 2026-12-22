-- Intervue AI initial schema. Run in Supabase SQL Editor after reviewing.
create extension if not exists pgcrypto;

create table if not exists public.profiles (
  id uuid primary key references auth.users(id) on delete cascade,
  display_name text,
  experience_level text check (experience_level in ('student','early_career','experienced')),
  preferred_language text not null default 'en',
  skills jsonb not null default '[]'::jsonb,
  preparation_preferences jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);
create table if not exists public.target_roles (
  id uuid primary key default gen_random_uuid(), user_id uuid not null references auth.users(id) on delete cascade,
  role_title text not null, seniority text, domain text, target_interview_date date, is_primary boolean not null default false,
  created_at timestamptz not null default now(), updated_at timestamptz not null default now()
);
create unique index if not exists one_primary_role_per_user on public.target_roles(user_id) where is_primary = true;
create table if not exists public.preparation_plans (
  id uuid primary key default gen_random_uuid(), user_id uuid not null references auth.users(id) on delete cascade,
  target_role_id uuid references public.target_roles(id) on delete set null, title text not null, status text not null default 'draft' check(status in ('draft','active','completed','archived')),
  plan_version integer not null default 1, generation_metadata jsonb not null default '{}'::jsonb, created_at timestamptz not null default now(), updated_at timestamptz not null default now()
);
create table if not exists public.plan_items (
  id uuid primary key default gen_random_uuid(), plan_id uuid not null references public.preparation_plans(id) on delete cascade,
  title text not null, description text, activity_type text not null default 'practice_question', topic text not null,
  priority integer not null default 3 check(priority between 1 and 5), status text not null default 'pending' check(status in ('pending','in_progress','completed','skipped')),
  due_at timestamptz, sort_order integer not null default 0, created_at timestamptz not null default now(), updated_at timestamptz not null default now()
);
create table if not exists public.questions (
  id uuid primary key default gen_random_uuid(), slug text not null unique, title text not null, prompt text not null,
  category text not null check(category in ('behavioral','technical','system_design','role_specific')),
  topic text not null, difficulty text not null check(difficulty in ('beginner','intermediate','advanced')),
  role_tags jsonb not null default '[]'::jsonb, is_published boolean not null default false, content_version integer not null default 1,
  created_at timestamptz not null default now(), updated_at timestamptz not null default now()
);
create table if not exists public.rubrics (
  id uuid primary key default gen_random_uuid(), name text not null, category text not null, version integer not null,
  scale_definition jsonb not null, is_active boolean not null default false, created_at timestamptz not null default now(), unique(name,version)
);
create table if not exists public.rubric_criteria (
  id uuid primary key default gen_random_uuid(), rubric_id uuid not null references public.rubrics(id) on delete restrict,
  key text not null, label text not null, description text not null, weight numeric(6,3) not null default 1, sort_order integer not null default 0, unique(rubric_id,key)
);
create table if not exists public.practice_sessions (
  id uuid primary key default gen_random_uuid(), user_id uuid not null references auth.users(id) on delete cascade,
  session_type text not null check(session_type in ('star_practice','technical_practice','mock_interview')),
  target_role_id uuid references public.target_roles(id) on delete set null,
  status text not null default 'created' check(status in ('created','in_progress','paused','completed','abandoned','failed')),
  configuration jsonb not null default '{}'::jsonb, started_at timestamptz, completed_at timestamptz, duration_seconds integer,
  created_at timestamptz not null default now(), updated_at timestamptz not null default now()
);
create table if not exists public.responses (
  id uuid primary key default gen_random_uuid(), session_id uuid not null references public.practice_sessions(id) on delete cascade,
  user_id uuid not null references auth.users(id) on delete cascade, question_id uuid references public.questions(id) on delete set null,
  sequence_number integer not null, response_text text not null, response_metadata jsonb not null default '{}'::jsonb,
  submitted_at timestamptz not null default now(), edited_at timestamptz, unique(session_id,sequence_number)
);
create table if not exists public.feedback_reports (
  id uuid primary key default gen_random_uuid(), user_id uuid not null references auth.users(id) on delete cascade,
  session_id uuid not null references public.practice_sessions(id) on delete cascade, response_id uuid references public.responses(id) on delete cascade,
  rubric_id uuid references public.rubrics(id) on delete set null, status text not null default 'pending' check(status in ('pending','completed','failed')),
  summary text, strengths jsonb not null default '[]'::jsonb, improvements jsonb not null default '[]'::jsonb,
  rubric_results jsonb not null default '[]'::jsonb, next_steps jsonb not null default '[]'::jsonb, uncertainties jsonb not null default '[]'::jsonb,
  ai_metadata jsonb not null default '{}'::jsonb, created_at timestamptz not null default now(), updated_at timestamptz not null default now()
);
create table if not exists public.payments (
  id uuid primary key default gen_random_uuid(), user_id uuid not null references auth.users(id) on delete cascade,
  provider text not null, provider_payment_id text, provider_order_id text, package_id text not null,
  amount_minor bigint not null check(amount_minor>=0), currency char(3) not null,
  status text not null default 'created' check(status in ('created','pending','succeeded','failed','refunded','partially_refunded')),
  idempotency_key text unique, created_at timestamptz not null default now(), updated_at timestamptz not null default now()
);
create unique index if not exists unique_provider_payment on public.payments(provider,provider_payment_id) where provider_payment_id is not null;
create table if not exists public.credit_ledger_entries (
  id uuid primary key default gen_random_uuid(), user_id uuid not null references auth.users(id) on delete cascade,
  payment_id uuid references public.payments(id) on delete restrict, entry_type text not null check(entry_type in ('grant','purchase','debit','refund','adjustment','expiry')),
  units_delta integer not null, reference_type text, reference_id text, idempotency_key text unique, description text not null,
  created_at timestamptz not null default now()
);
create table if not exists public.consent_records (
  id uuid primary key default gen_random_uuid(), user_id uuid not null references auth.users(id) on delete cascade,
  feature text not null, purpose text not null, policy_version text not null, granted_at timestamptz, withdrawn_at timestamptz,
  session_id uuid references public.practice_sessions(id) on delete set null, metadata jsonb not null default '{}'::jsonb
);
create table if not exists public.audit_events (
  id uuid primary key default gen_random_uuid(), actor_user_id uuid references auth.users(id) on delete set null,
  event_type text not null, resource_type text not null, resource_id text, correlation_id text, metadata jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default now()
);
create table if not exists public.support_requests (
  id uuid primary key default gen_random_uuid(), user_id uuid references auth.users(id) on delete set null,
  category text not null, subject text not null, message text not null,
  status text not null default 'open' check(status in ('open','in_progress','resolved','closed')),
  created_at timestamptz not null default now(), updated_at timestamptz not null default now()
);


create or replace function public.handle_new_user()
returns trigger language plpgsql security definer set search_path = public as $$
begin
  insert into public.profiles(id, display_name) values (new.id, coalesce(new.raw_user_meta_data->>'full_name', split_part(new.email,'@',1)))
  on conflict (id) do nothing;
  return new;
end;
$$;
drop trigger if exists on_auth_user_created on auth.users;
create trigger on_auth_user_created after insert on auth.users for each row execute procedure public.handle_new_user();

-- Row-level security: candidates can only access their own records.
alter table public.profiles enable row level security;
alter table public.target_roles enable row level security;
alter table public.preparation_plans enable row level security;
alter table public.plan_items enable row level security;
alter table public.practice_sessions enable row level security;
alter table public.responses enable row level security;
alter table public.feedback_reports enable row level security;
alter table public.payments enable row level security;
alter table public.credit_ledger_entries enable row level security;
alter table public.consent_records enable row level security;
alter table public.support_requests enable row level security;
alter table public.questions enable row level security;
alter table public.rubrics enable row level security;
alter table public.rubric_criteria enable row level security;

create policy "profile owner read" on public.profiles for select using (auth.uid()=id);
create policy "profile owner insert" on public.profiles for insert with check (auth.uid()=id);
create policy "profile owner update" on public.profiles for update using (auth.uid()=id) with check (auth.uid()=id);
create policy "role owner all" on public.target_roles for all using (auth.uid()=user_id) with check (auth.uid()=user_id);
create policy "plan owner all" on public.preparation_plans for all using (auth.uid()=user_id) with check (auth.uid()=user_id);
create policy "plan item owner all" on public.plan_items for all using (exists(select 1 from public.preparation_plans p where p.id=plan_id and p.user_id=auth.uid())) with check (exists(select 1 from public.preparation_plans p where p.id=plan_id and p.user_id=auth.uid()));
create policy "session owner all" on public.practice_sessions for all using (auth.uid()=user_id) with check (auth.uid()=user_id);
create policy "response owner all" on public.responses for all using (auth.uid()=user_id and exists(select 1 from public.practice_sessions s where s.id=session_id and s.user_id=auth.uid())) with check (auth.uid()=user_id and exists(select 1 from public.practice_sessions s where s.id=session_id and s.user_id=auth.uid()));
create policy "feedback owner read" on public.feedback_reports for select using (auth.uid()=user_id and exists(select 1 from public.practice_sessions s where s.id=session_id and s.user_id=auth.uid()));
create policy "payment owner read" on public.payments for select using (auth.uid()=user_id);
create policy "ledger owner read" on public.credit_ledger_entries for select using (auth.uid()=user_id);
create policy "consent owner all" on public.consent_records for all using (auth.uid()=user_id) with check (auth.uid()=user_id);
create policy "support owner read" on public.support_requests for select using (auth.uid()=user_id);
create policy "support owner create" on public.support_requests for insert with check (auth.uid()=user_id);
create policy "published questions readable" on public.questions for select using (is_published=true);
create policy "active rubrics readable" on public.rubrics for select using (is_active=true);
create policy "criteria for active rubrics readable" on public.rubric_criteria for select using (exists(select 1 from public.rubrics r where r.id=rubric_id and r.is_active=true));

insert into public.questions(slug,title,prompt,category,topic,difficulty,is_published) values
('array-vs-linked-list','Explain the difference between an array and a linked list.','Explain memory layout, access, insertion and deletion trade-offs. Give a practical example.','technical','Data Structures','beginner',true),
('first-non-repeating-character','How would you find the first non-repeating character?','Describe a solution, complexity and edge cases before writing code.','technical','Problem Solving','intermediate',true),
('disagreement-at-work','Tell me about a time you handled a disagreement.','Use Situation, Task, Action and Result. Focus on your own actions and a verifiable outcome.','behavioral','Conflict','intermediate',true),
('design-url-shortener','Design a URL shortening service.','Clarify requirements, estimate scale, design APIs and data model, then discuss bottlenecks.','system_design','Distributed Systems','advanced',true)
on conflict(slug) do nothing;
