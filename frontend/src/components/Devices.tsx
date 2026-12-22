import { useEffect, useState } from "react";
import {
  Activity,
  Check,
  Cloud,
  Cpu,
  Monitor,
  Pause,
  Play,
  RefreshCw,
  RotateCcw,
  Unplug,
  Usb,
} from "lucide-react";
import { Card, fmt } from "./Controls";
import { sourceLabel, type Mode, type State, type Send } from "../lib/types";

type Port = { port: string; description: string };
type Props = {
  mode?: Mode;
  port: string;
  s?: State;
  connectionError: string;
  choose: (mode: Mode, port?: string) => void;
};

const sources = [
  {
    id: "mock",
    icon: Monitor,
    title: "模擬模式 Mock",
    subtitle: "自行調整光線、距離和補光",
  },
  {
    id: "replay",
    icon: RotateCcw,
    title: "實測回放",
    subtitle: "重播 276 筆照度和補光指令",
  },
  { id: "usb", icon: Usb, title: "USB 感測", subtitle: "直接讀取 AMB82 MINI" },
  {
    id: "hardware",
    icon: Cpu,
    title: "硬體模式 Hardware",
    subtitle: "透過 MQTT 接收完整感測資料",
  },
] as const;

export function Devices({ mode, port, s, connectionError, choose }: Props) {
  const [ports, setPorts] = useState<Port[]>([]);
  const [selected, select] = useState(port);
  const [loading, setLoading] = useState(false);
  const [problem, setProblem] = useState("");
  const [showUsb, show] = useState(mode === "usb");
  async function scan() {
    setLoading(true);
    setProblem("");
    try {
      const r = await fetch("/api/ports", { cache: "no-store" });
      if (!r.ok) throw Error();
      const { ports: list } = (await r.json()) as { ports: Port[] };
      setPorts(list);
      select((old) =>
        list.some((p) => p.port === old)
          ? old
          : list.find((p) => /CH340|CH341/i.test(p.description))?.port ||
            (list.length === 1 ? list[0].port : ""),
      );
    } catch {
      setPorts([]);
      select("");
      setProblem("讀取清單失敗，請確認本機服務運作中。");
    } finally {
      setLoading(false);
    }
  }
  useEffect(() => {
    if (showUsb) void scan();
  }, [showUsb]);
  return (
    <Card
      icon={<Cpu />}
      title="裝置模式"
      extra={mode && <small>目前使用{sourceLabel[mode]}</small>}
    >
      <div className="source-list">
        {sources.map(({ id, icon: Icon, title, subtitle }) => (
          <button
            key={id}
            aria-label={title}
            aria-pressed={mode === id}
            className={mode === id ? "chosen" : ""}
            onClick={() => {
              show(id === "usb");
              if (id !== "usb" && (id !== mode || connectionError)) choose(id);
            }}
          >
            <Icon />
            <span>
              <b>{title}</b>
              <small>{subtitle}</small>
            </span>
            {mode === id && <Check className="chosen-check" />}
          </button>
        ))}
      </div>
      {showUsb && (
        <div className="port-select">
          <label htmlFor="com-port">選擇 AMB82 MINI 的序列埠</label>
          <div className="port-actions">
            <select
              id="com-port"
              value={selected}
              onChange={(e) => select(e.target.value)}
              disabled={loading || !ports.length}
            >
              <option value="">
                {loading
                  ? "正在讀取…"
                  : ports.length
                    ? "選擇序列埠"
                    : "未偵測到序列埠"}
              </option>
              {ports.map((p) => (
                <option value={p.port} key={p.port}>
                  {p.port} · {p.description}
                </option>
              ))}
            </select>
            <button
              disabled={loading}
              className="btn"
              onClick={scan}
              aria-label="重新整理序列埠"
            >
              <RefreshCw />
            </button>
          </div>
          <p>
            請先關閉 Arduino 序列監控視窗，再用 CH340
            連線。新版開機預設暫停，舊版會先自動補光。連接後選「BH1750
            感光」即可測試燈條，不必開啟攝影機。
          </p>
          {problem && <p className="bad">{problem}</p>}
          <div className="flex gap-2 flex-wrap mt-3">
            <button
              className="btn primary"
              disabled={
                !selected ||
                loading ||
                (selected === port && !!s?.sensor.online)
              }
              onClick={() => choose("usb", selected)}
            >
              <Usb />
              {selected === port && !!port
                ? s?.sensor.online
                  ? "已連接開發板"
                  : "重新連線"
                : "連接開發板"}
            </button>
            {mode === "usb" && (
              <button
                className="btn"
                onClick={() => {
                  show(false);
                  choose("mock");
                }}
              >
                <Unplug />
                中斷 USB
              </button>
            )}
          </div>
        </div>
      )}
      {connectionError && (
        <p className="bad" role="status">
          {connectionError}
        </p>
      )}
      {mode === "mock" && (
        <p>可獨立操作模擬資料。切換模式會關閉相機並清除即時趨勢。</p>
      )}
      {mode === "hardware" && (
        <p>使用 MQTT 光照、距離及 LED 回報。資料中斷時會停止倒數。</p>
      )}
      {mode === "replay" && (
        <p>
          使用 12 月 22
          日的實測紀錄循環播放，不會連接或控制裝置。拍攝紀錄會標示為回放。
        </p>
      )}
      {(mode === "usb" || mode === "replay") && (
        <p>沒有超音波讀值，以攝影機畫面中的臉部占比檢查構圖，不估算公分數。</p>
      )}
    </Card>
  );
}

