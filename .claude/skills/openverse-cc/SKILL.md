---
name: openverse-cc
description: 從 Openverse 找可商用的公開授權音效（必要時含圖片）並下載、記錄授權。使用者要找音效、SFX、環境音、免費素材、CC 素材，或提到 Openverse 時使用。只能用可商用授權，排除 NC；ND 不可修改；每次下載都要記進授權清單並提醒 credits。
---

# Openverse 可商用素材

一律透過 `tools/openverse_cc.py` 操作，**不要自己另外組 Openverse API 請求**，因為授權限制寫在這支程式裡：

- 每次呼叫 API 都帶 `license_type=commercial`（官方文件：https://api.openverse.org/v1/ ；
  官方原始碼定義 commercial = 所有不含 `nc` 的授權）。
- 結果再用白名單過濾：只留 `cc0`、`pdm`、`by`、`by-sa`、`by-nd`。
  NC 一律排除；已退役的 `sampling+` 也排除（只允許取樣後商用，不能整段直接用）。
- 下載前重新查一次授權，不符就拒絕。

## 流程

1. 搜尋（預設不限分類，因為 Freesound 的音效多半沒有填 category；要篩可加 `--category sound_effect`）：
   ```
   python tools/openverse_cc.py search audio "sword slash" --length shortest,short
   python tools/openverse_cc.py search image "old paper texture"
   ```
   把結果整理給使用者看：標題、作者、授權、是否需標註、是否 ND、長度、來源網址。
2. 使用者選好後下載：
   ```
   python tools/openverse_cc.py download audio <id>
   ```
   檔案存到 `assets/openverse/audio|image/`；授權寫進 `credits/授權清單.csv`
   （標題、作者、授權、來源網址…），並重新產生 `credits/CREDITS.md`。
   若檔案主機被擋或下載失敗：請使用者到來源頁手動下載，再用
   `download audio <id> --record-only --path <檔案路徑>` 補登記。**沒登記的素材不能進遊戲。**
3. 每次下載後要明講：
   - **BY / BY-SA / BY-ND**：需要標註出處 → 提醒把 `CREDITS.md` 裡那行放進遊戲的 Credits 畫面。
   - **BY-SA**：修改後的版本也要用 CC BY-SA 釋出。
   - **ND**：禁止改作，只能原樣使用——不剪輯、不變調、不混音、不裁切、不調色。
     使用者要修改 ND 素材時要擋下來，建議改找 CC0 / BY 的替代品。
   - **CC0 / PDM**：不強制標註，但清單照樣記錄。

## 注意

- 匿名使用會被限流（429）；遇到就等提示的秒數再試，不要連續重打，也不要大量翻頁（Openverse 條款禁止爬取）。
- Openverse 的授權資訊來自各來源網站；正式上架前，重要素材請點來源網址再確認一次授權。
