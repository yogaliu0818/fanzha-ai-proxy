# 反詐中心模型 · 文字代理

將國家反詐 AI 轉換為 OpenAI 相容 API 的輕量級反向代理服務，支援串流輸出、多輪對話與自動憑證續期。

**本專案僅供學習與技術研究使用，請勿用於任何非法用途，使用者須自行承擔相關風險與責任。**

這是第三方 Python 代理，提供 Chat Completions 與 Responses 的部分文字介面。
模型名稱固定為「反詐中心模型」，無法透過 model 參數切換底層模型。

## 資料會送到哪裡

代理會把本次請求內的所有文字訊息（含 system、developer、instructions、歷史回答）
送到 https://xzfzznt.gaj.sh.gov.cn 。請勿附上私人資料、密碼、金鑰或機密原始碼。
本機不保存對話，無法保證上游的保存期限。只使用經授權的上游帳號。
代理端金鑰只供本機驗證，請勿把上游憑證交給聊天客戶端。

## 在 Windows 啟動

使用 Python 3.11 以上。下列命令在 D 槽執行，已經建立虛擬環境時可跳過安裝。

```powershell
Set-Location D:\CodexBuild\fanzha-ai-proxy
$env:TEMP = $env:TMP = 'D:\CodexBuild\Temp'
$env:PIP_CACHE_DIR = 'D:\CodexBuild\pip-cache'
python -B -m venv .venv
.\.venv\Scripts\python.exe -B -m pip install --no-compile --only-binary=:all: -r requirements.txt
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

在本機編輯 .env，填入 PROXY_API_KEY 和 FANZHA_ACCESS_TOKEN。兩者必須不同。
可使用 Python 的 secrets.token_urlsafe(32) 產生獨立的隨機代理金鑰。
FANZHA_REFRESH_TOKEN 選填。系統環境變數優先於專案根目錄的 .env。
不讀取 config.json。請保留預設本機位址，勿將服務直接公開到網際網路。

```powershell
.\.venv\Scripts\python.exe -B main.py
```

客戶端 Base URL 為 http://127.0.0.1:8088/v1 ，API Key 填代理金鑰。
模型清單與生成介面都要求 Authorization 標頭，格式為 Bearer 加一個空格及代理金鑰。
GET /health 僅表示本機服務正在運作，不會測試上游帳號。

## 支援範圍

| 路徑 | 可用欄位 |
|---|---|
| GET /v1/models | 單一模型 |
| POST /v1/chat/completions | messages、model、stream |
| POST /v1/responses | input、instructions、model、stream、store=false |

- messages 接受 system、developer、user、assistant，最後一則須為 user。input 也可直接傳字串。
- 支援文字及文字片段陣列。客戶端須每次附上歷史。代理會把多則訊息編成一段帶角色的文字，無法保證原生系統指令優先權。
- 不支援圖片、工具、previous_response_id、temperature、max_tokens 等參數，會回傳 400。需要這些功能的客戶端可能無法使用。
- 上游未提供可驗證的 Token 計數。Chat 省略 usage，Responses 的 usage 為 null。不可據此估算帳單。
- 請求上限 256 KiB、128 則訊息，組合後上限 32,000 字元。超限拒絕，不靜默截斷。
- MAX_CONCURRENCY 預設 4，額滿回傳 429。TIMEOUT_SECONDS 預設 60，為 HTTP 各階段的逾時設定，並非整段回答的總時限。
- 同一程序共用一組上游帳號與連線池。401 時最多續期並重試一次，已開始傳送回答就不重播。新憑證只存在記憶體，重啟後可能需更新 .env。
- 首段文字前失敗會回傳 HTTP 錯誤。串流開始後失敗會發出 error 物件或 response.failed。若缺少結束事件，視為不完整回答。

## 開發與測試

main.py 負責啟動，app/config.py 讀取設定，routes.py 負責本機驗證與併發，
conversation.py 驗證文字，client.py 處理上游請求和續期，streaming.py 組裝回應。
修改時請讓兩種 API 共用上游流程。新增協定行為要包含成功和失敗測試。

```powershell
.\.venv\Scripts\python.exe -B -m unittest discover -s tests -v
```

測試使用 HTTPX MockTransport，不需要真實帳號，也不驗證上游是否仍沿用相同的回應格式。