export function ModelStatus() {
  const [status, setStatus] = useState("尚未檢查");
  const [busy, setBusy] = useState(false);
  async function check() {
    setBusy(true);
    try {
      const res = await fetch("/api/beauty/health", {
        cache: "no-store",
        signal: AbortSignal.timeout(16000),
      });
      const data = await res.json();
      setStatus(
        res.ok && data.online && data.mode === "two_stage_reference"
          ? "卸妝與試妝服務已就緒"
          : data.detail || "服務尚未就緒",
      );
    } catch {
      setStatus("無法取得服務狀態，請稍後重試。");
    } finally {
      setBusy(false);
    }
  }
  return (
    <Card icon={<Cloud />} title="Ubuntu 卸妝與試妝">
      <div className="link-state">
        <b role="status">{busy ? "正在檢查服務…" : status}</b>
        <button className="btn" disabled={busy} onClick={check}>
          <RefreshCw />
          檢查連線
        </button>
      </div>
      <p>
        只檢查服務和預設參考設定。拍攝後需選擇妝容參考照、勾選同意並送出，照片才會傳到
        Ubuntu。
      </p>
    </Card>
  );
}

function UsbLight({ s, send }: { s: State; send: Send }) {
  const a = s.sensor,
    fill = s.portrait!,
    b = s.face.face_brightness,
    lux = fill.source === "lux";
  const [asking, setAsking] = useState(false);
  const available =
    (lux || (s.camera && s.face.face_count != null)) &&
    a.online &&
    a.ack &&
    a.board === "PAUSED" &&
    !fill.active &&
    s.countdown === null;
  useEffect(() => {
    if (!available) setAsking(false);
  }, [available]);
  useEffect(() => setAsking(false), [fill.source]);
  useEffect(() => {
    const hide = () => {
      if (document.hidden) setAsking(false);
    };
    document.addEventListener("visibilitychange", hide);
    return () => document.removeEventListener("visibilitychange", hide);
  }, []);
  const low = fill.target - fill.margin,
    high = fill.target + fill.margin;
  const settings = [
    lux
      ? {
          key: "cutoff",
          label: "熄燈照度",
          min: 100,
          max: 600,
          step: 25,
          value: fill.cutoff,
          unit: " lux",
        }
      : {
          key: "target",
          label: "臉部亮度目標",
          min: 100,
          max: 155,
          value: fill.target,
          unit: "",
        },
    {
      key: "limit",
      label: "補光上限",
      min: 5,
      max: 40,
      value: fill.limit,
      unit: "%",
    },
  ];
  return (
    <Card
      title="智慧補光"
      icon={<Activity />}
      extra={
        <small className="counter">
          {a.port} ·{" "}
          {a.pending
            ? "等待確認"
            : fill.active
              ? a.command === 0
                ? "自動待命"
                : "自動調整"
              : a.board === "PAUSED"
                ? "已暫停"
                : "準備中"}
        </small>
      }
    >
      <div className="tabs fill-source" role="group" aria-label="補光依據">
        {(["lux", "face"] as const).map((source) => (
          <button
            key={source}
            aria-pressed={source === fill.source}
            className={source === fill.source ? "active" : ""}
            disabled={s.countdown !== null}
            onClick={() => {
              if (source !== fill.source) {
                setAsking(false);
                send({ type: "portrait", source });
              }
            }}
          >
            {source === "lux" ? "BH1750 感光" : "人像補光"}
          </button>
        ))}
      </div>
      <div className="board-output">
        {lux ? (
          <span>
            即時照度 (lux)<b>{fmt(a.measured)}</b>
          </span>
        ) : (
          <span>
            臉部亮度<b>{fmt(b)}</b>
          </span>
        )}
        {lux ? (
          <span>
            平滑照度 (lux)<b>{fmt(a.filtered_lux)}</b>
          </span>
        ) : (
          <span>
            感測照度 (lux)<b>{fmt(a.measured)}</b>
          </span>
        )}
        <span>
          LED 指令
          <b className="rose">
            {fmt(a.command)}
            {a.command != null && "%"}
          </b>
        </span>
      </div>
      {lux ? (
        <>
          <div className="exposure-range lux-range" aria-hidden="true">
            {a.filtered_lux != null && (
              <i
                style={{
                  left:
                    Math.min(100, (100 * a.filtered_lux) / fill.cutoff) + "%",
                }}
              />
            )}
          </div>
          <div className="link-state">
            <small>暗 · ≤ {fill.full_lux} lux</small>
            <small>亮 · ≥ {fill.cutoff} lux</small>
          </div>
          <div className="fill-advice" role="status">
            <span>{a.pending ? "等待開發板確認" : s.note}</span>
            {fill.active && fill.lux_target != null && (
              <small>目標 {fill.lux_target}%</small>
            )}
          </div>
        </>
      ) : (
        <>
          <div className="exposure-range" aria-hidden="true">
            <div
              style={{
                left: low / 2.55 + "%",
                width: (high - low) / 2.55 + "%",
              }}
            />
            {b != null && <i style={{ left: b / 2.55 + "%" }} />}
          </div>
          <div className="link-state">
            <small>暗</small>
            <span>
              目標區間 {low}–{high}
            </span>
            <small>亮</small>
          </div>
          <div className={"fill-advice " + (fill.clipped ? "bad" : "")}>
            {!s.camera
              ? "請在智慧拍攝開啟攝影機"
              : fill.active && a.command === 0 && fill.advice === "臉部亮度適中"
                ? "亮度適中，無需補光"
                : fill.advice}
            {b != null && (
              <small>
                高光占比 {s.face.highlight_percent?.toFixed(2) ?? "—"}%
              </small>
            )}
          </div>
          {fill.active && fill.baseline != null && b != null && (
            <p>
              臉部灰階　啟用前 {fmt(fill.baseline)}　→　目前 {fmt(b)}
            </p>
          )}
        </>
      )}
      {settings.map((opt) => (
        <div key={opt.key} className="input fill-control">
          <label>
            {opt.label}
            <b>
              {opt.value}
              {opt.unit}
            </b>
          </label>
          <input
            type="range"
            aria-label={opt.label}
            min={opt.min}
            max={opt.max}
            step={opt.step ?? 5}
            value={opt.value}
            disabled={s.countdown !== null}
            style={{
              backgroundSize:
                ((opt.value - opt.min) * 100) / (opt.max - opt.min) + "% 100%",
            }}
            onChange={(e) =>
              send({ type: "portrait", [opt.key]: +e.target.value })
            }
          />
        </div>
      ))}
      {asking && available ? (
        <div className="confirm-fill" role="group" aria-label="確認補光上限">
          <p>
            {lux
              ? "只依 BH1750 照度調光，遮住時燈條會逐漸變亮。"
              : "將從 0% 開始依人臉調光。"}
            本次上限 {fill.limit}%。
          </p>
          <div className="board-actions">
            <button className="btn" onClick={() => setAsking(false)}>
              取消
            </button>
            <button
              className="btn primary"
              onClick={() => {
                setAsking(false);
                if (!document.hidden)
                  send({ type: "portrait", source: fill.source, enable: true });
              }}
            >
              <Play />
              確認啟用
            </button>
          </div>
        </div>
      ) : (
        <div className="board-actions">
          <button
            className="btn primary"
            disabled={!available}
            onClick={() => setAsking(true)}
          >
            <Play />
            {lux ? "啟用感光補光" : "啟用人像補光"}
          </button>
          <button
            className="btn"
            disabled={
              !a.online ||
              a.pending === "PAUSED" ||
              (a.board === "PAUSED" && !fill.active)
            }
            onClick={() => send({ type: "board", auto: false })}
          >
            <Pause />
            暫停補光
          </button>
        </div>
      )}
      {!lux && !asking && (!fill.active || s.note !== fill.advice) && (
        <p role="status">{s.note}</p>
      )}
      {lux ? (
        <>
          <p>
            不用開相機。啟用後，遮住 BH1750 約 3～5
            秒，再移開手。平滑照度越低，補光越強。
          </p>
          {s.camera && (
            <p className={fill.clipped ? "bad" : ""}>
              此模式不依臉部曝光調光。
              {fill.clipped
                ? "高光過多，請移開手並調低主光。"
                : "拍照前請移開手，若臉過亮可切換人像補光。"}
            </p>
          )}
        </>
      ) : (
        <p>灰階 0–255。臉偏暗才補光，過亮或高光占比達 3% 時歸零。</p>
      )}
      <p>切換補光依據、拍完或切到其他分頁會暫停。</p>
    </Card>
  );
}

