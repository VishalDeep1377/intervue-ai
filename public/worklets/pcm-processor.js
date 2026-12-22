/**
 * AudioWorkletProcessor that resamples browser audio to 16 kHz mono linear16 PCM
 * in 100 ms (1600-sample / 3200-byte) frames and posts zero-copy buffers.
 */
class Pcm16Processor extends AudioWorkletProcessor {
  constructor() {
    super();
    this.targetRate = 16000;
    this.frameSamples = 1600; // 100 ms at 16 kHz
    this.buffer = new Int16Array(this.frameSamples);
    this.offset = 0;
  }

  process(inputs) {
    const input = inputs[0];
    if (!input || input.length === 0 || !input[0] || input[0].length === 0) {
      return true;
    }

    const channelData = input[0];
    const ratio = sampleRate / this.targetRate;
    const outputLength = Math.floor(channelData.length / ratio);

    for (let i = 0; i < outputLength; i++) {
      const srcIndex = i * ratio;
      const idx0 = Math.floor(srcIndex);
      const idx1 = Math.min(idx0 + 1, channelData.length - 1);
      const frac = srcIndex - idx0;
      const sample = channelData[idx0] * (1 - frac) + channelData[idx1] * frac;
      const clamped = Math.max(-1, Math.min(1, sample));
      this.buffer[this.offset++] = clamped < 0 ? clamped * 0x8000 : clamped * 0x7fff;

      if (this.offset >= this.frameSamples) {
        let sumSq = 0;
        for (let j = 0; j < this.frameSamples; j++) {
          const s = this.buffer[j];
          sumSq += s * s;
        }
        const rms = Math.sqrt(sumSq / this.frameSamples);
        const out = this.buffer.slice(0);
        this.port.postMessage({ pcm: out.buffer, rms }, [out.buffer]);
        this.offset = 0;
      }
    }

    return true;
  }
}

registerProcessor("pcm16-processor", Pcm16Processor);
