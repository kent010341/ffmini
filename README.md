# ffmini
Tiny ffmpeg GUI for minimal needs.

極簡、灰階、預設值為主的 FFmpeg 指令產生器（可直接執行）。輸出一律 mp4，預設存到來源同目錄並加後綴。

## 需求
- Python 3.10+（只用標準函式庫 tkinter）
- `ffmpeg`、`ffprobe` 在 PATH

## 執行
```
python -m ffmini
```

## 功能
**轉檔**：重編碼成 H.264 + AAC。可選降解析度（只縮不放）與降 FPS；全部「原始」就是純重編碼。
編碼器預設用偵測到可用的 GPU（NVENC → QSV → AMF），都不可用時用 libx264；GPU 執行失敗會提示改用 libx264 重試。後綴 `_enc`。

**修正**：畫面不重編碼。後綴 `_fixed`。
- 音訊時間戳歸零：音訊起始時間不是 0 造成開頭影音不同步／開頭無聲（OBS、直播錄影常見），音訊轉 AAC
- 重建時間戳（`-fflags +genpts`）：時間戳缺漏、無法拖曳進度
- 忽略損毀資料（`-err_detect ignore_err`）：讀到一半報錯的檔案
- 全不勾：只重新封裝成 mp4

指令框可直接編輯，「執行」會跑框內的指令；「還原」回到依選項產生的指令。

## 測試
```
python -m unittest
```
