# ZeroAI

一個基於 Discord.py、Gemini API 的小 AI。開源版本會與 Discord 正式版本有所差別，如功能上的閹割，或 API 的種類不會和正式版本一模一樣，就當圖一樂吧 :3

正式版：https://zeroai.anteam.net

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

## 指令

| 指令 | 說明 |
|---|---|
| `/help` | 指令說明 |
| `/model` | 切換使用的 Gemini 模型 |
| `/draw` | 生成圖片 |
| `/memory` | 開關對話記憶（管理員） |
| `/clear_memory` | 清除本伺服器的對話記憶（管理員） |
| `/bind`、`/unbind` | 綁定／解除綁定頻道（管理員） |
| `/set_prompt` | 設定伺服器專屬人設（管理員） |
| `/ping` | 查看延遲與狀態 |

右鍵任何訊息 → 應用程式 → 可選「翻譯這則訊息」或「摘要這則訊息」。

---

# 注意事項

需要 Python 3.10 以上。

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

AGPL-3.0，詳見 [LICENSE](LICENSE)。
