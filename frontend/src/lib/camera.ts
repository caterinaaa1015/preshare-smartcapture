export class CameraManager {
  stream?: MediaStream;
  token = 0;
  devices: MediaDeviceInfo[] = [];
  constructor(
    public video: HTMLVideoElement,
    public ended: () => void,
  ) {}
  stop() {
    this.token++;
    this.stream?.getTracks().forEach((t) => t.stop());
    this.stream = undefined;
    this.video.srcObject = null;
  }
  async start(next = false) {
    const current = this.stream?.getVideoTracks()[0]?.getSettings().deviceId;
    const index = this.devices.findIndex((d) => d.deviceId === current);
    const id = next
      ? this.devices[(index + 1) % this.devices.length]?.deviceId
      : undefined;
    this.stop();
    const token = this.token;
    try {
      if (!navigator.mediaDevices) throw new Error("請使用本機網址開啟頁面");
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: false,
        video: {
          width: { ideal: 1920 },
          height: { ideal: 1080 },
          ...(id ? { deviceId: { exact: id } } : { facingMode: "user" }),
        },
      });
      if (token !== this.token) {
        stream.getTracks().forEach((t) => t.stop());
        return false;
      }
      this.stream = stream;
      stream.getVideoTracks()[0].onended = this.ended;
      this.video.srcObject = stream;
      await this.video.play();
      this.devices = (await navigator.mediaDevices.enumerateDevices()).filter(
        (d) => d.kind === "videoinput",
      );
      return token === this.token;
    } catch (e) {
      if (token !== this.token) return false;
      this.stop();
      const messages: Record<string, string> = {
        NotAllowedError: "攝影機權限遭拒，請從網址列允許相機存取後重試",
        NotFoundError: "找不到攝影機，請檢查裝置連線",
        NotReadableError: "無法讀取攝影機，請關閉其他占用相機的程式",
        OverconstrainedError: "此攝影機目前無法使用",
      };
      throw new Error(messages[(e as Error).name] ?? (e as Error).message);
    }
  }
  get live() {
    const t = this.stream?.getVideoTracks()[0];
    return t?.readyState === "live" && !t.muted && this.video.readyState >= 2;
  }
  async frame(final: boolean) {
    const v = this.video,
      c = document.createElement("canvas");
    if (!this.live || !v.videoWidth) throw new Error("攝影機畫面中斷");
    let original: HTMLCanvasElement | undefined;
    if (final) {
      original = document.createElement("canvas");
      original.width = v.videoWidth;
      original.height = v.videoHeight;
      original.getContext("2d")!.drawImage(v, 0, 0);
    }
    const scale = Math.min(1, 512 / Math.max(v.videoWidth, v.videoHeight));
    c.width = Math.round(v.videoWidth * scale);
    c.height = Math.round(v.videoHeight * scale);
    c.getContext("2d")!.drawImage(original ?? v, 0, 0, c.width, c.height);
    const jpeg = await blob(c, 0.86);
    return { original, packet: new Blob([new Uint8Array([+final]), jpeg]) };
  }
}
// Mirror only the accepted full-resolution frame. Analysis stays in camera coordinates.
export function mirroredPhoto(frame: HTMLCanvasElement) {
  const output = document.createElement("canvas");
  output.width = frame.width;
  output.height = frame.height;
  const ctx = output.getContext("2d")!;
  ctx.setTransform(-1, 0, 0, 1, output.width, 0);
  ctx.drawImage(frame, 0, 0);
  return blob(output);
}

function blob(canvas: HTMLCanvasElement, q = 0.97) {
  return new Promise<Blob>((resolve, reject) =>
    canvas.toBlob(
      (b) => (b ? resolve(b) : reject(new Error("照片編碼失敗"))),
      "image/jpeg",
      q,
    ),
  );
}
