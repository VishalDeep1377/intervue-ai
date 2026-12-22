export type CopilotServerEvent =
  | {
      type: "status.connection";
      session_id: string;
      state: "connected" | "stopped";
      audio_source?: string;
      stt_provider?: string;
      metrics?: Record<string, unknown>;
    }
  | { type: "status.audio"; session_id: string; state: "listening" | "paused" }
  | {
      type: "transcript.interim";
      session_id: string;
      text: string;
      speaker: string | null;
      latency_ms: number | null;
    }
  | {
      type: "transcript.final";
      session_id: string;
      text: string;
      speaker: string | null;
      confidence: number | null;
      latency_ms: number | null;
    }
  | {
      type: "question.detected";
      session_id: string;
      question_id: string;
      question_text: string;
      category: string;
      topic: string;
      intent: string;
      confidence: number;
      timestamp: string;
      is_follow_up: boolean;
      is_ambiguous: boolean;
      speaker: string | null;
      transcription_latency_ms: number | null;
      classification_latency_ms: number;
    }
  | {
      type: "context.updated";
      session_id: string;
      context_size: number;
      last_question_id: string | null;
    }
  | {
      type: "status.processing";
      session_id: string;
      stage: "listening" | "transcribing" | "classifying" | "generating" | "ready";
    }
  | {
      type: "answer.started";
      session_id: string;
      question_id: string;
      mode: "concise" | "expanded";
      provider: string;
      model: string;
    }
  | {
      type: "answer.delta";
      session_id: string;
      question_id: string;
      delta: string;
    }
  | {
      type: "answer.completed";
      session_id: string;
      question_id: string;
      answer_text: string;
      provider: string;
      model: string;
      fallback_used: boolean;
      ttft_ms: number;
      total_ms: number;
      tokens_per_sec: number | null;
    }
  | {
      type: "answer.error";
      session_id: string;
      question_id: string;
      code: string;
      message: string;
    }
  | {
      type: "answer.cancelled";
      session_id: string;
      question_id: string;
      partial_text: string;
    }
  | { type: "error"; code: string; message: string }
  | { type: "pong" };

export type ConnectionState = "disconnected" | "connecting" | "connected" | "reconnecting";

const MAX_RETRIES = 4;
const MAX_BUFFERED_FRAMES = 30; // ~3 seconds at 100 ms per frame

export class CopilotWebSocketClient {
  private ws: WebSocket | null = null;
  private url = "";
  private getReconnectUrl: (() => Promise<string>) | null = null;
  private retryCount = 0;
  private manualClose = false;
  private retryTimer: ReturnType<typeof setTimeout> | null = null;
  private pingTimer: ReturnType<typeof setInterval> | null = null;
  private ringBuffer: ArrayBuffer[] = [];

  constructor(
    private readonly handlers: {
      onStateChange: (state: ConnectionState, reconnectCount: number) => void;
      onEvent: (event: CopilotServerEvent) => void;
    }
  ) {}

  connect(wsUrl: string, getReconnectUrl?: () => Promise<string>): void {
    this.url = wsUrl;
    this.getReconnectUrl = getReconnectUrl ?? null;
    this.manualClose = false;
    this.retryCount = 0;
    this.openSocket(false);
  }

  private async openSocket(isReconnect: boolean): Promise<void> {
    if (this.manualClose || !this.url) return;
    this.handlers.onStateChange(isReconnect ? "reconnecting" : "connecting", this.retryCount);

    let targetUrl = this.url;
    if (isReconnect && this.getReconnectUrl) {
      try {
        targetUrl = await this.getReconnectUrl();
      } catch {
        this.handlers.onStateChange("disconnected", this.retryCount);
        this.handlers.onEvent({
          type: "error",
          code: "WS_TICKET_REFRESH_FAILED",
          message: "Unable to refresh WebSocket session ticket.",
        });
        return;
      }
    }

    const ws = new WebSocket(targetUrl);
    ws.binaryType = "arraybuffer";
    this.ws = ws;

    ws.onopen = () => {
      this.handlers.onStateChange("connected", this.retryCount);
      this.retryCount = 0;
      while (this.ringBuffer.length > 0 && ws.readyState === WebSocket.OPEN) {
        const frame = this.ringBuffer.shift();
        if (frame) ws.send(frame);
      }
      this.pingTimer = setInterval(() => {
        if (ws.readyState === WebSocket.OPEN) {
          ws.send(JSON.stringify({ type: "ping" }));
        }
      }, 15000);
    };

    ws.onmessage = (msg) => {
      if (typeof msg.data !== "string") return;
      try {
        const parsed = JSON.parse(msg.data) as CopilotServerEvent;
        this.handlers.onEvent(parsed);
      } catch {}
    };

    ws.onclose = () => {
      this.clearTimers();
      this.ws = null;
      if (this.manualClose) {
        this.handlers.onStateChange("disconnected", this.retryCount);
        return;
      }
      if (this.retryCount < MAX_RETRIES) {
        const delayMs = 500 * Math.pow(2, this.retryCount);
        this.retryCount += 1;
        this.handlers.onStateChange("reconnecting", this.retryCount);
        this.retryTimer = setTimeout(() => this.openSocket(true), delayMs);
      } else {
        this.handlers.onStateChange("disconnected", this.retryCount);
        this.handlers.onEvent({
          type: "error",
          code: "WS_RECONNECT_EXHAUSTED",
          message: "Lost connection to the real-time transcription server.",
        });
      }
    };
  }

  sendAudio(pcm: ArrayBuffer): void {
    if (this.ws && this.ws.readyState === WebSocket.OPEN) {
      this.ws.send(pcm);
      return;
    }
    if (!this.manualClose) {
      if (this.ringBuffer.length >= MAX_BUFFERED_FRAMES) {
        this.ringBuffer.shift();
      }
      this.ringBuffer.push(pcm);
    }
  }

  sendControl(type: "control.pause" | "control.resume" | "control.stop" | "answer.cancel"): void {
    if (this.ws && this.ws.readyState === WebSocket.OPEN) {
      this.ws.send(JSON.stringify({ type }));
    }
  }

  sendJson(payload: Record<string, unknown>): void {
    if (this.ws && this.ws.readyState === WebSocket.OPEN) {
      this.ws.send(JSON.stringify(payload));
    }
  }

  disconnect(): void {
    this.manualClose = true;
    this.clearTimers();
    this.ringBuffer = [];
    if (this.ws) {
      this.sendControl("control.stop");
      try {
        this.ws.close(1000, "Client stopped session");
      } catch {}
      this.ws = null;
    }
    this.handlers.onStateChange("disconnected", 0);
  }

  private clearTimers(): void {
    if (this.retryTimer) {
      clearTimeout(this.retryTimer);
      this.retryTimer = null;
    }
    if (this.pingTimer) {
      clearInterval(this.pingTimer);
      this.pingTimer = null;
    }
  }
}
