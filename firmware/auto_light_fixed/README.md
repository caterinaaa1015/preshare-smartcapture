# AMB82 MINI 自動補光修正版

[修正版的 USB 實測紀錄](../measurements/auto_light_fixed_USB_20261222_183308.csv) 有 276 筆，照度 171.7～821.7 lux，LED 指令 0～66%，PWM 0～168。這份紀錄可在 PreShare 的「實測回放」查看。**燈條是否點亮與實際亮度仍待現場驗證。**

## 直接連接 PreShare

1. 先保持燈條的 12 V 電源斷開。以 CH340 的 USB 孔接電腦，關閉 Arduino 序列監控視窗。
2. 在 PreShare 選「系統設定」→「USB 感測」→「選擇 AMB82 MINI 的序列埠」→「連接開發板」。`COM3` 是範例，請以本機清單為準。
3. 重新上電時韌體會先恢復自動補光。網站收到第一筆有效資料後會要求暫停。在「感測器監控」等候「已暫停」，再遮住 GY-302 的感光處後放開，確認照度先下降再回升。
4. 若要觀察控制指令，按「啟用自動補光」並確認。結束前按「暫停補光」，確認狀態後再到「系統設定」按「中斷 USB」。USB 若已斷線，網站無法保證暫停指令送達。

若網站已能讀取照度並顯示暫停狀態，就不必重新上傳。看到 `BH1750_CHECK` 代表板上正在跑診斷程式，需先中斷 USB 連線再改用下方修正版。

## 兩份 Arduino 草稿

| 檔案 | 用途 | 驗證範圍 |
| --- | --- | --- |
| [bh1750_check.ino](../bh1750_check/bh1750_check.ino) | 檢查訊號線、感測器位址與照度 | COM3 實測 19 筆，243.3～375.8 lux，SDA 12、SCL 13、位址 0x23 |
| [auto_light_fixed.ino](auto_light_fixed.ino) | 根據照度調整 D7 的補光指令 | 已取得 276 筆 USB 照度與控制指令，未量測燈條亮度 |

修正版沿用檢測程式的軟體 I²C 讀取方式，保留原先的亮度門檻、平滑與漸變。偵測到感測器沒有回應或訊號線持續低電位時，會顯示 `BH1750 ERROR`、關閉補光指令，並在約 1 秒後重試。有回應且讀到 0 時仍視為暗處。

## 需要重新上傳或排查接線時

1. 保持 12V 拔除。先只接 GY-302 和 Ameba，使用 CH340 的 USB 孔。改線前拔掉 USB。VCC 接 VDD33、GND 接 GND、SDA 接 12、SCL 接 13、ADDR 留空。
2. 開啟 `auto_light_fixed.ino`，選 AMB82-MINI 和對應序列埠，保持 Erase All Flash Memory 為 Disable。上傳會取代檢測程式。使用手動下載時，按住 UART_DOWNLOAD，按一下並放開 RESET，最後放開 UART_DOWNLOAD。完成上傳後按一下 RESET。
3. 若用 Arduino 序列監控視窗，選 115200 baud。遮光約 5 秒，再照亮約 5 秒。當平滑後的 `filtered_lux` 從 500 降到 50 時，目標從 0% 升至 100%。`led_cmd` 會逐步跟上。輸入數字 `0` 暫停補光，輸入 `A` 恢復。回到網站前請關閉序列監控視窗。
4. 若明暗改變時讀值仍不變或顯示錯誤，保持 12V 斷開。`led_cmd` 和 `pwm` 都是程式輸出，實際燈條亮度需另外驗證。

[Realtek 上傳步驟](https://ameba-doc-arduino-sdk.readthedocs-hosted.com/en/latest/ameba_pro2/amb82-mini/Getting_Started/Getting%20Started%20with%20Ameba.html) · [ROHM BH1750FVI 技術文件](https://mm.digikey.com/Volume0/opasdata/d220001/medias/docus/6165/bh1750fvi-e.pdf)
