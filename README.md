# ZeroAI

一個基於 Discord.py、Gemini API 的小 AI。開源版本會與 Discord 正式版本有所差別，如功能上的閹割，或 API 的種類不會和正式版本一模一樣，就當圖一樂吧 :3

正式版：https://zeroai.my

---

# API 的配置

去這 -> https://aistudio.google.com/api-keys 申請一個 API Key（要不要開付費就依個人財力判斷，開的話微調程式即可使用和正式版一樣的模型）

再去這 -> https://discord.com/developers/applications 創建一個 Discord Bot，拿 Token（這兩個都是很重要的東西，千萬別洩漏了！）

再安裝 Python 還有套件

```bash
pip install -r requirements.txt
```

把這兩個資料填進去對應的欄位。建議用環境變數，這樣就不會不小心把金鑰推上 GitHub：

```bash
export DISCORD_TOKEN="你的 Discord Bot Token"
export GEMINI_API_KEY="你的 Gemini API Key"
```

Windows PowerShell：

```powershell
$env:DISCORD_TOKEN="你的 Discord Bot Token"
$env:GEMINI_API_KEY="你的 Gemini API Key"
```

啟動：

```bash
python ZeroAI_Open_Source_Edition.py
```

啟動後邀請 Bot 到對應伺服器就可以玩玩看了。

---

# 功能

**對話** — 直接 `@ZeroAI`，或用 `/bind` 綁定頻道後在該頻道說話。可以丟圖片、PDF、純文字檔給它看。內建 Google 搜尋，回答時查得到即時資訊。

**生圖** — `/draw` 以文字生成圖片，內建兒少內容防護。

**記憶** — `/memory` 開啟後，它會參考該伺服器最近 10 則對話的脈絡。

**思考脈絡** — 對 ZeroAI 的回覆按右鍵 → 應用程式 →「顯示思考脈絡」，看它回答前怎麼想（只有你看得到）。思考摘要只存在記憶體，Bot 重啟後就看不到了。

## 指令

| 指令 | 說明 |
|---|---|
| `/help` | 指令說明 |
| `/model` | 切換使用的 Gemini 模型（2.5 Flash、3.5 Flash、3.1 Pro、3.1 Flash-Lite、Flash 最新版） |
| `/draw` | 生成圖片 |
| `/memory` | 開關對話記憶（管理員） |
| `/clear_memory` | 清除本伺服器的對話記憶（管理員） |
| `/bind`、`/unbind` | 綁定／解除綁定頻道（管理員） |
| `/set_prompt` | 設定伺服器專屬人設（管理員） |
| `/ping` | 查看延遲與狀態 |

右鍵任何訊息 → 應用程式 → 可選「翻譯這則訊息」或「摘要這則訊息」；對 ZeroAI 的回覆還可以選「顯示思考脈絡」。

---

# 注意事項

需要 Python 3.10 以上。

從 V3.7 以前的版本升級：資料庫檔名改成 `bot_data_oss.db`（避免和正式版的 `bot_data.db` 放在同一個資料夾時互相寫壞），把原本的 `bot_data.db` 改名成 `bot_data_oss.db` 就能保留綁定、人設與記憶設定。

要去 Developer Portal 開啟 **Message Content Intent**，不然 Bot 讀不到訊息內容，會變成完全沒反應。

邀請時至少給這些權限：檢視頻道、發送訊息、嵌入連結、附加檔案、讀取訊息記錄。

---

# 和正式版的差別

開源版只用 Gemini，以下這些只有正式版有：

- 多家模型（OpenAI、Anthropic、xAI、NVIDIA、Groq）
- 用講話的方式管理伺服器、批次處理成員
- 內容安全審核、自動風控、驗證系統
- 語音對話、語音合成、影片生成
- 沙箱程式執行、內建遊戲

---

# 授權

自 2026 年 10 月 11 日起發布的版本，採用**「ZeroAI 開源版有限分發授權條款 1.0」**，授權方為一個團隊網路科技工作室（anTeam Network Studio），全文見 [LICENSE](LICENSE)。這是限制性的原始碼公開授權，不是 OSI 認可的開源授權。

- **可以**：免費下載、執行（包括在自己或自己管理的 Discord 伺服器跑 Bot）、研究、修改。
- **可以分發**：免費分發原版或修改版，但要附上授權全文、保留著作權聲明、標明來源；修改版要說明改了哪裡，並標示不是官方版本。
- **不可以**：商業用途（販售、收費服務、付費功能、收費代架）、移除著作權聲明，或用「ZeroAI」的名稱公開提供或推廣 Bot。

需要商業授權，請寄信到 [info@anteam.net](mailto:info@anteam.net)。

在此之前以 AGPL-3.0 發布的版本，仍依 AGPL-3.0。
