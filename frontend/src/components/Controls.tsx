import { useState, type ReactNode } from "react";
import {
  Check,
  Minus,
  AlertCircle,
  ShieldCheck,
  Sun,
  Lightbulb,
  ScanFace,
  SlidersHorizontal,
  ChevronDown,
  Ruler,
  SunMedium,
  SunDim,
  Power,
  Activity,
} from "lucide-react";
import {
  usesBoardData,
  sourceLabel,
  type State,
  type Send,
} from "../lib/types";
export type Props = { s: State; send: Send };
export const fmt = (n: number | null | undefined) =>
  n == null ? "—" : String(Math.round(n * 10) / 10);
export function Card({
  icon,
  title,
  extra,
  children,
}: {
  icon: ReactNode;
  title: string;
  extra?: ReactNode;
  children: ReactNode;
}) {
  return (
    <section className="card">
      <h2>
        {icon}
        {title}
        <span className="ml-auto">{extra}</span>
      </h2>
      {children}
    </section>
  );
}
export function Conditions({ s }: { s: State }) {
  const count = s.checks.filter((c) => c.status === "pass").length;
  return (
    <Card
      icon={<ShieldCheck />}
      title="即時拍攝條件"
      extra={
        <small className="counter">
          {count} / {s.checks.length} 通過
        </small>
      }
    >
      <div className="checks">
        {s.checks.map((c) => (
          <div className={c.status} key={c.name} title={c.hint}>
            <i>
              {c.status === "pass" ? (
                <Check />
              ) : c.status === "fail" ? (
                <AlertCircle />
              ) : (
                <Minus />
              )}
            </i>
            {c.name}
            {c.status === "skip" && <small>略過</small>}
          </div>
        ))}
      </div>
      {s.dev && <p>開發測試中，僅檢查感測與補光。拍照需攝影機有畫面。</p>}
    </Card>
  );
}
export function Sensors({ s }: { s: State }) {
  const m = s.mode === "mock",
    board = usesBoardData(s.mode),
    a = s.sensor;
  const labels: Record<string, string> = {
    OK: "適中",
    WAIT: "確認中",
    ERROR: "異常",
    NEAR: "過近",
    FAR: "過遠",
    BRIGHT: "過亮",
    DARK: "過暗",
  };
  return (
    <Card
      icon={<Activity />}
      title="環境感測資訊"
      extra={<small>{sourceLabel[s.mode]}</small>}
    >
      <div className="readings">
        {[
          [
            <Sun />,
            m ? "回讀照度" : s.mode === "replay" ? "回放照度" : "實測照度",
            a.measured,
            "lux",
            s.light_state,
          ],
          board
            ? [<SunMedium />, "平滑照度", a.filtered_lux, "lux", null]
            : [<Ruler />, "拍攝距離", a.distance, "cm", s.distance_state],
        ].map(([icon, name, value, unit, status]) => (
          <div key={String(name)}>
            <div className="flex items-center gap-1">
              {icon}
              {name}
              {status && (
                <small className={"ml-auto tag " + status}>
                  {labels[String(status)]}
                </small>
              )}
            </div>
            <strong>{fmt(value as number)}</strong> {unit}
          </div>
        ))}
      </div>
      {board ? (
        <p>構圖依臉部占比判斷，未量測距離。</p>
      ) : (
        <footer>
          <span>原始照度　{fmt(a.ambient)} lux</span>
          <span>距離中位數　{fmt(s.median)} cm</span>
        </footer>
      )}
    </Card>
  );
}
export function Light({ s, send }: Props) {
  const [saved, save] = useState(50);
  const level = (n: number) => {
    if (n) save(n);
    send({ type: "manual", level: n });
  };
  return (
    <Card
      icon={<Lightbulb />}
      title="智慧補光控制"
      extra={
        <div className="tabs">
          {["自動", "手動"].map((n, i) => (
            <button
              key={n}
              className={s.auto === (i === 0) ? "active" : ""}
              onClick={() =>
                send({ type: "light", auto: i === 0, level: s.level })
              }
            >
              {n}
            </button>
          ))}
        </div>
      }
    >
      <div className="flex items-center justify-between">
        <span>LED 亮度指令</span>
        <b className="rose">{s.level}%</b>
      </div>
      <div className="flex items-center gap-3 slider">
        <SunDim />
        <input
          aria-label="LED 亮度"
          type="range"
          disabled={s.auto}
          value={s.level ?? 0}
          onChange={(e) => level(+e.target.value)}
          style={{ backgroundSize: (s.level ?? 0) + "% 100%" }}
        />
        <SunMedium />
        {!s.auto && (
          <button
            className={"tool " + (s.level ? "active" : "")}
            title="LED 開關"
            onClick={() => level(s.level ? 0 : saved)}
          >
            <Power />
          </button>
        )}
      </div>
      <footer>
        <span className={s.sensor.ack ? "green" : "bad"}>
          {s.sensor.ack ? "● 回報 " + s.sensor.actual + "%" : "● 未收到回報"}
        </span>
        <span>{s.note}</span>
      </footer>
      {s.mock && <p>模擬補光只改變照度回讀，無法改變實際臉部亮度。</p>}
      {s.auto && (
        <button className="textbtn" onClick={() => send({ type: "reset" })}>
          重設自動補光
        </button>
      )}
    </Card>
  );
}
export function Quality({ s }: { s: State }) {
  const a = s.face;
  return (
    <Card
      icon={<ScanFace />}
      title="影像品質分析"
      extra={<small>攝影機實測</small>}
    >
      <div className="details">
        {Object.entries({
          人臉數: a.face_count,
          畫面占比: a.face_ratio == null ? "—" : fmt(a.face_ratio * 100) + "%",
          "平均亮度（0–255）": a.face_brightness,
          左右亮度差: a.brightness_difference,
          高光占比:
            a.highlight_percent == null
              ? "—"
              : a.highlight_percent.toFixed(2) + "%",
          暗部占比:
            a.shadow_percent == null ? "—" : a.shadow_percent.toFixed(2) + "%",
          左側亮度: a.left_face_brightness,
          右側亮度: a.right_face_brightness,
          清晰度: a.sharpness_score,
          臉部姿態: a.pose_ok == null ? "—" : a.pose_ok ? "正向" : "待調整",
        }).map(([name, val]) => (
          <div key={name}>
            {name}
            <b>{val ?? "—"}</b>
          </div>
        ))}
      </div>
      <p>
        高光和暗部占比分別是臉部橢圓區域內極亮、極暗像素的百分比。瞳孔也可能算入暗部。左右以原始影像為準，灰階值與環境照度（lux）分開計算。
      </p>
    </Card>
  );
}
const scenarios: [string, number, number, string?][] = [
  ["正常環境", 500, 55],
  ["環境過暗", 100, 55],
  ["環境過亮", 2500, 55],
  ["距離過近", 500, 20],
  ["距離過遠", 500, 150],
  ["過暗且過遠", 100, 150],
  ["光照感測異常", 500, 55, "light"],
  ["超音波異常", 500, 55, "distance"],
  ["裝置離線", 500, 55, "offline"],
  ["補光無反應", 100, 55, "led"],
];
export function Simulation({
  s,
  send,
  open,
  toggle,
}: Props & { open: boolean; toggle: () => void }) {
  const m = s.mock;
  if (!m) return null;
  return (
    <section className="card sim" id="simulation">
      <button
        className="flex w-full items-center gap-2"
        aria-expanded={open}
        onClick={toggle}
      >
        <SlidersHorizontal />
        感測器模擬控制
        <ChevronDown className={"ml-auto " + (open ? "rotate-180" : "")} />
      </button>
      {open && (
        <div>
          <label className="switch">
            <input
              type="checkbox"
              checked={s.dev}
              onChange={(e) => send({ type: "dev", on: e.target.checked })}
            />
            開發測試模式
          </label>
          <p>
            {s.dev
              ? "已略過攝影機與人臉品質判斷，可獨立測試補光。"
              : "完整模式需單一人臉才能自動補光。"}
          </p>
          {(["lux", "distance", "gain"] as const).map((key, i) => {
            const min = i === 1 ? 2 : 0,
              max = i === 1 ? 400 : 3000,
              name = ["原始照度 (lux)", "拍攝距離 (cm)", "最大補光增量 (lux)"][
                i
              ];
            const change = (v: number) =>
              send({
                type: "mock",
                [key]: Math.max(min, Math.min(max, v)),
                fault: m.fault,
              });
            return (
              <div className="input" key={key}>
                <label>
                  {name}
                  <input
                    aria-label={name + " 數值"}
                    type="number"
                    min={min}
                    max={max}
                    key={m[key]}
                    defaultValue={m[key]}
                    onKeyDown={(e) => {
                      if (e.key === "Enter") e.currentTarget.blur();
                    }}
                    onBlur={(e) => {
                      change(+e.target.value);
                      e.target.value = String(
                        Math.max(min, Math.min(max, +e.target.value)),
                      );
                    }}
                  />
                </label>
                <input
                  aria-label={name}
                  min={min}
                  max={max}
                  type="range"
                  value={m[key]}
                  style={{
                    backgroundSize:
                      ((m[key] - min) * 100) / (max - min) + "% 100%",
                  }}
                  onChange={(e) => change(+e.target.value)}
                />
              </div>
            );
          })}
          <div className="scenes">
            {scenarios.map(([label, lux, distance, fault = ""]) => (
              <button
                key={label}
                className={
                  m.fault === fault && m.lux === lux && m.distance === distance
                    ? "active"
                    : ""
                }
                onClick={() => send({ type: "mock", lux, distance, fault })}
              >
                {label}
              </button>
            ))}
          </div>
        </div>
      )}
    </section>
  );
}
