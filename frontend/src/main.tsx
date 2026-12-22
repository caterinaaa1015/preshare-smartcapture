import { createRoot } from "react-dom/client";
import { useState } from "react";
import {
  Aperture,
  Camera,
  CameraOff,
  SwitchCamera,
  FlipHorizontal2,
  Activity,
  History,
  Settings2,
  ChevronDown,
  ScanFace,
  SlidersHorizontal,
  Monitor,
  Timer,
  LockKeyhole,
  Power,
  Cpu,
  Info,
  ShieldCheck,
  ScanLine,
  Maximize,
  Minimize,
  Wifi,
  WifiOff,
  Sparkles,
} from "lucide-react";
import {
  Conditions,
  Sensors,
  Light,
  Quality,
  Simulation,
  Card,
} from "./components/Controls";
import { Charts, Records, Result } from "./components/Reports";
import { Devices, ModelStatus, BoardLight } from "./components/Devices";
import { sourceLabel, usesBoardData } from "./lib/types";
import { useStudio } from "./lib/useStudio";
import "@fontsource-variable/inter";
import "@fontsource-variable/noto-sans-tc";
import "./styles.css";

const nav = ["智慧拍攝", "感測器監控", "拍攝紀錄", "系統設定"];
const icons = [Camera, Activity, History, Settings2];
const labels: Record<string, string> = {
  light_dark: "照度下限 (lux)",
  light_bright: "照度上限 (lux)",
  distance_near: "距離下限 (cm)",
  distance_far: "距離上限 (cm)",
  face_brightness_low: "臉部亮度下限",
  face_brightness_high: "臉部亮度上限",
  max_side_brightness_difference: "左右亮度差上限",
  min_sharpness: "清晰度下限",
  stable_seconds: "穩定時間 (秒)",
  data_stale_seconds: "資料有效期 (秒)",
};
function App() {
  const studio = useStudio();
  const {
    s,
    send,
    on,
    start,
    stop,
    video,
    opening,
    error,
    mode,
    setMode,
    history,
    photo,
    records,
    retake,
  } = studio;
  const [page, go] = useState(0),
    [mirror, flip] = useState(true),
    [panel, expand] = useState(false),
    [large, zoom] = useState(false),
    [guide, outline] = useState(true);
  const mock = mode === "mock",
    board = usesBoardData(mode),
    online = s?.sensor.online,
    face = s?.face;
  const countdown = s?.countdown,
    active = countdown != null;
  let hint = s?.guide ?? "正在連線至本機服務…";
  if (mirror && hint.includes("畫面"))
    hint = hint.includes("左側")
      ? hint.replace("左側", "右側")
      : hint.replace("右側", "左側");
  const common = s && { s, send };
  const lamp =
    common &&
    (board ? (
      <BoardLight {...common} restart={studio.restartReplay} />
    ) : (
      <Light {...common} />
    ));
  const reconnect = studio.connectionError || "正在連線至本機服務…";
  function change(n: number) {
    if (active) send({ type: "cancel" });
    go(n);
    if (n === 2) studio.refresh();
    zoom(false);
    window.scrollTo(0, 0);
  }
  function controls() {
    expand(!panel);
    if (!panel)
      setTimeout(
        () =>
          document
            .getElementById("simulation")
            ?.scrollIntoView({ block: "nearest", behavior: "smooth" }),
        60,
      );
  }
  return (
    <>
      <nav>
        <div className="shell bar">
          <div className="brand">
            <Aperture />
            PreShare
          </div>
          <div className="navlinks">
            {nav.map((n, i) => {
              const Icon = icons[i];
              return (
                <button
                  disabled={!!photo}
                  key={n}
                  onClick={() => change(i)}
                  className={page === i ? "selected" : ""}
                >
                  <Icon />
                  {n}
                </button>
              );
            })}
          </div>
          <div className="mode">
            <button disabled={!!photo} onClick={() => change(3)}>
              {mock ? <Monitor /> : <Cpu />}
              {mode ? sourceLabel[mode] : "連線中"}
              <ChevronDown />
            </button>
            <span className={online ? "green" : "bad"}>
              {online ? <Wifi /> : <WifiOff />}
              {!s
                ? "服務未連線"
                : !online
                  ? "裝置未連線"
                  : mock
                    ? "模擬中"
                    : mode === "replay"
                      ? "回放中"
                      : "裝置已連線"}
            </span>
          </div>
        </div>
      </nav>
      <main className="shell">
        <header className="heading">
          <h1>
            {photo ? "拍攝完成" : nav[page]}{" "}
            <span>
              {photo
                ? "Photo Preview"
                : [
                    "Smart Capture",
                    "Sensor Monitor",
                    "Capture History",
                    "Settings",
                  ][page]}
            </span>
          </h1>
          {page < 2 && s?.mock && !photo && (
            <button className="btn" onClick={controls}>
              <SlidersHorizontal />
              {panel ? "收合模擬控制" : "模擬控制"}
              <ChevronDown className={panel ? "rotate-180" : ""} />
            </button>
          )}
        </header>
        {photo &&
          mode === "usb" &&
          !(s?.sensor.ack && s.sensor.board === "PAUSED") && (
            <div role="status" className="link-state card mb-3">
              <b className="bad">
                {!online
                  ? "USB 已中斷，無法確認補光是否暫停。"
                  : "等待開發板確認暫停補光。"}
              </b>
              {online && (
                <button
                  className="btn"
                  disabled={!!s?.sensor.pending}
                  onClick={() => send({ type: "board", auto: false })}
                >
                  暫停補光
                </button>
              )}
            </div>
          )}
        {photo && (
          <Result
            photo={photo}
            entry={records.find((r) => r.id === photo.entry.id)}
            retake={retake}
            finish={() => {
              studio.finish();
              change(0);
            }}
          />
        )}
        <div
          className={"gridMain " + (large ? "big" : "")}
          hidden={page !== 0 || !!photo}
        >
          <div className="stack">
            <section className="card camera">
              <div className="stage">
                <div
                  className={"feed " + (mirror ? "mirror" : "")}
                  style={{
                    aspectRatio: on
                      ? String(
                          (video.current?.videoWidth || 16) /
                            (video.current?.videoHeight || 9),
                        )
                      : "16/9",
                  }}
                >
                  <video
                    ref={video}
                    playsInline
                    muted
                    style={{ opacity: on ? 1 : 0 }}
                  />
                  {on &&
                    face?.faces?.map((f, i) => (
                      <div
                        className="box"
                        key={i}
                        style={{
                          left: f.x * 100 + "%",
                          top: f.y * 100 + "%",
                          width: f.w * 100 + "%",
                          height: f.h * 100 + "%",
                        }}
                      />
                    ))}
                </div>
                {guide && <div className="oval" />}
                <div className="stageHead">
                  <span className={on ? "live" : ""}>
                    <i />
                    {on ? "即時預覽" : "攝影機未開啟"}
                  </span>
                  <button
                    onClick={() => zoom(!large)}
                    title={large ? "縮小預覽" : "放大預覽"}
                  >
                    {large ? <Minimize /> : <Maximize />}
                  </button>
                </div>
                {!on && (
                  <div className="welcome">
                    <div className="camLogo">
                      <Camera />
                      <Sparkles />
                    </div>
                    <h3>{opening ? "正在連接攝影機" : "準備好拍攝了嗎？"}</h3>
                    <div>開啟攝影機，開始即時人像分析</div>
                    <button
                      className="btn primary"
                      onClick={() => start()}
                      disabled={opening}
                    >
                      <Power />
                      開啟攝影機
                    </button>
                  </div>
                )}
                {active && (
                  <button
                    className="count"
                    onClick={() => send({ type: "cancel" })}
                  >
                    <strong key={countdown && Math.ceil(countdown)}>
                      {Math.ceil(countdown!) || "✓"}
                    </strong>
                    <span>點擊取消倒數</span>
                  </button>
                )}
                {on && (
                  <div className="guide">
                    <ScanFace />
                    {hint}
                  </div>
                )}
              </div>
              <div className="tools">
                <div>
                  <button
                    title="切換攝影機"
                    onClick={() => start(true)}
                    disabled={
                      !on || (studio.cam.current?.devices.length ?? 0) < 2
                    }
                  >
                    <SwitchCamera />
                    切換鏡頭
                  </button>
                  <button
                    title="鏡像預覽"
                    className={mirror ? "tinted" : ""}
                    onClick={() => flip(!mirror)}
                  >
                    <FlipHorizontal2 />
                    鏡像預覽
                  </button>
                </div>
                <button
                  className="shutter"
                  aria-label="拍攝照片"
                  disabled={!s?.ready || active || !on}
                  onClick={() => send({ type: "start" })}
                >
                  <Camera />
                </button>
                <div>
                  <button
                    className={guide ? "tinted" : ""}
                    onClick={() => outline(!guide)}
                  >
                    <ScanLine />
                    構圖輔助
                  </button>
                  <button onClick={stop} disabled={!on && !opening}>
                    <CameraOff />
                    關閉相機
                  </button>
                </div>
              </div>
              <div className={"strip " + (s?.ready ? "ready" : "")}>
                {s?.ready ? <ShieldCheck /> : <LockKeyhole />}
                <span>
                  {error ||
                    (!s
                      ? reconnect
                      : active
                        ? "倒數中，請保持姿勢"
                        : s.ready
                          ? "條件穩定，可以拍攝"
                          : on || s.dev
                            ? hint
                            : online
                              ? "開啟攝影機後，系統會自動檢查拍攝條件"
                              : hint)}
                </span>
                <small>
                  <Timer />3 秒倒數
                </small>
              </div>
              {s?.cancelled && (
                <p className="bad">倒數已取消 · {s.cancelled}</p>
              )}
            </section>
            {page === 0 && !photo && <Charts history={history} mode={mode} />}
            <div className="privacy">
              <ShieldCheck />
              拍攝分析在本機完成。使用美妝服務時，確認後才會傳送照片。
            </div>
          </div>
          <aside className="stack">
            {common ? (
              <>
                {common.s.portrait && lamp}
                <Conditions s={common.s} />
                <Sensors s={common.s} />
                {!common.s.portrait && lamp}
                <Quality s={common.s} />
                {page === 0 && !photo && (
                  <Simulation {...common} open={panel} toggle={controls} />
                )}
              </>
            ) : (
              <section className="card">{reconnect}</section>
            )}
          </aside>
        </div>
        {!photo && page === 1 && !common && (
          <section className="card">{reconnect}</section>
        )}
        {!photo && page === 1 && common && (
          <div className="gridMain">
            <div className="stack">
              <Charts history={history} mode={mode} />
              <Sensors s={common.s} />
              <Quality s={common.s} />
            </div>
            <div className="stack">
              {lamp}
              {mock && (
                <section className="card">
                  <h2>
                    <History />
                    開發板實測紀錄
                  </h2>
                  <button
                    className="btn"
                    onClick={() => {
                      setMode("replay");
                      expand(false);
                    }}
                  >
                    <Activity />
                    播放 276 筆實測資料
                  </button>
                  <p>不需連接燈條或開發板。切換時會關閉相機。</p>
                </section>
              )}
              <Simulation {...common} open={panel} toggle={controls} />
            </div>
          </div>
        )}
        {!photo && page === 2 && <Records records={records} />}
        {!photo && page === 3 && (
          <div className="gridMain">
            <div className="stack">
              <Devices
                mode={mode}
                port={studio.port}
                s={s}
                connectionError={studio.connectionError}
                choose={(m, p) => {
                  setMode(m, p);
                  expand(false);
                }}
              />
              <ModelStatus />
              <Card icon={<Info />} title="暫定測試門檻">
                <div className="details">
                  {Object.entries(labels)
                    .filter(
                      ([k]) =>
                        !board ||
                        (!k.startsWith("distance_") &&
                          k !== "data_stale_seconds"),
                    )
                    .map(([k, n]) => (
                      <div key={k}>
                        {n}
                        <b>{studio.cfg[k]}</b>
                      </div>
                    ))}
                  {board && (
                    <div>
                      臉部占比
                      <b>
                        {(studio.cfg.min_face_ratio * 100).toFixed(1)}–
                        {studio.cfg.max_face_ratio * 100}%
                      </b>
                    </div>
                  )}
                </div>
                <p>
                  修改 backend/app/config.py
                  後重新啟動。不同膚色、鏡頭曝光與解析度都可能影響分析結果，請先透過實驗校正。
                </p>
              </Card>
            </div>
            {common && !mock && (
              <div className="stack">
                {lamp}
                <Sensors s={common.s} />
              </div>
            )}
            {common && mock && (
              <Simulation
                {...common}
                open={true}
                toggle={() => {
                  expand(true);
                  go(1);
                }}
              />
            )}
          </div>
        )}
      </main>
    </>
  );
}
createRoot(document.getElementById("root")!).render(<App />);
