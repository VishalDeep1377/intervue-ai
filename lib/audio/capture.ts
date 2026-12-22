export type AudioSourceMode = "microphone" | "tab_audio" | "mixed";

export type AudioCapabilities = {
  hasMicrophone: boolean;
  hasDisplayAudio: boolean;
  hasAudioWorklet: boolean;
};

export function detectAudioCapabilities(): AudioCapabilities {
  if (typeof window === "undefined" || typeof navigator === "undefined") {
    return { hasMicrophone: false, hasDisplayAudio: false, hasAudioWorklet: false };
  }
  const hasMicrophone = Boolean(navigator.mediaDevices?.getUserMedia);
  const hasDisplayAudio = Boolean(navigator.mediaDevices?.getDisplayMedia);
  const hasAudioWorklet = typeof AudioContext !== "undefined" && typeof AudioWorkletNode !== "undefined";
  return { hasMicrophone, hasDisplayAudio, hasAudioWorklet };
}

export function mapMediaError(error: unknown): string {
  if (error instanceof DOMException) {
    if (error.name === "NotAllowedError" || error.name === "PermissionDeniedError") {
      return "Audio permission was denied. Allow microphone or tab-audio access in your browser and try again.";
    }
    if (error.name === "NotFoundError") {
      return "No microphone was found on this device.";
    }
    if (error.name === "NotReadableError") {
      return "The audio device is currently in use by another application.";
    }
  }
  if (error instanceof Error) {
    return error.message;
  }
  return "Unable to start audio capture.";
}

export class AudioCaptureController {
  private context: AudioContext | null = null;
  private workletNode: AudioWorkletNode | null = null;
  private streams: MediaStream[] = [];
  private sources: MediaStreamAudioSourceNode[] = [];
  private active = false;

  async start(
    mode: AudioSourceMode,
    onFrame: (pcm: ArrayBuffer, rms: number) => void,
    onTrackEnded?: () => void
  ): Promise<void> {
    if (this.active) {
      await this.stop();
    }

    const caps = detectAudioCapabilities();
    if (!caps.hasAudioWorklet) {
      throw new Error("This browser does not support AudioWorklet real-time audio processing.");
    }

    const capturedStreams: MediaStream[] = [];
    try {
      if (mode === "microphone" || mode === "mixed") {
        if (!caps.hasMicrophone) {
          throw new Error("Microphone capture is not available in this browser.");
        }
        const micStream = await navigator.mediaDevices.getUserMedia({
          audio: {
            echoCancellation: true,
            noiseSuppression: true,
            autoGainControl: true,
            channelCount: 1,
          },
        });
        capturedStreams.push(micStream);
      }

      if (mode === "tab_audio" || mode === "mixed") {
        if (!caps.hasDisplayAudio) {
          throw new Error("Tab/system audio capture is not supported in this browser. Use Microphone mode instead.");
        }
        const displayStream = await navigator.mediaDevices.getDisplayMedia({
          video: true,
          audio: {
            echoCancellation: false,
            noiseSuppression: false,
            autoGainControl: false,
          },
        });
        // Stop video track immediately; only permitted audio is processed.
        displayStream.getVideoTracks().forEach((track) => track.stop());
        if (displayStream.getAudioTracks().length === 0) {
          displayStream.getTracks().forEach((track) => track.stop());
          throw new Error("No audio track was shared. Select a browser tab and enable 'Share tab audio'.");
        }
        capturedStreams.push(displayStream);
      }

      const context = new AudioContext();
      await context.audioWorklet.addModule("/worklets/pcm-processor.js");
      const workletNode = new AudioWorkletNode(context, "pcm16-processor");
      const silentGain = context.createGain();
      silentGain.gain.value = 0;

      workletNode.port.onmessage = (event: MessageEvent<{ pcm: ArrayBuffer; rms: number }>) => {
        if (this.active && event.data?.pcm) {
          onFrame(event.data.pcm, event.data.rms ?? 0);
        }
      };

      for (const stream of capturedStreams) {
        const audioOnlyStream = new MediaStream(stream.getAudioTracks());
        const source = context.createMediaStreamSource(audioOnlyStream);
        source.connect(workletNode);
        this.sources.push(source);

        stream.getAudioTracks().forEach((track) => {
          track.onended = () => {
            if (this.active && onTrackEnded) {
              onTrackEnded();
            }
          };
        });
      }

      workletNode.connect(silentGain);
      silentGain.connect(context.destination);

      this.streams = capturedStreams;
      this.context = context;
      this.workletNode = workletNode;
      this.active = true;
    } catch (error) {
      capturedStreams.forEach((s) => s.getTracks().forEach((t) => t.stop()));
      await this.stop();
      throw error;
    }
  }

  async stop(): Promise<void> {
    this.active = false;
    this.sources.forEach((s) => {
      try {
        s.disconnect();
      } catch {}
    });
    this.sources = [];

    if (this.workletNode) {
      try {
        this.workletNode.port.onmessage = null;
        this.workletNode.disconnect();
      } catch {}
      this.workletNode = null;
    }

    this.streams.forEach((stream) => {
      stream.getTracks().forEach((track) => {
        track.onended = null;
        track.stop();
      });
    });
    this.streams = [];

    if (this.context) {
      try {
        await this.context.close();
      } catch {}
      this.context = null;
    }
  }
}
