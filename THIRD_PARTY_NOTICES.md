# 隨附資源與第三方授權

## 本機人臉偵測

[backend/models/yunet.onnx](backend/models/yunet.onnx) 為 [OpenCV Zoo 的 YuNet 模型](https://github.com/opencv/opencv_zoo/tree/main/models/face_detection_yunet)，上游檔名為 `face_detection_yunet_2023mar.onnx`。保留[上游 MIT 授權](https://raw.githubusercontent.com/opencv/opencv_zoo/main/models/face_detection_yunet/LICENSE)於 [backend/models/LICENSE](backend/models/LICENSE)。發布含此模型的副本時請一併保留該檔案。

SHA-256 為 `8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4`。

## 公開測試影像

[tests/astronaut.png](tests/astronaut.png) 是 NASA 的公開太空人影像，取自 [scikit-image 0.24.0](https://github.com/scikit-image/scikit-image/blob/v0.24.0/skimage/data/astronaut.png)。[scikit-image 的資料說明](https://scikit-image.org/docs/stable/api/skimage.data.html#skimage.data.astronaut) 將這張影像列為公有領域。程式測試用它建立固定輸入及模擬攝影機影像。正式拍攝網站不會自動載入這張圖。

SHA-256 為 `88431cd9653ccd539741b555fb0a46b61558b301d4110412b5bc28b5e3ea6cb5`。

## 安裝時取得的相依套件

Python 套件列於 [backend/requirements.txt](backend/requirements.txt)。前端套件與開發工具列於 [frontend/package.json](frontend/package.json)，實際版本及上游授權資訊可參照 [frontend/package-lock.json](frontend/package-lock.json)。下載後的套件、字型、Arduino 板套件及編譯工具由各自的授權條款規範，未直接打包進本儲存庫。

本儲存庫未附 Ubuntu 卸妝與試妝模型、訓練資料、權重或參考人像。外部服務的使用與散布請依其提供者的條款辦理。上述第三方授權僅適用於相應資源，專案自有程式碼的授權需由權利人另行指定。
