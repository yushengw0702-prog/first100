// A silent output keeps the capture graph alive without monitoring the microphone.
class MicrophoneInput extends AudioWorkletProcessor {
  constructor() {
    super();
    this.buffer = new Float32Array(1024);
    this.index = 0;
  }
  process(inputs) {
    const channel = inputs[0]?.[0];
    if (channel)
      for (const sample of channel) {
        this.buffer[this.index++] = sample;
        if (this.index === this.buffer.length) {
          this.port.postMessage(this.buffer);
          this.index = 0;
        }
      }
    return true;
  }
}
registerProcessor("microphone-input", MicrophoneInput);
