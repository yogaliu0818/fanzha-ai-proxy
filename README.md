# Fanzha AI Proxy Enhanced

將中國國家反詐中心的 AI 服務轉換為 OpenAI 相容 API 的輕量級反向代理服務，支援串流輸出、多輪對話與自動憑證續期。

**本專案僅供學習與技術研究使用，請勿用於任何非法用途，使用者須自行承擔相關風險與責任。**

![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)
[![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)](requirements.txt)
[![離線測試](https://img.shields.io/badge/tests-19%20offline-2563EB)](tests/test_proxy.py)
[![GitHub Stars](https://img.shields.io/github/stars/yogaliu0818/fanzha-ai-proxy?style=flat)](https://github.com/yogaliu0818/fanzha-ai-proxy/stargazers)

[加強版改進](#加強版改進) · [快速部署](#快速部署) · [環境變數](#環境變數) · [API 範例](#api-範例) · [客戶端相容性](#客戶端相容性) · [常見問題](#常見問題)

## 核心特色

- **兩種文字介面**　Chat Completions 和 Responses 都能一次取得完整回答，或透過 SSE 逐段接收。
- **多輪對話**　客戶端附上歷史訊息，代理依角色與順序整理成同一段文字。每次請求各自獨立。
- **分開管理金鑰**　客戶端只需本機代理金鑰。上游憑證由代理管理，遇到授權過期時可自動續期一次。
- **辨識不完整回答**　收到第一段有效文字才開始串流。若上游提前斷線，客戶端會收到失敗訊號。

> [!IMPORTANT]
> **本機執行仍會傳送資料。** 代理會把本次請求中的問題、歷史回答、系統與開發者指令送到 `xzfzznt.gaj.sh.gov.cn`。請勿傳送個資、密碼、API 金鑰或機密原始碼。代理不保存對話，無法確認上游的資料保存期限。

## 加強版改進

以下比較以[原版 3ebb428](https://github.com/lfzk550/fanzha-ai-proxy/blob/3ebb42813915bcd256894786637ef6568d3713e9/main.py)為準。

| 情境 | 原版 | Enhanced |
|---|---|---|
| 選擇模型 | 列出三個名稱，指向同一上游 | 統一顯示 **反詐中心模型** |
| 接入客戶端 | Chat Completions | 增加 Responses 文字介面 |
| 接續前文 | 通常只取最後一則使用者訊息 | 傳送本次附上的完整文字歷史 |
| 驗證請求 | 可直接傳入上游憑證 | 強制驗證獨立的代理金鑰 |
| 憑證過期 | 續期後聊天仍可能沿用舊憑證 | 以新憑證重建會話，並行請求共用續期結果 |
| 上游沒有回答 | 可能回傳固定問候語 | 回報錯誤，保留失敗原因代碼 |
| 計算用量 | 把字元數當作 Token 數 | 用量不明時省略或回傳 `null` |
| 多人同時請求 | 每次建立 HTTP 客戶端 | 共用連線池，可設定並發上限 |

## 快速部署

準備 Git、Python 3.11 以上版本及經授權的上游憑證。只想了解程式行為，可以直接執行[離線測試](#離線測試)，不必登入上游。

### 1. 取得專案

```sh
git clone https://github.com/yogaliu0818/fanzha-ai-proxy.git
cd fanzha-ai-proxy
```

已有本機副本時，直接進入專案目錄。以下命令都從該目錄執行。

### 2. 安裝依賴並建立設定檔

**Windows · PowerShell**

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

**Linux / macOS · Bash 或 Zsh**

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
test -f .env || cp .env.example .env
chmod 600 .env
```

### 3. 填入兩組不同的憑證

編輯專案根目錄的 `.env`。將自訂的隨機金鑰填入 `PROXY_API_KEY`，再將已獲授權的上游存取憑證填入 `FANZHA_ACCESS_TOKEN`。兩者都不可留白或包含空格。若要自動續期，另填 `FANZHA_REFRESH_TOKEN`。

### 4. 啟動與檢查

| 平台 | 啟動命令 |
|---|---|
| Windows | `.\.venv\Scripts\python.exe main.py` |
| Linux / macOS | `.venv/bin/python main.py` |

開啟 [本機健康檢查](http://127.0.0.1:8088/health)，看到 `{"status":"ok"}` 表示代理正在執行。此步驟不會驗證上游憑證。按 **Ctrl+C** 停止服務。

## 環境變數

系統環境變數優先於 [`.env`](.env.example)。程式不讀取 `config.json`，修改設定後請重新啟動。

| 名稱 | 預設值 | 用途 |
|---|---|---|
| `PROXY_API_KEY` | 必填 | 客戶端連到代理時使用，必須與上游憑證不同 |
| `FANZHA_ACCESS_TOKEN` | 必填 | 代理向上游發送請求時使用 |
| `FANZHA_REFRESH_TOKEN` | 選填 | 在尚未輸出回答時，允許遇到上游 401 後續期並重試一次 |
| `HOST` | `127.0.0.1` | 預設只接受本機連線，請勿直接公開服務 |
| `PORT` | `8088` | 監聽埠，範圍 1–65535 |
| `MAX_CONCURRENCY` | `4` | 每個程序可同時處理的生成請求數，範圍 1–64 |
| `TIMEOUT_SECONDS` | `60` | HTTP 各階段的逾時秒數，範圍 1–600，整段回答可能更久 |

## API 範例

在另一個終端機設定 **`PROXY_API_KEY` 環境變數**，值須與代理一致。以下範例不會讀取伺服器的 `.env`，也不需要上游憑證。請依實際設定調整連接埠。

### cURL · 取得模型清單

在 Bash 或 Zsh 執行。這項請求可驗證本機金鑰，不會呼叫上游。

```bash
curl -fsS http://127.0.0.1:8088/v1/models \
  -H "Authorization: Bearer $PROXY_API_KEY"
```

### Python · 接續上一輪對話

使用專案虛擬環境中的 HTTPX。第二次提問時，客戶端要同時傳入先前的問答。

```python
import os
import httpx

response = httpx.post(
    "http://127.0.0.1:8088/v1/chat/completions",
    headers={"Authorization": "Bearer " + os.environ["PROXY_API_KEY"]},
    json={
        "model": "反詐中心模型",
        "messages": [
            {"role": "user", "content": "有人傳簡訊說包裹需要補繳運費。"},
            {"role": "assistant", "content": "請先不要點開簡訊中的連結。"},
            {"role": "user", "content": "那我要怎麼確認包裹狀態？"},
        ],
    },
    timeout=90,
)
response.raise_for_status()
print(response.json()["choices"][0]["message"]["content"])
```

### JavaScript · 使用 Responses

儲存為 `example.mjs`，使用 Node.js 20 以上版本執行 `node example.mjs`。請勿將代理金鑰放進公開網頁。

```javascript
const response = await fetch("http://127.0.0.1:8088/v1/responses", {
  method: "POST",
  headers: {
    "Content-Type": "application/json",
    Authorization: `Bearer ${process.env.PROXY_API_KEY}`,
  },
  body: JSON.stringify({
    model: "反詐中心模型",
    instructions: "請用繁體中文，以三點回答。",
    input: "如何辨識假客服來電？",
    store: false,
  }),
});
const data = await response.json();
if (!response.ok) throw new Error(data.error?.code ?? String(response.status));
console.log(data.output[0].content[0].text);
```

### 串流輸出

兩個生成端點都接受 `"stream": true`。只有收到成功結束訊號時，才把回答視為完整。

| 介面 | 文字片段 | 完成 | 中途失敗 |
|---|---|---|---|
| Chat Completions | `choices[0].delta.content` | `[DONE]` | 含 `error` 的資料事件 |
| Responses | `response.output_text.delta` 的 `delta` | `response.completed` | `response.failed` |

## 客戶端相容性

在支援自訂端點的客戶端填入 Base URL `http://127.0.0.1:8088/v1`、本機代理金鑰與模型名稱 `反詐中心模型`。若客戶端會自動加上 `/v1`，請只填到埠號。

| 介面 | 可傳入的欄位 |
|---|---|
| `POST /v1/chat/completions` | `model`、`messages`、`stream` |
| `POST /v1/responses` | `model`、`input`、`instructions`、`stream`、`store: false` |

- **文字聊天** 支援字串與文字片段陣列。訊息角色可用 `system`、`developer`、`user`、`assistant`，最後一則須為 `user`。角色會轉成文字，上游未必遵循指令優先順序。
- **功能限制** 圖片、工具呼叫、`previous_response_id`、`temperature`、`max_tokens` 等未支援欄位會觸發 HTTP 400。請先關閉客戶端自動附加的選項。
- **驗證範圍** 本機 API 已以模擬上游測試。尚未驗證 Codex CLI、LobeChat、NextChat 或真實上游的端到端相容性。

## 常見問題

**為什麼健康檢查成功，聊天還是失敗？**

`/health` 只檢查本機程序。先用上方 cURL 範例確認代理金鑰，再根據生成請求的 `error.code` 排查。

| HTTP | 可能原因與處理方式 |
|---|---|
| 400 | 檢查欄位、模型名稱與訊息格式 |
| 401 | 檢查客戶端的代理金鑰與 Bearer 標頭 |
| 413 | 請求超過 256 KiB 或組合後超過 32,000 字元，請縮短歷史 |
| 429 | `proxy_busy` 表示本機已滿，`upstream_rate_limited` 表示上游限流 |
| 502 | 檢查上游授權、會話或回應格式。若為 `incomplete_stream`，表示缺少結束訊號 |
| 504 | 上游逾時，稍後再試 |

**為什麼重啟後還要更新憑證？**

續期結果只保留在記憶體中。重啟會重新讀取設定，若舊憑證已失效，請更新本機設定。

**能一直保留對話嗎？**

每次最多傳 128 則訊息。超過時會回傳 400，客戶端可先整理或縮短歷史。代理不會自動刪除較早的內容。

## 離線測試

安裝依賴後，從專案目錄執行。測試以 HTTPX MockTransport 模擬上游，涵蓋金鑰驗證、並發續期、兩種回應格式、串流取消與錯誤處理。

| 平台 | 命令 |
|---|---|
| Windows | `.\.venv\Scripts\python.exe -B -m unittest discover -s tests -v` |
| Linux / macOS | `.venv/bin/python -B -m unittest discover -s tests -v` |

修改協定時，請同步更新 [輸入驗證](app/conversation.py)、[上游請求](app/client.py) 或 [輸出格式](app/streaming.py) 的相關測試。提交問題時請移除日誌中的憑證與個人資料。

## 免責聲明

本專案由第三方維護，與中國國家反詐中心及 OpenAI 均無隸屬或背書關係。請只使用獲授權的帳號並遵守上游服務條款。上游可能變更介面、配額或存取政策，本專案無法保證服務持續可用。

## 致謝

感謝 [lfzk550](https://github.com/lfzk550) 建立 [fanzha-ai-proxy](https://github.com/lfzk550/fanzha-ai-proxy)。本 Fork 在原版的文字代理基礎上，重新設計了憑證管理、對話處理與錯誤回報。
