# PreShare 自動補光 · AMB82 MINI

## 選擇韌體

| 草稿 | 用途 | 開機狀態 |
| --- | --- | --- |
| [portrait_light](portrait_light/README.md) | 配合網站，以 BH1750 照度或人臉明暗調光，序列資料每行以 `cap=40` 結尾 | 暫停，最高 40% |
| [auto_light_fixed](auto_light_fixed/README.md) | 舊版依 BH1750 照度調光，支援網站的「啟用自動補光」 | 自動，最高 100% |
| [bh1750_check](bh1750_check/bh1750_check.ino) | 診斷感測器與線序，曾在 0x23 讀到照度變化 | D7 維持低電位 |
| [auto_light](auto_light/auto_light.ino) | 原始 Wire 版本，保留供對照 | 自動 |

## 使用現行韌體

1. 依 [portrait_light 說明](portrait_light/README.md) 確認接線與韌體，先僅連接 USB 及感測器，燈條電源保持斷開。關閉 Arduino 序列監控視窗。
2. 到網站「系統設定」→「USB 感測」→ 選擇實際序列埠 →「連接開發板」，等開發板回報「已暫停」。
3. **BH1750 感光**　在「感測器監控」按「啟用感光補光」→「確認啟用」。無須攝影機，遮住感測器 3～5 秒再放開，觀察平滑照度及補光指令。預設上限 25%，熄燈照度 250 lux。
4. **人像補光**　切換到「人像補光」，在「智慧拍攝」開啟攝影機，單人正對鏡頭，按「啟用人像補光」並確認。臉部亮度目標預設灰階 130，容許範圍為目標上下 15。
5. 兩種模式都透過 `Pnn` 搭配換行字元更新目標，板端均顯示 `FACE`。結束時按「暫停補光」並確認回報。若更新中斷達 1.8 秒，韌體會暫停。切換方式、拍攝完成或分頁隱藏後需重新啟用。

[歷史回放與新版實測](../TESTS.md) 分別標出舊版 276 筆照度、新版 23 筆模擬人臉輸入的板端紀錄，以及四次實際拍攝摘要。LED 指令和 PWM 反映控制數值，無法直接推算燈條亮度。

## 舊版紀錄

**以下各節及 `verify.bat` 僅對應原版 [auto_light/auto_light.ino](auto_light/auto_light.ino)。** 這一版使用 AmebaPro2 隨附的 Wire 函式庫，在本次實體測試中照度持續顯示 0，只保留作為對照。請依上表選擇現行韌體。

### 舊版第一次上傳，只接 USB

1. 先拔掉所有電源。確認 GY-302 的 VCC 接 VDD33（3.3V）、GND 接 GND、SDA 接 12、SCL 接 13，ADDR 留空。MOS 可以先不接。若已接控制端，確認 TRIG/PWM 接 7、GND 接 GND。此時不接 12V 和燈條。
2. 用可傳資料的 USB 線接 CH340 端。Arduino IDE 選 AMB82-MINI 與插上後新增的 COM 埠。保留 Erase All Flash Memory 為 Disable。上傳會取代板上現行程式，先確認已有備份。
3. 預設手動下載模式下，按住 UART_DOWNLOAD，按一下並放開 RESET，再放開 UART_DOWNLOAD。按 Arduino IDE「上傳」。成功後按一下 RESET。開「序列埠監控視窗」，選 115200 baud。
4. 先記錄室內光，再遮住感測器、放開、用手電筒照它。每一種維持約 5 秒。正常時遮光會讓 lux 下降，調光指令升高；照亮則相反。若光線一直在同一端點範圍，指令可能不變，先觀察 lux。
5. 如果看到 BH1750 ERROR，先不要接燈。斷電檢查 VCC、GND、SDA、SCL 和焊點。ADDR 低電位通常為 0x23，只有實際位址為 0x5C 時才改 BH1750_ADDR。若感測資料明顯不合理或始終不變，也先排查感測器。

### 舊版序列埠

以下為示意，並非實體量測。

```text
AUTO lux=275.0 filtered_lux=275.0 target=50% led_cmd=50% pwm=128
```

- lux 是單次照度，filtered_lux 是平滑後的照度。target 是目標，led_cmd 是當前輸出指令，pwm 是 8 位元的數值。即使沒接燈也會印出指令，這些欄位無法確認實燈有沒有亮。
- 輸入數字 0 再傳送可暫停並關燈，感測器會繼續量測照度。傳送 A 恢復自動。重新上電或 RESET 後恢復自動，暫停功能不能取代拔電。
- 每 250 ms 發起一次量測。開機和偵測到錯誤後，至少取得兩次有效讀值才允許補光。偵測不到 ACK、回傳長度異常或主迴圈發現資料過期就將 PWM 設為 0，約 1 秒後重試。軟體無法偵測所有卡死、短路或 MOS 故障。

### 舊版實體補光測試步驟

1. USB 和 12V 都拔掉。核對 XY-MOS 接受 3.3V 高電位觸發，TRIG/PWM 接 7、控制端 GND 接 Ameba GND。確認直流 12V 1A 變壓器與端子台極性，正負分別接 VIN+ 和 VIN−。標為 12V、0.4A 的燈條正負分別接 OUT+ 和 OUT−，另一端兩條線各自絕緣。12V 正極不可接入 AMB82 或 GY-302。實際以板上絲印及零件規格為準。
2. 先插 USB，等讀值穩定後在序列埠送 0，確認 PAUSED、pwm=0，再接上燈條電源。若此時燈全亮、異常發熱或有異味，立即斷電檢查。確認正常再送 A。不要直視燈條。
3. 把 GY-302 放在能代表環境光的位置，避免燈條直射感測器。若明暗反覆變化，先調整位置。重新接線前先拔 12V，再拔 USB。

### 舊版依教室光線調整

在燈條關閉的狀態下量兩次。把希望最亮的暗處照度填入 DARK_LUX，把不需要補光時的照度填入 BRIGHT_LUX。前者必須小於後者。預設 50 lux 以下指令為 100%，275 lux 約 50%，500 lux 以上關閉。MAX_LED_PERCENT 可限制最大輸出，例如 30。STEP_PERCENT 是每次漸變最多幾個百分點。調整後重新編譯並上傳。

### 舊版驗證範圍

- 實際使用 AmebaPro2 4.0.9-build20250805、realtek:AmebaPro2:Ameba_AMB82-MINI 編譯通過，佔 4,788,224 bytes（28%）。如 Arduino IDE 回報 locale::facet 錯誤，可雙擊 verify.bat 在暫時的 C 語系環境中驗證編譯。該腳本不會上傳或更改系統語系。
- tests 只供 Windows 模擬測試，在 Visual Studio 開發人員命令列切換到 tests，執行 cl /std:c++17 /utf-8 /I. test_auto_light.cpp 後執行 test_auto_light.exe。使用模擬 Wire 和時鐘執行同一份草稿，已測試門檻、漸變、微小波動、暫停、恢復、失聯重試、逾時和時鐘回繞。
- 原版曾在板上執行。實體燈條調光以及鏡頭下是否出現條紋仍待實測。

[Realtek AMB82 MINI 腳位與上傳說明](https://ameba-doc-arduino-sdk.readthedocs-hosted.com/en/latest/ameba_pro2/amb82-mini/Getting_Started/Getting%20Started%20with%20Ameba.html) · [BH1750FVI 技術文件](https://smartstream-electronics.co.uk/assets/datasheets/BH1750FVI.pdf)
