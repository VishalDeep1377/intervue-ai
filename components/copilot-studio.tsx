"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import {
  AudioLines,
  Check,
  Clock3,
  Copy,
  Info,
  Maximize2,
  Mic,
  MonitorSpeaker,
  Pause,
  Play,
  Radio,
  Send,
  ShieldCheck,
  Sparkles,
  Square,
  Trash2,
  Wifi,
  WifiOff,
  XCircle,
} from "lucide-react";
import {
  AudioCaptureController,
  detectAudioCapabilities,
  mapMediaError,
  type AudioSourceMode,
} from "@/lib/audio/capture";
import {
  CopilotWebSocketClient,
  type ConnectionState,
  type CopilotServerEvent,
} from "@/lib/audio/ws-client";
import { createClient } from "@/lib/supabase/client";

type TranscriptItem = {
  id: string;
  text: string;
  speaker: string | null;
  latencyMs: number | null;
};

type DetectedQuestion = {
  id: string;
  questionText: string;
  category: string;
  topic: string;
  intent: string;
  confidence: number;
  isFollowUp: boolean;
  isAmbiguous: boolean;
  speaker: string | null;
  transcriptionLatencyMs: number | null;
  classificationLatencyMs: number;
  answerText: string;
  answerStatus: "pending" | "generating" | "completed" | "cancelled" | "error";
  answerMode: "concise" | "expanded";
  provider?: string;
  model?: string;
  ttftMs?: number;
  totalMs?: number;
  answerError?: string;
};

type LifecycleState =
  | "idle"
  | "requesting_permission"
  | "connecting"
  | "listening"
  | "transcribing"
  | "question_detected"
  | "generating"
  | "completed"
  | "reconnecting"
  | "connection_lost"
  | "error"
  | "stopped";

type PermissionState = "prompt" | "requesting" | "granted" | "denied";

const HTTP_BASE = (process.env.NEXT_PUBLIC_FASTAPI_BACKEND_URL || "http://localhost:8000").replace(
  /\/$/,
  ""
);
const WS_BASE = (process.env.NEXT_PUBLIC_WS_BACKEND_URL || "ws://localhost:8000").replace(/\/$/, "");

function formatDuration(seconds: number): string {
  const mins = Math.floor(seconds / 60);
  const secs = seconds % 60;
  return `${String(mins).padStart(2, "0")}:${String(secs).padStart(2, "0")}`;
}

