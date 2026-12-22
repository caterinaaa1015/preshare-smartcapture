# 系統架構與擴充

## 四種資料來源

根目錄的 `.env` 可用 `APP_MODE=mock`、`replay` 或 `hardware` 指定啟動模式。USB 連線需在「系統設定」選擇序列埠並按「連接開發板」。`session.py` 依 WebSocket 的 `mode` 選擇資料來源。

| mode | 資料來源 | 補光決策 | 距離或構圖依據 |
| --- | --- | --- | --- |
| `mock` | `MockSensorProvider` | 本機模擬 | 模擬距離 |
| `replay` | `ReplayProvider` | 重播先前記錄的指令，不寫入裝置 | 即時人臉框占比 |
| `usb` | `SerialProvider` | Windows 依平滑照度或臉部曝光決定補光指令，`portrait_light` 限制輸出。舊版 `auto_light_fixed` 由板端依照度決定 | 即時人臉框占比 |
| `hardware` | `MQTTSensorProvider` | 本機決策，透過 MQTT 下達亮度 | 超音波距離回報 |

### USB 與實測回放

- `GET /api/ports` 只列舉 Windows USB 序列埠。連線範例為 `/ws?mode=usb&port=COM3`。後端核對清單後只開啟指定的序列埠，以 115200 baud 接收完整資料行。USB 與 MQTT 共用一個裝置控制鎖。
- `serial_board.py` 檢查 `WARMUP`、`PAUSED`、`AUTO`、`FACE` 的照度、平滑照度、目標、指令百分比及 PWM。只有 [portrait_light](firmware/portrait_light/README.md) 的資料帶有 `cap=40` 且支援 `FACE`。遇到無效資料、`BH1750 ERROR`、診斷程式或 1.2 秒未更新時清空讀值，停止拍攝倒數。斷線會重試同一序列埠，不切換為模擬。
- 人像版開機暫停。舊版 [auto_light_fixed](firmware/auto_light_fixed/README.md) 上電預設自動，指令可達 100%。網站初次取得有效資料、恢復連線時送出 `0`，拍攝完成、關閉相機、網頁心跳超過 3 秒或結束連線時也會嘗試暫停。網站僅為舊版的「啟用自動補光」送出 `A`。斷線無法確保暫停指令送達。
- 回放依 [舊版 276 筆 USB 紀錄](firmware/measurements/auto_light_fixed_USB_20261222_183308.csv) 的毫秒時間差選取資料。首尾相距 69.228 秒，最後一筆保留 0.25 秒，每 69.478 秒循環。按「從頭播放」重設起點和趨勢圖。攝影機分析仍取自目前的影像。
- USB 與回放的 `ack` 只表示取得可用資料。兩者都沒有獨立的環境光分量、距離公分數或燈條實測亮度。[四次 USB 拍攝摘要](TESTS.md) 可核對照度與板端控制指令。實燈反應來自操作者回報，未量測實際光通量。

### USB 補光的兩種控制來源

`session.py` 在 USB 模式建立 `PortraitFill`。電腦收到 `cap=40` 且已確認 `PAUSED` 後，使用者選擇來源並確認啟用。兩種控制都沿用 `portrait_light` 韌體。補光上限預設 25%，可設 5%～40%。

**BH1750 感光（預設，`source=lux`）** 只使用板端回報的 `filtered_lux`。相機可以保持關閉，畫面中是否有人臉不影響調光。「熄燈照度」預設 250 lux，介面可設 100～600 lux，每格 25 lux。

- 平滑照度 ≤ 50 lux 時目標為補光上限，達到熄燈照度時目標為 0%。
- 中間區段以 `補光上限 × (熄燈照度 − 平滑照度) ÷ (熄燈照度 − 50)` 計算，四捨五入至整數百分比。上筆指令確認後，每筆新讀值通常增減最多 4 個百分點。調低上限時直接遵守新上限。控制器會略過部分相差 1 個百分點的微小波動。

**人像補光（`source=face`）** 需要即時相機。臉部橢圓區的平均灰階目標預設 130，容許差 ±15，可調目標 100～155。暗部像素（灰階 ≤ 20）占比達 22% 且平均低於目標減 5 時也視為偏暗。一般調整在指令確認後等待至少 1 秒，連續兩組新影像與新照度同方向才調整 3 個百分點。若沒有有效單一人臉、臉部平均灰階高於 180、高光像素（灰階 ≥ 245）占比達 3%，或照度高於 2000 lux，會要求輸出歸零或暫停。

**共用 USB 命令。** Windows 先送 `P00` 加 LF 進入 `FACE`，之後送 `Pnn` 加 LF 指定絕對百分比。等待板端狀態、目標及指令相符時，`pending=FACE`、`ack=false`。正常運作下約每 0.45 秒重送一次。板端每筆最多增加 4 個百分點，收到較低目標時立即套用。韌體的獨立 `A` 命令另有固定照度門檻，這兩種網站控制都使用 `Pnn`。

