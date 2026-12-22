import {
  ResponsiveContainer,
  AreaChart,
  Area,
  Tooltip,
  YAxis,
  XAxis,
  CartesianGrid,
} from "recharts";
import {
  ChartNoAxesCombined,
  Download,
  History,
  RotateCcw,
  Sparkles,
  Check,
} from "lucide-react";
import { Beauty } from "./Beauty";
import { useState } from "react";
import { Card } from "./Controls";
import { fmt } from "./Controls";
import {
  usesBoardData,
  type Mode,
  type Sample,
  type Entry,
  type Photo,
  type Metadata,
} from "../lib/types";
const series = [
  ["lux", "回讀照度", "lux", "#c4828c"],
  ["distance", "拍攝距離", "cm", "#75a68c"],
  ["led", "LED 回報", "%", "#d9a05b"],
  ["face", "臉部亮度", "0–255", "#9686b3"],
] as const;
const boardSeries = [
  ["lux", "感測照度", "lux", "#c4828c"],
  ["filtered", "平滑照度", "lux", "#75a68c"],
  ["led", "LED 指令", "%", "#d9a05b"],
  series[3],
] as const;
export function Charts({ history, mode }: { history: Sample[]; mode?: Mode }) {
  const signals = usesBoardData(mode) ? boardSeries : series;
  return (
    <Card
      icon={<ChartNoAxesCombined />}
      title={mode === "replay" ? "感測回放與即時人像" : "即時數據趨勢"}
      extra={<small>最近 30 秒</small>}
    >
      <div className="charts">
        {signals.map(([k, name, unit, color]) => (
          <div key={k}>
            <header>
              <i style={{ background: color }} />
              {name}
              <small>{unit}</small>
            </header>
            <strong>{history.at(-1)?.[k] ?? "—"}</strong>
            <ResponsiveContainer width="100%" height={86}>
              <AreaChart
                data={history}
                margin={{ left: 1, right: 4, top: 5, bottom: 2 }}
              >
                <CartesianGrid vertical={false} stroke="#f0ebea" />
                <XAxis hide dataKey="time" />
                <YAxis
                  width={32}
                  tickCount={3}
                  fontSize={10}
                  axisLine={false}
                  tickLine={false}
                  domain={[0, k === "face" ? 255 : k === "led" ? 100 : "auto"]}
                />
                <Tooltip />
                <Area
                  type="linear"
                  dot={history.length === 1}
                  dataKey={k}
                  name={name}
                  stroke={color}
                  strokeWidth={2}
                  fill={color}
                  fillOpacity={0.11}
                  isAnimationActive={false}
                />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        ))}
      </div>
    </Card>
  );
}
const fields: Partial<Record<keyof Metadata, string>> = {
  distance_cm: "距離中位數 (cm)",
  ambient_light_lux: "原始照度 (lux)",
  measured_light_lux: "回讀照度 (lux)",
  led_command_percent: "LED 指令 (%)",
  led_brightness_percent: "LED 回報 (%)",
  face_brightness: "臉部亮度 (0–255)",
  left_face_brightness: "左側亮度",
  right_face_brightness: "右側亮度",
  brightness_difference: "左右亮度差",
  sharpness_score: "清晰度",
  face_count: "人臉數",
};
const boardFields = {
  measured_light_lux: "感測照度 (lux)",
  filtered_light_lux: "平滑照度 (lux)",
  led_target_percent: "補光目標 (%)",
  led_command_percent: "LED 指令 (%)",
  led_pwm: "PWM (0–255)",
  board_state: "補光狀態",
  face_ratio: "臉部占比 (%)",
  face_brightness: fields.face_brightness,
  left_face_brightness: fields.left_face_brightness,
  right_face_brightness: fields.right_face_brightness,
  brightness_difference: fields.brightness_difference,
  sharpness_score: fields.sharpness_score,
  face_count: fields.face_count,
};
function describe(source: string) {
  switch (source) {
    case "replay":
      return "實測回放（歷史資料）";
    case "usb":
      return "USB 感測";
    case "hardware":
      return "硬體模式（MQTT）";
    case "mock":
      return "模擬模式";
    default:
      return "來源未記錄";
  }
}
function Summary({ e }: { e: Entry }) {
  const r = e.record;
  const board = usesBoardData(r.data_source);
  const columns = board
    ? {
        ...boardFields,
        ...(r.fill_target != null || r.fill_source
          ? {
              highlight_percent: "高光占比 (%)",
              shadow_percent: "暗部占比 (%)",
              ...(r.fill_source === "lux"
                ? { fill_cutoff_lux: "熄燈照度 (lux)" }
                : { fill_target: "臉部亮度目標" }),
              fill_limit: "補光上限 (%)",
            }
          : {}),
        ...(r.data_source === "replay"
          ? { replay_seconds: "回放位置 (秒)" }
          : {}),
      }
    : fields;
  return (
    <div className="summary">
      <b>{new Date(r.timestamp).toLocaleString("zh-TW")}</b>
      <p>
        {describe(r.data_source)} · 影像由攝影機分析
        {r.fill_source &&
          (r.fill_source === "lux" ? " · BH1750 感光" : " · 人像補光")}
        {r.capture_status === "development" && " · 開發測試"}
        {board && " · 未量測距離與燈條實際亮度"}
      </p>
      <table>
        <thead>
          <tr>
            <th>條件</th>
            <th>倒數前</th>
            <th>拍攝時</th>
            <th>拍攝後</th>
          </tr>
        </thead>
        <tbody>
          {Object.entries(columns).map(([k, v]) => (
            <tr key={k}>
              <td>{v}</td>
              {[e.before, r, e.after].map((item, i) => (
                <td key={i}>
                  {k === "face_ratio" && item?.face_ratio != null
                    ? fmt(item.face_ratio * 100)
                    : (item?.[k as keyof Metadata] ?? "—")}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
      <p>拍攝後已關閉相機，僅記錄感測資料。缺值以「—」表示。</p>
      <a className="btn" href={"/api/records.csv?id=" + e.id}>
        <Download />
        下載本次紀錄
      </a>
    </div>
  );
}
export function Records({ records }: { records: Entry[] }) {
  return (
    <Card
      title="拍攝紀錄"
      icon={<History />}
      extra={
        records.length ? (
          <a className="btn" href="/api/records.csv">
            <Download />
            匯出全部 CSV
          </a>
        ) : null
      }
    >
      {records.length ? (
        records.map((e, i) => (
          <details key={e.id} open={i === 0}>
            <summary>
              {new Date(e.record.timestamp).toLocaleString("zh-TW")}　
              {describe(e.record.data_source)}　
              {e.record.distance_cm != null && e.record.distance_cm + " cm　"}
              {fmt(e.record.measured_light_lux)} lux
            </summary>
            <Summary e={e} />
          </details>
        ))
      ) : (
        <p>目前沒有拍攝紀錄。拍攝後會在此保留數據，照片需另外下載。</p>
      )}
    </Card>
  );
}
export function Result({
  photo,
  entry,
  retake,
  finish,
}: {
  photo: Photo;
  entry?: Entry;
  retake: () => void;
  finish: () => void;
}) {
  const [busy, setBusy] = useState(false);
  const [pendingDelete, setPendingDelete] = useState(false);
  function leave(next: () => void) {
    if (
      !pendingDelete ||
      confirm("離開後，Ubuntu 仍會保留本次資料，且此頁將無法再刪除。確定繼續？")
    )
      next();
  }
  return (
    <div className="gridMain">
      <div className="stack">
        <section className="card">
          <img className="photo" src={photo.url} alt="拍攝照片" />
          <div className="flex gap-3 mt-4 flex-wrap">
            <button
              className="btn"
              disabled={busy}
              onClick={() => leave(retake)}
            >
              <RotateCcw />
              重新拍攝
            </button>
            <a
              className="btn primary"
              href={photo.url}
              download={"PreShare-" + photo.entry.id + ".jpg"}
            >
              <Download />
              儲存照片
            </a>
            <button
              className="btn"
              onClick={() =>
                document
                  .getElementById("makeup")
                  ?.scrollIntoView({ behavior: "smooth", block: "start" })
              }
            >
              <Sparkles />
              卸妝與試妝
            </button>
            <button
              className="btn"
              disabled={busy}
              onClick={() => leave(finish)}
            >
              <Check />
              完成
            </button>
          </div>
          <p>照片已左右翻轉，離開此頁前請先下載。</p>
        </section>
        <div id="makeup">
          <Beauty
            photo={photo}
            busy={busy}
            setBusy={setBusy}
            setPendingDelete={setPendingDelete}
          />
        </div>
      </div>
      <Card title="拍攝條件比較" icon={<History />}>
        <Summary e={entry ?? photo.entry} />
      </Card>
    </div>
  );
}
