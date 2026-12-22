import { useEffect, useRef, useState } from "react";
import { CameraManager, mirroredPhoto } from "./camera";
import type { State, Send, Mode, Photo, Sample, Entry } from "./types";
import { usesBoardData } from "./types";

export function useStudio() {
  const video = useRef<HTMLVideoElement>(null),
    cam = useRef<CameraManager>(),
    socket = useRef<WebSocket>();
  const [source, select] = useState<{ mode: Mode; port: string }>(),
    [connectionError, setConnectionError] = useState(""),
    [s, set] = useState<State>(),
    [on, power] = useState(false),
    [opening, wait] = useState(false),
    [error, warn] = useState(""),
    [photo, setPhoto] = useState<Photo>(),
    [records, list] = useState<Entry[]>([]),
    [history, plot] = useState<Sample[]>([]),
    [cfg, config] = useState<Record<string, number>>({});
  const mode = source?.mode;
  const send: Send = (msg) => {
    if (socket.current?.readyState === 1)
      socket.current.send(JSON.stringify(msg));
  };
  function stop() {
    cam.current?.stop();
    send({ type: "camera", on: false });
    power(false);
    wait(false);
  }
  function setMode(mode: Mode, port = "") {
    stop();
    warn("");
    set(undefined);
    setConnectionError("");
    select({ mode, port });
  }
  async function start(next = false) {
    warn("");
    wait(true);
    power(false);
    send({ type: "camera", on: false });
    try {
      if (await cam.current!.start(next)) {
        power(true);
        send({ type: "camera", on: true });
      }
    } catch (e) {
      warn((e as Error).message);
    } finally {
      wait(false);
    }
  }
  function refresh() {
    fetch("/api/records")
      .then((r) => r.json())
      .then(list)
      .catch(() => warn("無法讀取紀錄"));
  }
  useEffect(() => {
    cam.current = new CameraManager(video.current!, () => {
      stop();
      warn("攝影機已中斷連線");
    });
    let t: number;
    function init() {
      fetch("/api/config")
        .then((r) => r.json())
        .then((c) => {
          config(c.thresholds);
          select({ mode: c.mode, port: "" });
          refresh();
        })
        .catch(() => {
          t = window.setTimeout(init, 1600);
        });
    }
    init();
    const hide = () => {
      if (document.hidden) {
        send({ type: "cancel" });
        send({ type: "hidden" });
      }
    };
    document.addEventListener("visibilitychange", hide);
    return () => {
      clearTimeout(t);
      cam.current?.stop();
      document.removeEventListener("visibilitychange", hide);
    };
  }, []);
  useEffect(() => {
    if (!source) return;
    const { mode, port } = source;
    let disposed = false,
      retry: number;
    set(undefined);
    plot([]);
    function connect() {
      const uri = new URL("/ws", location.href);
      uri.protocol = location.protocol === "https:" ? "wss:" : "ws:";
      uri.searchParams.set("mode", mode);
      if (mode === "usb") uri.searchParams.set("port", port);
      const ws = new WebSocket(uri);
      socket.current = ws;
      let busy = false,
        last = Date.now(),
        sample = 0,
        previous = 0,
        candidate: HTMLCanvasElement | undefined,
        finalDue = false;
      ws.onopen = () => {
        if (disposed) return ws.close();
        send({ type: "ping" });
        if (cam.current?.live) send({ type: "camera", on: true });
      };
      async function transmit(final = false) {
        const c = cam.current;
        if (!c?.stream || busy || disposed || ws.readyState !== 1) return;
        if (!c.live) return;
        if (c.video.currentTime === previous) return;
        previous = c.video.currentTime;
        const token = c.token;
        busy = true;
        try {
          const frame = await c.frame(final);
          if (c.token !== token || ws.readyState !== 1 || disposed) {
            busy = false;
            return;
          }
          candidate = frame.original;
          ws.send(frame.packet);
        } catch {
          busy = false;
          stop();
          warn("攝影機畫面中斷");
        }
      }
      const timer = setInterval(() => {
        if (disposed || socket.current !== ws) {
          clearInterval(timer);
          return;
        }
        if (Date.now() - last > 3200) {
          set(undefined);
          ws.close();
          return;
        }
        if (ws.readyState === 1) {
          send({ type: "ping" });
          void transmit(finalDue && !document.hidden);
        }
      }, 220);
      ws.onmessage = async (e) => {
        if (disposed || socket.current !== ws) return;
        const state: State = JSON.parse(e.data);
        setConnectionError("");
        last = Date.now();
        if (state.received) busy = false;
        finalDue = state.countdown === 0;
        set(state);
        if (last - sample >= 975) {
          sample = last;
          const point = {
            t: last,
            time: new Date().toTimeString().slice(0, 8),
            lux: state.sensor.measured,
            distance: state.sensor.distance,
            filtered: state.sensor.filtered_lux ?? null,
            led: usesBoardData(state.mode) ? state.level : state.sensor.actual,
            face: state.face.face_brightness ?? null,
          };
          plot((old) => [...old.filter((x) => last - x.t < 30000), point]);
        }
        if (state.updated) refresh();
        if (state.result && candidate) {
          const captured = candidate;
          candidate = undefined;
          stop();
          refresh();
          try {
            const image = await mirroredPhoto(captured);
            if (!disposed)
              setPhoto({
                url: URL.createObjectURL(image),
                blob: image,
                entry: state.result,
              });
          } catch {
            warn("拍攝條件已記錄，但無法產生照片，請重新拍攝。");
          }
        } else if (state.countdown === 0 && !document.hidden)
          void transmit(true);
      };
      ws.onclose = (event) => {
        clearInterval(timer);
        if (!disposed) {
          set(undefined);
          if (event.code === 4001 || event.code === 4002) {
            setConnectionError(
              event.code === 4001
                ? "找不到所選的序列埠，請重新整理清單後再連線。"
                : "無法載入回放，請檢查實測 CSV 檔案。",
            );
            return;
          }
          setConnectionError(
            event.code === 1013
              ? "其他分頁正在使用裝置，請先中斷另一頁的連線。"
              : "等待本機服務重新連線",
          );
          retry = window.setTimeout(connect, 1500);
        }
      };
    }
    connect();
    return () => {
      disposed = true;
      clearTimeout(retry);
      socket.current?.close();
    };
  }, [source]);
  function finish() {
    if (photo) URL.revokeObjectURL(photo.url);
    setPhoto(undefined);
    window.scrollTo(0, 0);
  }
  function retake() {
    finish();
    void start();
  }
  function restartReplay() {
    plot([]);
    send({ type: "restart" });
  }
  return {
    video,
    cam,
    on,
    opening,
    stop,
    start,
    error,
    mode,
    port: source?.port ?? "",
    connectionError,
    restartReplay,
    setMode,
    s,
    send,
    history,
    cfg,
    records,
    refresh,
    photo,
    finish,
    retake,
  };
}
