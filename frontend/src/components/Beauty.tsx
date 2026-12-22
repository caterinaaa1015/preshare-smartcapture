import { useEffect, useRef, useState } from "react";
import {
  Download,
  RefreshCw,
  Trash2,
  Upload,
  WandSparkles,
} from "lucide-react";
import type { Photo } from "../lib/types";
import "./beauty.css";

type Run = {
  run_id: string | null;
  delete_token?: string | null;
  images: Partial<Record<"makeup" | "removed" | "transferred", string>>;
  warning?: string;
};
const connected = "Ubuntu 已連線";
const maxBytes = 8 * 1024 * 1024;
type Props = {
  photo: Photo;
  busy: boolean;
  setBusy: (b: boolean) => void;
  setPendingDelete: (b: boolean) => void;
};

async function api(path: string, options: RequestInit = {}) {
  const res = await fetch("/api/beauty/" + path, {
    cache: "no-store",
    redirect: "error",
    ...options,
  }).catch(() => {
    throw new Error("無法連上本機 PreShare，請確認服務已啟動");
  });
  if (res.status === 404)
    throw new Error("請重新啟動 PreShare 後端以載入美妝服務");
  const data = await res.json().catch(() => null);
  if (!data || typeof data !== "object")
    throw new Error("PreShare 回應異常，請確認本機服務");
  if (!res.ok)
    throw new Error(
      typeof data.detail === "string" ? data.detail : "模型服務回應異常",
    );
  return data;
}
async function checkModel() {
  const data = await api("health");
  if (data.online !== true || data.mode !== "two_stage_reference")
    throw new Error("Ubuntu 卸妝與試妝服務尚未就緒");
}
function encode(file: Blob) {
  return new Promise<string>((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result).split(",")[1]);
    reader.onerror = () => reject(new Error("照片讀取失敗"));
    reader.readAsDataURL(file);
  });
}
function UploadSlot({
  title,
  hint,
  file,
  choose,
  disabled,
}: {
  title: string;
  hint: string;
  file?: File;
  choose: (f?: File) => void;
  disabled: boolean;
}) {
  const [url, setUrl] = useState("");
  useEffect(() => {
    if (!file) {
      setUrl("");
      return;
    }
    const src = URL.createObjectURL(file);
    setUrl(src);
    return () => URL.revokeObjectURL(src);
  }, [file]);
  return (
    <label className="reference">
      {url ? (
        <img src={url} alt={title} onError={() => choose(undefined)} />
      ) : (
        <Upload />
      )}
      <span>
        <b>{title}</b>
        <small>{file?.name || hint}</small>
      </span>
      <input
        type="file"
        aria-label={title}
        accept="image/jpeg,image/png,image/webp"
        disabled={disabled}
        onChange={(e) => {
          const file = e.target.files?.[0];
          if (file) choose(file);
          e.target.value = "";
        }}
      />
    </label>
  );
}
export function Beauty({ photo, busy, setBusy, setPendingDelete }: Props) {
  const inFlight = useRef(false);
  const [style, setStyle] = useState<File>();
  const [consent, allow] = useState(false);
  const [network, status] = useState("檢查連線中…"),
    [checking, check] = useState(false);
  const [run, result] = useState<Run>(),
    [error, warn] = useState(""),
    [note, info] = useState("");
  const [view, show] = useState<"removed" | "transferred">("removed"),
    [split, slide] = useState(50);
  const [compare, toggle] = useState(false);
  async function health() {
    check(true);
    status("檢查連線中…");
    try {
      await checkModel();
      status(connected);
    } catch (e) {
      status((e as Error).message);
    } finally {
      check(false);
    }
  }
  useEffect(() => {
    void health();
  }, []);
  useEffect(() => {
    if (!busy && !run?.delete_token) return;
    const guard = (e: BeforeUnloadEvent) => {
      e.preventDefault();
      e.returnValue = true;
    };
    window.addEventListener("beforeunload", guard);
    return () => window.removeEventListener("beforeunload", guard);
  }, [busy, run?.delete_token]);
  function reset() {
    result(undefined);
    setStyle(undefined);
    allow(false);
    setPendingDelete(false);
    toggle(false);
    slide(50);
    warn("");
    info("");
  }
  function choose(file?: File) {
    const valid =
      file &&
      file.size &&
      file.size <= maxBytes &&
      ["image/jpeg", "image/png", "image/webp"].includes(file.type);
    setStyle(valid ? file : undefined);
    allow(false);
    info("");
    warn(
      valid ? "" : "無法讀取參考照，請重新選擇 8 MB 以內的 JPG、PNG 或 WebP。",
    );
  }
  async function submit() {
    if (
      !style ||
      !consent ||
      busy ||
      inFlight.current ||
      run ||
      network !== connected
    )
      return;
    inFlight.current = true;
    setBusy(true);
    warn("");
    info("正在確認連線…");
    let sending = false;
    try {
      if (photo.blob.size > maxBytes) throw new Error("每張照片須在 8 MB 以內");
      await checkModel().catch((e) => {
        status(e.message);
        throw e;
      });
      const [makeup, style_reference] = await Promise.all(
        [photo.blob, style].map(encode),
      );
      info("正在執行卸妝與試妝，請保持頁面開啟…");
      sending = true;
      const data: Run = await api("run", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-PreShare-Consent": "upload",
        },
        body: JSON.stringify({
          makeup,
          style_reference,
        }),
      });
      const images = data.images ?? {};
      result({ ...data, images });
      setPendingDelete(Boolean(data.delete_token));
      show(images.removed ? "removed" : "transferred");
      info("");
      if (data.warning) warn("部分結果無法載入 · " + data.warning);
    } catch (e) {
      allow(false);
      warn(
        (e as Error).message +
          (sending
            ? "。若未收到結果，請先到 Ubuntu 依時間確認紀錄，避免重複送出。"
            : ""),
      );
      info("");
    } finally {
      inFlight.current = false;
      setBusy(false);
    }
  }
  async function remove() {
    if (
      busy ||
      inFlight.current ||
      !run?.delete_token ||
      !run.run_id ||
      !confirm(
        "確定刪除 Ubuntu 上這次實驗的照片、生成圖與紀錄？刪除後無法復原。",
      )
    )
      return;
    inFlight.current = true;
    setBusy(true);
    warn("");
    info("正在刪除 Ubuntu 上的資料…");
    try {
      const reply = await api("run/" + encodeURIComponent(run.run_id), {
        method: "DELETE",
        headers: { "X-Delete-Token": run.delete_token },
      });
      if (reply.deleted !== true) throw new Error("Ubuntu 尚未確認刪除");
      reset();
      info("已刪除這次 Ubuntu 實驗資料，本機拍攝紀錄仍保留。");
    } catch (e) {
      info("");
      warn((e as Error).message + "。請保留此頁，確認連線後再試。");
    } finally {
      inFlight.current = false;
      setBusy(false);
    }
  }
  function brokenImage(name: keyof Run["images"]) {
    result((current) => {
      if (!current) return current;
      const images = { ...current.images };
      delete images[name];
      return { ...current, images };
    });
    toggle(false);
    if (name !== "makeup") show(name === "removed" ? "transferred" : "removed");
    warn("部分圖片無法顯示，仍可下載可用結果或管理這次實驗。");
  }
  const title = view === "removed" ? "AI 卸妝估計" : "參考妝容試妝";
  const hasOutput = run?.images.removed || run?.images.transferred;
  return (
    <section className="card beauty">
      <h2>
        <WandSparkles />
        AI 卸妝與試妝
      </h2>
      {!run ? (
        <>
          <div className="model-status">
            <span
              className={
                network === connected ? "green" : checking ? "" : "bad"
              }
            >
              {network}
            </span>
            <button
              className="btn"
              onClick={health}
              disabled={checking || busy}
            >
              <RefreshCw />
              重新檢查
            </button>
          </div>
          <p>
            已帶入拍攝照。選一張眼妝、唇色清楚的參考照，勾選同意後按下送出。檢查連線與選照片時都不會上傳。素顏參考由
            Ubuntu 提供。
          </p>
          <div className="references">
            <div className="reference" style={{ cursor: "default" }}>
              <img src={photo.url} alt="已帶入的拍攝照" />
              <span>
                <b>你的照片</b>
                <small>已帶入本次拍攝成品</small>
              </span>
            </div>
            <UploadSlot
              title="妝容參考照"
              hint="選擇 JPG、PNG 或 WebP，限 8 MB"
              file={style}
              choose={choose}
              disabled={busy}
            />
          </div>
          <label className="model-consent">
            <input
              type="checkbox"
              checked={consent}
              disabled={busy || !style}
              onChange={(e) => allow(e.target.checked)}
            />
            我同意將拍攝照和妝容參考照傳到私人 Ubuntu
            服務。伺服器可能保留照片、結果與實驗紀錄。
          </label>
          <button
            className="btn primary"
            disabled={
              !style || !consent || busy || checking || network !== connected
            }
            onClick={submit}
          >
            <WandSparkles />
            送出並執行卸妝與試妝
          </button>
        </>
      ) : (
        <>
          {!hasOutput ? (
            <p role="status">
              這次沒有可用的生成圖。請先確認 Ubuntu
              實驗紀錄，再決定是否重新送出。
            </p>
          ) : (
            <div className="model-status">
              <div className="tabs">
                {(["removed", "transferred"] as const).map((k) => (
                  <button
                    key={k}
                    disabled={!run.images[k]}
                    className={view === k ? "active" : ""}
                    aria-pressed={view === k}
                    onClick={() => show(k)}
                  >
                    {k === "removed" ? "AI 卸妝" : "AI 試妝"}
                  </button>
                ))}
              </div>
              {run.images.makeup && (
                <button className="btn" onClick={() => toggle(!compare)}>
                  {compare ? "並排比較" : "滑動比較"}
                </button>
              )}
            </div>
          )}
          {run.images[view] && (
            <>
              <div className={compare ? "model-images split" : "model-images"}>
                <img
                  src={run.images.makeup || photo.url}
                  alt={run.images.makeup ? "模型輸入原圖" : "本機拍攝照"}
                  onError={
                    run.images.makeup ? () => brokenImage("makeup") : undefined
                  }
                  style={
                    compare
                      ? { clipPath: "inset(0 " + (100 - split) + "% 0 0)" }
                      : undefined
                  }
                />
                <img
                  key={view}
                  src={run.images[view]}
                  alt={title}
                  onError={() => brokenImage(view)}
                />
                {compare && <i style={{ left: split + "%" }} />}
              </div>
              {compare && (
                <input
                  type="range"
                  value={split}
                  onChange={(e) => slide(+e.target.value)}
                  aria-label="比較原圖與模型輸出"
                />
              )}
              <div className="model-status">
                <span>
                  左側為{run.images.makeup ? "輸入原圖" : "本機拍攝照"} · 右側為
                  {title}
                </span>
                <a
                  className="btn"
                  href={run.images[view]}
                  download={
                    "PreShare-" +
                    (run.run_id ?? photo.entry.id) +
                    "-" +
                    view +
                    "." +
                    run.images[view]?.split(";")[0].split("/")[1]
                  }
                >
                  <Download />
                  下載{view === "removed" ? "卸妝圖" : "試妝圖"}
                </a>
              </div>
            </>
          )}
          {hasOutput && (
            <p>
              卸妝圖是 AI 估計，無法確認真實素顏。試妝圖依照你選擇的妝容生成。
            </p>
          )}
          <p>
            {run.run_id && "Ubuntu 實驗編號 " + run.run_id + "。"}
            {hasOutput && "需要保留結果時，請先下載。"}
            {run.delete_token
              ? "離開後將無法在此刪除這次伺服器資料"
              : "此服務未提供刪除憑證，若需刪除請依時間或編號到 Ubuntu 處理"}
            。
          </p>
          <div className="model-status">
            <button
              className="btn"
              disabled={busy}
              onClick={() => {
                if (
                  !run.delete_token ||
                  confirm(
                    "Ubuntu 會保留這次資料，重選後將無法在此刪除舊實驗。確定繼續？",
                  )
                )
                  reset();
              }}
            >
              重新選擇參考照
            </button>
            {run.delete_token && (
              <button className="btn bad" disabled={busy} onClick={remove}>
                <Trash2 />
                刪除本次伺服器資料
              </button>
            )}
          </div>
        </>
      )}
      {note && <p role="status">{note}</p>}
      {error && (
        <p className="bad" role="alert">
          {error}
        </p>
      )}
    </section>
  );
}
