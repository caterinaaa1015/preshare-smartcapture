# PreShare 實測摘要與測試方法

## 2026/12/22　USB 實際拍攝四次

使用 AMB82 MINI 的 `portrait_light` 韌體，選擇「BH1750 感光」，補光上限 **25%**、熄燈照度 **250 lux**。四次拍攝後開發板都回報 `PAUSED`，LED 指令降至 **0%**。

| 拍攝次序 | 拍攝時平滑照度（lux） | LED 指令 | PWM（0～255） | 拍後狀態與指令 |
| --- | ---: | ---: | ---: | --- |
| 1 | 101.1 | 18% | 46 | PAUSED 0% |
| 2 | 93.9 | 19% | 48 | PAUSED 0% |
| 3 | 92.2 | 20% | 51 | PAUSED 0% |
| 4 | 92.8 | 20% | 51 | PAUSED 0% |

數值由本機 PreShare 的 SQLite 拍攝紀錄彙整。公開版只保留上表，未附私人資料庫或拍攝照片。操作者另回報，遮住感測器時指令達 25%，實燈運作正常。LED 指令和 PWM 是控制器設定，未量測光通量或補光前後的人臉曝光改善程度。

## 可供查核的兩份 USB 紀錄

| 資料 | 實際量測與模擬條件 | 可核對的結果 |
| --- | --- | --- |
| [歷史回放，276 筆](firmware/measurements/auto_light_fixed_USB_20261222_183308.csv) | 舊版 `auto_light_fixed` 的照度與指令，約 69 秒 | 171.7～821.7 lux，LED 指令 0～66%。此版本上限不同，請與現行韌體的 40% 上限分開解讀 |
| [開發板與模擬人臉，23 筆](firmware/measurements/portrait_usb_synthetic_face_20261222_194108.csv) | `portrait_light` 實際板端回報，灰階與高光占比由測試指定，燈條電源斷開 | 灰階 92 時指令 0% → 3% → 6%，灰階 132 時維持 6%。高光占比 6% 時回到 0%。最後兩筆相隔 2.45 秒，末筆已為 PAUSED |

網站「實測回放」讀取第一份 CSV，依原始時間間隔循環播放。第二份供檢查控制邏輯，沒有真人臉部實測資料。兩份原始檔名均保留韌體版本與記錄時間。

## 交付版軟體驗證

在 Windows 的獨立副本，使用 Python 3.12、Node.js 22、Chrome 和 Visual Studio 2022 執行下列檢查。過程使用公開測試影像與模擬設備，沒有啟用真實相機、連接開發板或向外部模型服務傳送影像。

| 檢查項目 | 結果與範圍 |
| --- | --- |
| Python | `pip check` 通過，66 項單元及整合測試通過。涵蓋影像檢查、拍照、USB 解析、感光與人像控制、模型介面 |
| 前端 | `npm ci`、`npm ls --depth=0`、TypeScript 檢查與 Vite 建置通過 |
| Chrome 一般流程 | 模擬裝置、倒數取消、拍攝、下載、紀錄、回放、上傳同意與刪除流程通過 |
| Chrome 感光與人像流程 | 模擬遮光後指令升至 25%，光線恢復後降至 0%。人像測試維持 6%，相機重開後仍暫停。預設執行緒設定曾出現影格時序不穩，依下方設定重跑通過 |
| 韌體電腦模擬 | 三組 C++ 測試通過。涵蓋感測失聯、重試、PWM、暫停、上限、指令格式、1.8 秒逾時及時鐘回繞 |

[測試服務](tests/model_fixture.py) 在本機回傳輸入影像供比對，驗證同意、上傳、比較、下載和刪除的資料流程。此測試無法評估 SSAT++ 的卸妝或試妝效果。獨立 Ubuntu 服務與權重不隨本專案提供。

## 重跑 Python 和前端測試

從專案根目錄開啟 PowerShell。若已用 `start.bat` 完成安裝，可略過建立環境和安裝套件的步驟。

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
Set-Location frontend
npm.cmd ci
npm.cmd ls --depth=0
npm.cmd run build
Set-Location ..
```

## 重跑 Chrome 測試

先完成前端建置，並在 Windows 安裝 Chrome。以下兩組依序執行，各開兩個 PowerShell 視窗，起點均為專案根目錄。測試使用 [NASA 公開樣本](THIRD_PARTY_NOTICES.md) 產生模擬影像，截圖與暫存資料會寫入 `tests/run/`。請只對 `tests/serve.py` 啟動的隔離服務執行。`tests/webcam.mjs` 是另備的實體相機測試，不在以下步驟內。

### 一般拍攝與試妝介面

在第一個視窗啟動隔離服務。

```powershell
$env:PRESHARE_TEST_PORT = '8017'
$env:PRESHARE_TEST_FACE_PORT = '0'
.\.venv\Scripts\python.exe tests\serve.py
```

服務啟動後，在第二個視窗執行。

```powershell
$env:PRESHARE_TEST_PORT = '8017'
Set-Location frontend
npm.cmd test
Set-Location ..
```

### BH1750 感光與人像補光

先在第一個視窗按 Ctrl+C 結束前一組服務，再以支援新版協定的模擬序列埠啟動。以下三個執行緒設定只影響該視窗的後續程序。

```powershell
$env:OPENCV_FOR_THREADS_NUM = '1'
$env:OMP_NUM_THREADS = '1'
$env:OPENBLAS_NUM_THREADS = '1'
$env:PRESHARE_TEST_PORT = '8018'
$env:PRESHARE_TEST_FACE_PORT = '1'
.\.venv\Scripts\python.exe tests\serve.py
```

在第二個視窗執行。測試完成後，回第一個視窗按 Ctrl+C。

```powershell
$env:PRESHARE_TEST_PORT = '8018'
node tests\portrait.mjs
```

## 重跑韌體電腦模擬

從專案根目錄使用 Visual Studio 2022 的 x64 開發人員命令提示字元，安裝項目需含 MSVC C++。測試用模擬時鐘和腳位，不會上傳韌體。每組成功時都會印出 `PASS`。

```bat
cd firmware\tests\fixed
cl.exe /nologo /utf-8 /EHsc /std:c++17 /I. test_portrait_light.cpp && test_portrait_light.exe
cl.exe /nologo /utf-8 /EHsc /std:c++17 /I. test_auto_light_fixed.cpp && test_auto_light_fixed.exe
cd ..
cl.exe /nologo /utf-8 /EHsc /std:c++17 /I. test_auto_light.cpp && test_auto_light.exe
```

如需另外核對現行韌體能否為 AMB82 MINI 編譯，請先安裝 Arduino CLI 及 Realtek AmebaPro2 板套件。既有開發環境使用 4.0.9。從專案根目錄另開 PowerShell 執行以下指令，只編譯，不上傳。`firmware/verify.bat` 僅用於原始 `auto_light` 版本。

```powershell
arduino-cli compile --fqbn realtek:AmebaPro2:Ameba_AMB82-MINI --jobs 4 .\firmware\portrait_light
```