切換來源、隱藏分頁、拍攝完成或資料失效會暫停。人像補光另要求相機畫面在 1.25 秒內更新。板端若 1.8 秒未收到完整命令或感測器故障，會清除目標並暫停。重連後需重新啟用。兩種來源在拍攝時仍檢查單一人臉、構圖、曝光與高光。照度低於 200 lux 時，若臉部平均灰階在 80～180，仍可通過現場光線檢查。

## 本機資料流程

1. `frontend/src/lib/camera.ts` 的 CameraManager 是唯一開啟 Webcam 的模組。切換相機會先釋放舊影像軌。CSS 鏡像套用於即時預覽及定位框。最後一幀通過分析後，mirroredPhoto 將原解析度影像左右翻轉一次，供成品預覽與 JPG 下載共用。左右亮度仍以攝影機原始畫面為準。
2. `frontend/src/lib/useStudio.ts` 以同源 WebSocket `/ws` 傳送心跳及縮圖。約每 220 ms 取一張，最長邊 512 px，JPEG 品質 0.86，同時間只送一張待分析影像。二進位資料第一個位元組為 0（一般）或 1（最後確認），其餘為 JPEG。斷線後自動重連，重建狀態並重跑穩定檢查。
3. `backend/app/main.py` 負責 FastAPI、WebSocket、靜態頁和 CSV。`session.py` 每條連線有獨立狀態。JSON 訊息使用 `type` 欄位。共用訊息有 ping、camera、start、cancel。模擬與 MQTT 使用 light、manual、reset。mock 與 dev 僅限模擬，board、portrait 與 hidden 用於 USB，restart 僅限回放。
4. `face_analyzer.py` 用 OpenCV YuNet 找人臉和眼、鼻、嘴五個點，輸出正規化框座標。只有單臉且 ROI 可用時才計算品質。在臉框內取橢圓灰階區，依鼻尖 X 座標分兩側，清晰度使用相同區域的 Laplacian 變異數。左右以未鏡像畫面為準。偏轉採鼻尖相對眼中點的橫向位移除以眼距。俯仰採鼻尖在雙眼至嘴角中點垂直距離的比例。傾斜採雙眼連線角度。前兩者為比例估計，未經三維角度校正。
5. `providers.py` 定義 SensorProvider、LightingController、模擬和 MQTT 實作。MockSensorProvider 的原始值、最大增量與故障由介面控制。回讀為原始 lux 加實際模擬回報百分比乘上增量。無回應時沒有回報值。原始影像數據不參與這項加法。
6. 模擬與 MQTT 使用 `lighting.py`。自動補光要求兩筆同方向需求，每次變動 10%，等候至少 0.75 秒與新照度。預設低於 200 lux 開始上調，回升目標含 20 lux 遲滯。人臉偏暗也會提高需求，臉部過亮會降低輸出。開發模式僅採照度。感測資料失效會要求關閉，異常回讀過亮將鎖定，達 100%、12 次調整或 14 秒時停止繼續嘗試。
7. `validation.py` 對模擬與 MQTT 距離取三筆滑動中位數，最近三個中位數分類相同才切換。越界、失效立即禁止拍攝。USB 與回放改用人臉框面積除以影像面積，合格範圍 4.5%～45%，不推算公分。影像逾 1.25 秒、網頁心跳逾 3 秒皆不允許完整拍攝。開發測試僅限模擬，略過影像評分時仍需有效影像流才能拍照。
8. 連續合格兩秒後才能發起三秒倒數。最後一幀先凍結原解析度 canvas，再以縮圖重新分析。通過後 `logger.py` 將拍攝條件寫入 SQLite，前端保留暫時的 JPG Blob。照片另由使用者選擇下載或送往美妝服務。

### 拍攝紀錄與 CSV

`/api/records` 回傳倒數前、拍攝當下與約 0.6 秒後的資料。`/api/records.csv` 只匯出拍攝當下欄位，`?id=序號` 可指定單筆。CSV 採 UTF-8 BOM，時間為 UTC。`data_source` 記錄四種來源，`capture_status` 區分 captured、development、replay。

USB 與回放的 `distance_source=face_ratio`，`face_ratio` 是 0～1 的比例。`measured_light_lux` 與 `filtered_light_lux` 分別記錄讀值與平滑值。`led_target_percent`、`led_command_percent`、`led_pwm` 和 `board_state` 記錄板端資料，僅回放另填 `replay_seconds`。缺少的欄位留空。

`highlight_percent` 和 `shadow_percent` 記錄臉部分析區的高光與暗部百分比。`board_state=FACE` 表示 Windows 正在指定輸出。`fill_source=lux` 時由 `fill_cutoff_lux` 記錄熄燈照度，`fill_source=face` 時由 `fill_target` 記錄人像灰階目標，兩者皆用 `fill_limit` 記錄補光上限。

## MQTT 硬體模式