export function BoardLight({
  s,
  send,
  restart,
}: {
  s: State;
  send: Send;
  restart: () => void;
}) {
  if (s.portrait) return <UsbLight s={s} send={send} />;
  const a = s.sensor,
    replay = s.mode === "replay";
  const phase = a.pending
    ? "等待確認"
    : a.board === "AUTO"
      ? "自動補光"
      : a.board === "PAUSED"
        ? "已暫停"
        : a.board === "WARMUP"
          ? "準備中"
          : "等待資料";
  const current = a.replay_seconds ?? 0,
    duration = a.duration ?? 0;
  return (
    <Card
      icon={<Activity />}
      title={replay ? "補光紀錄回放" : "開發板補光控制"}
      extra={
        <small className="counter">
          {replay ? "不控制實燈" : a.port || "USB"} · {phase}
        </small>
      }
    >
      <div className="board-output">
        <span>
          LED 指令{" "}
          <b className="rose">
            {fmt(a.command)}
            {a.command != null && "%"}
          </b>
        </span>
        <span>
          目標{" "}
          <b>
            {fmt(a.target)}
            {a.target != null && "%"}
          </b>
        </span>
        <span>
          PWM <b>{fmt(a.pwm)}</b>
        </span>
      </div>
      {replay ? (
        <>
          <progress
            className="timeline"
            max={duration || 1}
            value={current}
            aria-label="回放進度"
          />
          <div className="link-state">
            <span>
              {Math.floor(current)} / {Math.round(duration)} 秒 · 循環回放
            </span>
            <button
              className="textbtn"
              disabled={s.countdown !== null}
              onClick={restart}
            >
              <RotateCcw />
              從頭播放
            </button>
          </div>
        </>
      ) : (
        <>
          <div className="board-actions">
            <button
              className="btn primary"
              disabled={
                !a.online ||
                !a.ack ||
                a.board !== "PAUSED" ||
                !!a.pending ||
                s.countdown !== null
              }
              onClick={() => {
                if (
                  confirm(
                    "開發板將依照度自動補光，燈條可能全亮。請確認電源與接線合適，並避免直視燈條。要啟用嗎？",
                  )
                )
                  send({ type: "board", auto: true });
              }}
            >
              <Play />
              啟用自動補光
            </button>
            <button
              className="btn"
              disabled={!a.online || a.pending === "PAUSED"}
              onClick={() => send({ type: "board", auto: false })}
            >
              <Pause />
              暫停補光
            </button>
          </div>
          {s.note && (
            <p role="status" className={a.online ? "" : "bad"}>
              {s.note}
            </p>
          )}
        </>
      )}
      <p>
        燈條亮度需現場確認。
        {!replay &&
          "暫停時仍可讀取照度，目標值僅供參考。USB 中斷時無法確認燈條是否關閉。"}
      </p>
    </Card>
  );
}