export function CopilotStudio() {
  const [targetRole, setTargetRole] = useState("Software Engineer");
  const [audioSource, setAudioSource] = useState<AudioSourceMode>("microphone");
  const [consentChecked, setConsentChecked] = useState(false);

  const [sessionId, setSessionId] = useState<string | null>(null);
  const [connState, setConnState] = useState<ConnectionState>("disconnected");
  const [audioState, setAudioState] = useState<"idle" | "listening" | "paused">("idle");
  const [lifecycle, setLifecycle] = useState<LifecycleState>("idle");
  const [permissionState, setPermissionState] = useState<PermissionState>("prompt");
  const [rmsLevel, setRmsLevel] = useState(0);
  const [durationSeconds, setDurationSeconds] = useState(0);

  const [interimText, setInterimText] = useState("");
  const [finals, setFinals] = useState<TranscriptItem[]>([]);
  const [questions, setQuestions] = useState<DetectedQuestion[]>([]);
  const [contextSize, setContextSize] = useState(0);

  const [audioConnectMs, setAudioConnectMs] = useState<number | null>(null);
  const [lastLatencyMs, setLastLatencyMs] = useState<number | null>(null);
  const [reconnectCount, setReconnectCount] = useState(0);
  const [providerErrors, setProviderErrors] = useState(0);

  const [followUpInput, setFollowUpInput] = useState("");
  const [copiedId, setCopiedId] = useState<string | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const captureRef = useRef<AudioCaptureController | null>(null);
  const wsRef = useRef<CopilotWebSocketClient | null>(null);
  const activeSessionRef = useRef<string | null>(null);
  const startingRef = useRef(false);
  const lastRmsRef = useRef(0);
  const pendingDeltasRef = useRef<Record<string, string>>({});
  const rafIdRef = useRef<number | null>(null);
  const caps = useMemo(() => detectAudioCapabilities(), []);

  useEffect(() => {
    if (audioState === "idle") return;
    const timer = setInterval(() => {
      setDurationSeconds((s) => s + 1);
    }, 1000);
    return () => clearInterval(timer);
  }, [audioState]);

  useEffect(() => {
    return () => {
      activeSessionRef.current = null;
      if (rafIdRef.current !== null) {
        cancelAnimationFrame(rafIdRef.current);
      }
      void captureRef.current?.stop();
      wsRef.current?.disconnect();
    };
  }, []);

  async function getAccessToken(): Promise<string | null> {
    if (process.env.NEXT_PUBLIC_DEMO_MODE === "true") return null;
    try {
      const supabase = createClient();
      const {
        data: { session },
      } = await supabase.auth.getSession();
      return session?.access_token ?? null;
    } catch {
      return null;
    }
  }

  async function startSession() {
    if (startingRef.current || audioState !== "idle") return;
    if (!consentChecked) {
      setError("Please confirm explicit audio permission and consent before starting.");
      return;
    }

    startingRef.current = true;
    setBusy(true);
    setError("");
    setInterimText("");
    setFinals([]);
    setQuestions([]);
    setContextSize(0);
    setDurationSeconds(0);
    setAudioConnectMs(null);
    setLastLatencyMs(null);
    setReconnectCount(0);
    setProviderErrors(0);
    setLifecycle("requesting_permission");
    setPermissionState("requesting");

    let createdSessionId: string | null = null;

    try {
      const token = await getAccessToken();
      const headers: Record<string, string> = { "Content-Type": "application/json" };
      if (token) headers.Authorization = `Bearer ${token}`;

      const res = await fetch(`${HTTP_BASE}/api/v1/copilot/sessions`, {
        method: "POST",
        headers,
        body: JSON.stringify({
          target_role: targetRole,
          audio_source: audioSource,
          consent_acknowledged: true,
          retain_transcript: false,
        }),
      });
      const json = await res.json();
      if (!res.ok) {
        throw new Error(json?.detail?.message || "Failed to create copilot session.");
      }

      createdSessionId = json.data.session_id as string;
      const wsPath = json.data.ws_path as string;
      const wsTicket = json.data.ws_ticket as string | undefined;
      activeSessionRef.current = createdSessionId;
      setSessionId(createdSessionId);
      setLifecycle("connecting");

      const connectStart = performance.now();
      const capture = new AudioCaptureController();
      captureRef.current = capture;
      await capture.start(
        audioSource,
        (pcm, rms) => {
          const nextLevel = Math.min(100, Math.round((rms / 3000) * 100));
          if (Math.abs(nextLevel - lastRmsRef.current) >= 2) {
            lastRmsRef.current = nextLevel;
            setRmsLevel(nextLevel);
          }
          wsRef.current?.sendAudio(pcm);
        },
        () => {
          void stopSession();
        }
      );
      setAudioConnectMs(Math.round(performance.now() - connectStart));
      setPermissionState("granted");

      const wsClient = new CopilotWebSocketClient({
        onStateChange: (state, retries) => {
          setConnState(state);
          setReconnectCount(retries);
          if (state === "reconnecting") {
            setLifecycle("reconnecting");
          } else if (state === "connected") {
            setLifecycle((cur) =>
              cur === "connecting" || cur === "reconnecting" ? "listening" : cur
            );
          }
        },
        onEvent: handleServerEvent,
      });
      wsRef.current = wsClient;

      const wsUrl = wsTicket
        ? `${WS_BASE}${wsPath}?ticket=${encodeURIComponent(wsTicket)}`
        : `${WS_BASE}${wsPath}`;
      wsClient.connect(wsUrl, async () => {
        const freshToken = await getAccessToken();
        const ticketHeaders: Record<string, string> = {};
        if (freshToken) ticketHeaders.Authorization = `Bearer ${freshToken}`;
        const r = await fetch(`${HTTP_BASE}/api/v1/copilot/sessions/${createdSessionId}/ws-ticket`, {
          method: "POST",
          headers: ticketHeaders,
        });
        if (!r.ok) throw new Error("Ticket refresh failed");
        const j = await r.json();
        return `${WS_BASE}${wsPath}?ticket=${encodeURIComponent(j.data.ws_ticket as string)}`;
      });
      setAudioState("listening");
    } catch (err) {
      const msg = mapMediaError(err);
      setError(msg);
      if (err instanceof DOMException && (err.name === "NotAllowedError" || err.name === "PermissionDeniedError")) {
        setPermissionState("denied");
      } else {
        setPermissionState("prompt");
      }
      setLifecycle("error");
      activeSessionRef.current = null;
      await captureRef.current?.stop();
      wsRef.current?.disconnect();
      setAudioState("idle");
      setConnState("disconnected");

      if (createdSessionId) {
        try {
          const token = await getAccessToken();
          const headers: Record<string, string> = {};
          if (token) headers.Authorization = `Bearer ${token}`;
          await fetch(`${HTTP_BASE}/api/v1/copilot/sessions/${createdSessionId}`, {
            method: "DELETE",
            headers,
          });
        } catch {}
        setSessionId(null);
      }
    } finally {
      startingRef.current = false;
      setBusy(false);
    }
  }

  function handleServerEvent(event: CopilotServerEvent) {
    // Prevent stale transcript/answer replay from closed sessions
    if ("session_id" in event && activeSessionRef.current && event.session_id !== activeSessionRef.current) {
      return;
    }

    if (event.type === "transcript.interim") {
      setInterimText(event.text);
      setLifecycle("transcribing");
      if (event.latency_ms !== null) setLastLatencyMs(event.latency_ms);
    } else if (event.type === "transcript.final") {
      setInterimText("");
      setLifecycle("transcribing");
      if (event.latency_ms !== null) setLastLatencyMs(event.latency_ms);
      setFinals((prev) => [
        ...prev,
        {
          id: `${Date.now()}_${Math.random()}`,
          text: event.text,
          speaker: event.speaker,
          latencyMs: event.latency_ms,
        },
      ]);
    } else if (event.type === "question.detected") {
      setLifecycle("question_detected");
      setQuestions((prev) => [
        {
          id: event.question_id,
          questionText: event.question_text,
          category: event.category,
          topic: event.topic,
          intent: event.intent,
          confidence: event.confidence,
          isFollowUp: event.is_follow_up,
          isAmbiguous: event.is_ambiguous,
          speaker: event.speaker,
          transcriptionLatencyMs: event.transcription_latency_ms,
          classificationLatencyMs: event.classification_latency_ms,
          answerText: "",
          answerStatus: "pending",
          answerMode: "concise",
        },
        ...prev,
      ]);
    } else if (event.type === "answer.started") {
      setLifecycle("generating");
      setQuestions((prev) =>
        prev.map((q) =>
          q.id === event.question_id
            ? {
                ...q,
                answerStatus: "generating",
                answerMode: event.mode,
                answerText: "",
                answerError: undefined,
                provider: event.provider,
                model: event.model,
              }
            : q
        )
      );
    } else if (event.type === "answer.delta") {
      pendingDeltasRef.current[event.question_id] =
        (pendingDeltasRef.current[event.question_id] || "") + event.delta;
      if (rafIdRef.current === null) {
        rafIdRef.current = requestAnimationFrame(() => {
          const batch = pendingDeltasRef.current;
          pendingDeltasRef.current = {};
          rafIdRef.current = null;
          setQuestions((prev) =>
            prev.map((q) =>
              batch[q.id] ? { ...q, answerText: q.answerText + batch[q.id] } : q
            )
          );
        });
      }
    } else if (event.type === "answer.completed") {
      delete pendingDeltasRef.current[event.question_id];
      setLifecycle("completed");
      setQuestions((prev) =>
        prev.map((q) =>
          q.id === event.question_id
            ? {
                ...q,
                answerStatus: "completed",
                answerText: event.answer_text,
                provider: event.provider,
                model: event.model,
                ttftMs: event.ttft_ms,
                totalMs: event.total_ms,
              }
            : q
        )
      );
    } else if (event.type === "answer.cancelled") {
      setLifecycle("listening");
      setQuestions((prev) =>
        prev.map((q) =>
          q.id === event.question_id ? { ...q, answerStatus: "cancelled" } : q
        )
      );
    } else if (event.type === "answer.error") {
      setProviderErrors((c) => c + 1);
      setLifecycle("error");
      setQuestions((prev) =>
        prev.map((q) =>
          q.id === event.question_id
            ? { ...q, answerStatus: "error", answerError: `${event.code}: ${event.message}` }
            : q
        )
      );
    } else if (event.type === "context.updated") {
      setContextSize(event.context_size);
    } else if (event.type === "status.audio") {
      setAudioState(event.state);
    } else if (event.type === "error") {
      setProviderErrors((c) => c + 1);
      if (event.code === "WS_RECONNECT_EXHAUSTED") {
        setLifecycle("connection_lost");
        setQuestions((prev) =>
          prev.map((q) =>
            q.answerStatus === "generating"
              ? { ...q, answerStatus: "error", answerError: "Connection lost during generation." }
              : q
          )
        );
      } else {
        setLifecycle("error");
      }
      setError(`${event.code}: ${event.message}`);
    }
  }

  function togglePause() {
    if (!wsRef.current || audioState === "idle") return;
    if (audioState === "listening") {
      wsRef.current.sendControl("control.pause");
      setAudioState("paused");
    } else {
      wsRef.current.sendControl("control.resume");
      setAudioState("listening");
      setLifecycle("listening");
    }
  }

  async function stopSession() {
    activeSessionRef.current = null;
    await captureRef.current?.stop();
    wsRef.current?.disconnect();
    setAudioState("idle");
    setConnState("disconnected");
    setLifecycle("stopped");
    setRmsLevel(0);
    setInterimText("");

    if (sessionId) {
      try {
        const token = await getAccessToken();
        const headers: Record<string, string> = {};
        if (token) headers.Authorization = `Bearer ${token}`;
        await fetch(`${HTTP_BASE}/api/v1/copilot/sessions/${sessionId}/stop`, {
          method: "POST",
          headers,
        });
      } catch {}
    }
  }

  async function deleteSession() {
    await stopSession();
    if (sessionId) {
      try {
        const token = await getAccessToken();
        const headers: Record<string, string> = {};
        if (token) headers.Authorization = `Bearer ${token}`;
        await fetch(`${HTTP_BASE}/api/v1/copilot/sessions/${sessionId}`, {
          method: "DELETE",
          headers,
        });
      } catch {}
    }
    setSessionId(null);
    setFinals([]);
    setQuestions([]);
    setContextSize(0);
    setDurationSeconds(0);
    setLifecycle("idle");
    setLastLatencyMs(null);
    setError("");
  }

  async function copyAnswer(id: string, text: string) {
    if (!text) return;
    try {
      await navigator.clipboard.writeText(text);
      setCopiedId(id);
      setTimeout(() => setCopiedId((cur) => (cur === id ? null : cur)), 1500);
    } catch {}
  }

  function submitFollowUp(e: React.FormEvent) {
    e.preventDefault();
    const trimmed = followUpInput.trim();
    if (!trimmed || !wsRef.current) return;
    wsRef.current.sendJson({ type: "question.manual", question_text: trimmed });
    setFollowUpInput("");
  }

  const isRunning = audioState !== "idle";

  return (
    <div className="space-y-5">
      {/* Status & Controls Bar */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-3xl border border-caramel/20 bg-white p-5 shadow-soft">
        <div className="flex flex-wrap items-center gap-2">
          <span
            className={`inline-flex items-center gap-1.5 rounded-full px-3 py-1.5 text-xs font-bold ${
              connState === "connected"
                ? "bg-emerald-50 text-emerald-800"
                : connState === "reconnecting" || connState === "connecting"
                ? "bg-amber-50 text-amber-800"
                : "bg-cream text-mocha"
            }`}
          >
            {connState === "connected" ? <Wifi size={14} /> : <WifiOff size={14} />}
            WS: {connState}
          </span>

          <span
            className={`inline-flex items-center gap-1.5 rounded-full px-3 py-1.5 text-xs font-bold ${
              audioState === "listening" ? "bg-red-50 text-red-700" : "bg-cream text-mocha"
            }`}
          >
            <Radio size={14} className={audioState === "listening" ? "animate-pulse" : ""} />
            Audio: {audioState}
          </span>

          <span className="rounded-full bg-ivory px-3 py-1.5 text-xs font-semibold capitalize text-espresso">
            State: {lifecycle.replace(/_/g, " ")}
          </span>

          <span className="inline-flex items-center gap-1 rounded-full bg-cream px-3 py-1.5 text-xs font-semibold text-mocha">
            <Clock3 size={13} />
            {formatDuration(durationSeconds)}
          </span>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {isRunning && (
            <>
              <button
                type="button"
                onClick={togglePause}
                className="inline-flex items-center gap-2 rounded-full border border-caramel/30 px-4 py-2 text-xs font-bold text-espresso hover:bg-cream"
              >
                {audioState === "listening" ? <Pause size={14} /> : <Play size={14} />}
                {audioState === "listening" ? "Pause" : "Resume"}
              </button>
              <button
                type="button"
                onClick={() => void stopSession()}
                className="inline-flex items-center gap-2 rounded-full bg-espresso px-4 py-2 text-xs font-bold text-white hover:bg-mocha"
              >
                <Square size={14} />
                Stop audio
              </button>
            </>
          )}
          {sessionId && (
            <button
              type="button"
              onClick={() => void deleteSession()}
              className="inline-flex items-center gap-2 rounded-full border border-red-200 px-4 py-2 text-xs font-bold text-red-700 hover:bg-red-50"
            >
              <Trash2 size={14} />
              Clear session
            </button>
          )}
        </div>
      </div>

      {/* Non-sensitive live telemetry strip */}
      {(isRunning || lifecycle === "stopped") && (
        <div className="flex flex-wrap items-center gap-4 rounded-2xl border border-caramel/20 bg-white px-5 py-2.5 text-xs text-mocha">
          <span>Permission: {permissionState}</span>
          {audioConnectMs !== null && <span>Audio setup: {audioConnectMs} ms</span>}
          {lastLatencyMs !== null && <span>STT latency: {lastLatencyMs} ms</span>}
          <span>Context turns: {contextSize}</span>
          <span>WS reconnects: {reconnectCount}</span>
          <span>Provider errors: {providerErrors}</span>
        </div>
      )}

      {/* Audio Level Meter */}
      {isRunning && (
        <div className="rounded-2xl border border-caramel/20 bg-white px-5 py-3">
          <div className="flex items-center justify-between text-xs text-mocha">
            <span>Input level ({audioSource.replace("_", " ")})</span>
            <span>16 kHz linear16 PCM · Ephemeral (not stored)</span>
          </div>
          <div className="mt-2 h-2 w-full overflow-hidden rounded-full bg-cream">
            <div
              className="h-full rounded-full bg-caramel transition-all duration-100"
              style={{ width: `${rmsLevel}%` }}
            />
          </div>
        </div>
      )}

      {error && (
        <div
          role="alert"
          className="rounded-2xl border border-red-200 bg-red-50 p-4 text-sm text-red-800"
        >
          {error}
        </div>
      )}

      {/* Setup & Consent Panel when idle or stopped */}
      {!isRunning && (
        <div className="rounded-3xl border border-caramel/20 bg-white p-6 shadow-soft">
          <div className="mb-4 flex items-start gap-2.5 rounded-2xl bg-ivory p-3.5 text-xs leading-5 text-mocha">
            <Info size={16} className="mt-0.5 shrink-0 text-caramel" />
            <span>
              <strong className="text-espresso">Browser audio support:</strong> Chrome and Edge
              support both Microphone and Browser Tab Audio. Firefox and Safari support Microphone
              mode only.
            </span>
          </div>

          <div className="grid gap-5 md:grid-cols-2">
            <div>
              <label className="block text-sm font-bold">Target interview role</label>
              <input
                value={targetRole}
                onChange={(e) => setTargetRole(e.target.value)}
                className="mt-2 w-full rounded-xl border border-caramel/25 bg-ivory p-3 text-sm outline-none focus:border-mocha"
              />
            </div>

            <div>
              <label className="block text-sm font-bold">Permitted audio source</label>
              <div className="mt-2 grid grid-cols-3 gap-2">
                {(
                  [
                    ["microphone", "Microphone", Mic, caps.hasMicrophone],
                    ["tab_audio", "Tab audio", MonitorSpeaker, caps.hasDisplayAudio],
                    ["mixed", "Both", AudioLines, caps.hasMicrophone && caps.hasDisplayAudio],
                  ] as const
                ).map(([mode, label, Icon, supported]) => (
                  <button
                    key={mode}
                    type="button"
                    disabled={!supported}
                    onClick={() => setAudioSource(mode)}
                    className={`flex items-center justify-center gap-1.5 rounded-xl border px-3 py-3 text-xs font-bold transition ${
                      audioSource === mode
                        ? "border-espresso bg-espresso text-white"
                        : "border-caramel/25 bg-ivory text-mocha hover:bg-cream"
                    } disabled:opacity-40`}
                  >
                    <Icon size={14} />
                    {label}
                  </button>
                ))}
              </div>
            </div>
          </div>

          <label className="mt-5 flex cursor-pointer items-start gap-3 rounded-2xl bg-cream/60 p-4 text-xs leading-5 text-mocha">
            <input
              type="checkbox"
              checked={consentChecked}
              onChange={(e) => setConsentChecked(e.target.checked)}
              className="mt-0.5 accent-[#3B2A1F]"
            />
            <span>
              <strong className="text-espresso">Explicit audio consent:</strong> I understand this
              session captures permitted audio in real time for live transcription and coaching only.
              Raw audio is never stored, and this companion does not operate in stealth mode.
            </span>
          </label>

          <div className="mt-5 flex flex-wrap items-center justify-between gap-3">
            <span className="inline-flex items-center gap-2 text-xs text-mocha">
              <ShieldCheck size={15} className="text-caramel" />
              Permission state: {permissionState}
            </span>
            <button
              type="button"
              disabled={busy || !consentChecked}
              onClick={() => void startSession()}
              className="inline-flex items-center gap-2 rounded-full bg-espresso px-6 py-3 text-sm font-bold text-white disabled:opacity-40"
            >
              <Mic size={16} />
              {busy ? "Starting..." : "Start permitted audio session"}
            </button>
          </div>
        </div>
      )}

      {/* Live Transcript & Streaming Answers Split */}
      <div className="grid gap-5 lg:grid-cols-[1fr_1.15fr]">
        <section className="rounded-3xl border border-caramel/20 bg-white p-6">
          <p className="text-xs font-bold uppercase tracking-[.15em] text-caramel">
            Live transcription
          </p>
          <div className="mt-4 min-h-[280px] space-y-3">
            {finals.length === 0 && !interimText && (
              <p className="text-sm text-mocha">
                {lifecycle === "stopped"
                  ? "Session stopped. Audio capture and WebSocket streaming are terminated."
                  : "Start an audio session and speak a question to see live transcription events here."}
              </p>
            )}
            {finals.map((item) => (
              <div key={item.id} className="rounded-2xl bg-ivory p-3 text-sm leading-6">
                <div className="mb-1 flex items-center justify-between text-[11px] font-semibold text-mocha">
                  <span>{item.speaker || "Speaker"}</span>
                  {item.latencyMs !== null && <span>{item.latencyMs} ms</span>}
                </div>
                <p className="text-espresso">{item.text}</p>
              </div>
            ))}
            {interimText && (
              <div className="rounded-2xl border border-dashed border-caramel/40 bg-cream/40 p-3 text-sm italic text-mocha">
                {interimText}
              </div>
            )}
          </div>
        </section>

        <section className="rounded-3xl border border-caramel/20 bg-[#f1e6d8] p-6">
          <div className="flex items-center justify-between">
            <p className="text-xs font-bold uppercase tracking-[.15em] text-mocha">
              Detected questions &amp; AI answers
            </p>
            {isRunning && (
              <span className="inline-flex items-center gap-1 text-[11px] font-semibold text-mocha">
                <Sparkles size={13} className="text-caramel" />
                Live streaming
              </span>
            )}
          </div>

          {isRunning && (
            <form onSubmit={submitFollowUp} className="mt-3 flex gap-2">
              <input
                value={followUpInput}
                onChange={(e) => setFollowUpInput(e.target.value)}
                placeholder="Ask a follow-up question..."
                className="flex-1 rounded-xl border border-caramel/25 bg-white px-3 py-2 text-xs outline-none focus:border-mocha"
              />
              <button
                type="submit"
                disabled={followUpInput.trim().length < 5}
                className="inline-flex items-center gap-1 rounded-xl bg-espresso px-3 py-2 text-xs font-bold text-white disabled:opacity-40"
              >
                <Send size={13} />
                Ask
              </button>
            </form>
          )}

          <div className="mt-4 min-h-[280px] space-y-3">
            {questions.length === 0 && (
              <p className="text-sm text-mocha">
                Completed questions and streaming AI answer suggestions will appear here.
              </p>
            )}
            {questions.map((q) => (
              <div key={q.id} className="rounded-2xl bg-white p-4 shadow-soft">
                <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] font-bold uppercase">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span className="rounded-full bg-espresso px-2.5 py-0.5 text-white">
                      {q.category}
                    </span>
                    <span className="rounded-full bg-cream px-2.5 py-0.5 text-mocha">
                      {Math.round(q.confidence * 100)}%
                    </span>
                    {q.isFollowUp && (
                      <span className="rounded-full bg-amber-100 px-2.5 py-0.5 text-amber-900">
                        Follow-up
                      </span>
                    )}
                    <span className="rounded-full bg-ivory px-2.5 py-0.5 text-mocha">
                      {q.answerStatus}
                    </span>
                  </div>
                  {q.ttftMs !== undefined && (
                    <span className="text-caramel">
                      TTFT {q.ttftMs} ms · Total {q.totalMs} ms
                    </span>
                  )}
                </div>

                <p className="mt-2 text-sm font-bold text-espresso">{q.questionText}</p>
                <p className="mt-1 text-[11px] text-mocha">
                  Topic: {q.topic} · Intent: {q.intent.replace(/_/g, " ")}
                </p>

                {q.answerText && (
                  <div className="mt-3 whitespace-pre-wrap rounded-xl bg-ivory p-3 text-sm leading-6 text-espresso">
                    {q.answerText}
                  </div>
                )}

                {q.answerError && (
                  <p className="mt-2 rounded-xl bg-red-50 p-2.5 text-xs text-red-700">
                    {q.answerError}
                  </p>
                )}

                <div className="mt-3 flex flex-wrap items-center gap-2">
                  {q.answerStatus === "generating" && (
                    <button
                      type="button"
                      onClick={() => wsRef.current?.sendControl("answer.cancel")}
                      className="inline-flex items-center gap-1 rounded-full border border-red-200 px-3 py-1 text-xs font-bold text-red-700 hover:bg-red-50"
                    >
                      <XCircle size={13} />
                      Cancel
                    </button>
                  )}
                  {q.answerText && (
                    <button
                      type="button"
                      onClick={() => void copyAnswer(q.id, q.answerText)}
                      className="inline-flex items-center gap-1 rounded-full border border-caramel/30 px-3 py-1 text-xs font-bold text-espresso hover:bg-cream"
                    >
                      {copiedId === q.id ? <Check size={13} /> : <Copy size={13} />}
                      {copiedId === q.id ? "Copied" : "Copy"}
                    </button>
                  )}
                  {q.answerStatus === "completed" && q.answerMode === "concise" && (
                    <button
                      type="button"
                      onClick={() =>
                        wsRef.current?.sendJson({ type: "answer.expand", question_id: q.id })
                      }
                      className="inline-flex items-center gap-1 rounded-full border border-caramel/30 px-3 py-1 text-xs font-bold text-espresso hover:bg-cream"
                    >
                      <Maximize2 size={13} />
                      Expand
                    </button>
                  )}
                </div>
              </div>
            ))}
          </div>
        </section>
      </div>
    </div>
  );
}