在「系統設定」選「硬體模式 Hardware」。要改預設值，複製根目錄 `.env.example` 為 `.env`，設定 `APP_MODE=hardware`、`MQTT_BROKER`、`MQTT_PORT` 與 `MQTT_DEVICE_ID` 後重啟。現版未配置認證及 TLS，請使用本機或可信隔離測試網路。若 Broker 要求認證，需在 `providers.py` 的 MQTTSensorProvider 建立連線前加入對應設定。USB 版韌體不提供下列 MQTT 訊息。

預留的訊息契約如下。由 AMB82 向網站發送的四種回報皆需 UTF-8 JSON、`device_id`、`source="hardware"`、`timestamp`。時間用同步 UTC Unix 秒，建議帶毫秒小數、每個 Topic 時間遞增，至少每秒送一次。請勿使用 retained 訊息。時間戳範例僅示意，測試請替換為現在的時間。

| Topic | 方向 | 額外欄位 |
| --- | --- | --- |
| preshare/sensor/light | 板 → 網站 | light_lux 為當前含補光的讀值，sensor_valid，選填 ambient_light_lux |
| preshare/sensor/distance | 板 → 網站 | distance_cm，sensor_valid |
| preshare/device/status | 板 → 網站 | online 布林值，週期心跳 |
| preshare/led/status | 板 → 網站 | enabled 與實際 brightness，需定期及調整後回報 |
| preshare/led/control | 網站 → 板 | mode、enabled、brightness |

```json
{"device_id":"AMB82_01","source":"hardware","timestamp":1797500000.125,"light_lux":350,"distance_cm":55.2,"sensor_valid":true}
```

```json
{"mode":"auto","enabled":true,"brightness":60}
```

- 同一個感測封包可分送兩個 sensor Topic。網站依設定重新分類，不使用裝置回傳的 OK 字樣取代量測。單顆 BH1750 無法同時區分原始光與 LED 貢獻，缺少獨立原始量測時省略 ambient_light_lux，頁面會留空。
- 驗證順序建議先確認裝置心跳與兩顆感測器，再確認 LED 關閉回報，依實際驅動能力測試手動模式，最後才校正自動模式。`providers.py` 的 HardwareLightingController 是唯一命令出口。若只能開關，需調整命令、回報契約、介面與 `lighting.py` 控制策略，不能把百分比當成已實現的亮度。
- Paho 自動重連，斷線清除回報，重連送出關閉要求。離線、資料過期、缺少回報或來源不符不會改用模擬資料。斷網時軟體無法保證實燈斷電，MQTT 板端需另外實作通訊逾時關燈及上電預設關閉，並完成實體驗證。
- 對照實測結果調整 `config.py`。若板端已做中位數及連續判斷，應協調單一處理端，避免雙重延遲。

## Ubuntu 卸妝與試妝

本儲存庫提供 Windows 端的使用者介面與 HTTP 串接程式。執行模型的 Ubuntu 服務、SSAT++ 權重、訓練資料與預設素顏參考圖由外部部署提供。未設定 `PRESHARE_MODEL_URL` 時，拍攝、補光、回放及紀錄仍可獨立運作。

「系統設定」的「檢查連線」與成品頁面會呼叫本機 `GET /api/beauty/health`。後端讀取 Ubuntu 狀態和首頁，確認 `two_stage_reference` 及內建 `defaultBare`，不傳送使用者照片。首頁格式若改變，請檢查 `backend/app/beauty.py` 的 `default_bare`。

`Beauty.tsx` 讀取鏡像成品，讓使用者另選妝容參考照。勾選同意並按下送出後，前端呼叫 `POST /api/beauty/run`，附帶 `X-PreShare-Consent: upload`。後端核對同意標記、檔案格式與每張 8 MB 上限，再向 `PRESHARE_MODEL_URL` 的 `POST /api/run` 送出 `mode=two_stage_reference`。其中 `uploads.makeup` 是拍攝照、`style_reference` 是妝容照、`bare_reference` 取自 Ubuntu 預設值。不傳本機 SQLite 資料、拍攝條件或使用者原始檔名。

後端只向設定的服務取回 makeup、removed、transferred 三張圖，不跟隨 HTTP 重新導向。若 Ubuntu 回傳實驗編號與刪除憑證，即使部分圖檔未取得，也可經使用者確認呼叫本機 `DELETE /api/beauty/run/{run_id}`。本機轉送 `X-Delete-Token` 至 Ubuntu 的 `DELETE /api/run/{run_id}`。憑證只在頁面記憶體中，離頁、重拍或重選參考照後無法從原頁刪除。此操作不刪除本機拍攝條件。

## 資源

- [OpenCV Zoo YuNet](https://github.com/opencv/opencv_zoo/tree/main/models/face_detection_yunet) 的 face_detection_yunet_2023mar.onnx 隨專案放在 `backend/models/yunet.onnx`。SHA-256 為 `8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4`。保留 [模型 MIT 授權](backend/models/LICENSE)。
- `tests/astronaut.png` 取自 [scikit-image v0.24.0](https://github.com/scikit-image/scikit-image/blob/v0.24.0/skimage/data/astronaut.png) 的 NASA 公開人像樣本，僅供測試。正式網站從不自動載入這張照片。
