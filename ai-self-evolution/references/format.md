# 欄位寫法

三個可以直接跑的例子：[程式](../../examples/code/contract.json)、[資料](../../examples/data/contract.json)、[文章](../../examples/article/contract.json)。

## 契約

| 欄位 | 必填 | 內容 |
|---|---|---|
| `schema_version` | 是 | 固定寫 4 |
| `goal` | 是 | 一句話的目標 |
| `done_when` | 是 | 完成條件清單 |
| `ask_owner` | | 必須先問的事。給 AI 讀，程式不檢查 |
| `limits` | | 預算和限制。給 AI 讀，程式不檢查 |
| `protected` | | 不准改的檔案或資料夾，這些位置也不准多出新檔 |
| `tests` | 兩者至少一項 | 要跑的測試 |
| `outputs` | 兩者至少一項 | 要檢查的成品 |
| `metrics` | | 新舊版各量一次的數字 |
| `required_tasks` | | 狀態檔裡必須通過的任務 |
| `max_same_failures` | | 同樣的錯幾次就停，預設 2 |
| `env_allow` | | 測試需要的環境變數名稱。沒列的不會傳進去，避免洩漏金鑰 |

契約至少要有一種能證明進步的方法：`fixes` 測試、`goal` 指標，或有檢查器的成品。

### tests

| 欄位 | 內容 |
|---|---|
| `id` | 名稱 |
| `cmd` | 指令，拆成清單。`{python}` 代表目前的 Python |
| `files` | 負責判分的檔案或資料夾，會被鎖住 |
| `min_cases` | 至少要跑幾個案例，預設 1 |
| `count` | 從輸出找案例數的規則，要有一個括號。unittest 和 pytest 不用寫 |
| `fixes` | `true` 代表舊版應該失敗、新版應該通過，成立就算進步 |
| `timeout` | 秒數，預設 60 |

不要把準備修改的檔案放進 `files`，否則一改就會被拒絕。`lock` 會在 `used_but_not_guarded` 列出指令用到但沒鎖的檔，請確認裡面沒有判分檔。

### metrics

指令最後一行要印出一個數字，或 `{"value": 數字}`。另外要寫 `id`、`cmd`、`files`，以及：

| 欄位 | 內容 |
|---|---|
| `better` | `higher` 或 `lower` |
| `role` | `goal` 是想改善的，`guard` 是不能變差的，預設 `goal` |
| `min_gain` | 至少進步多少才算，`goal` 必填 |
| `max_loss` | 最多容許變差多少，預設 0 |
| `repeat` | 重複量幾次取中間值。量時間這種會跳動的數字要調高 |

### outputs

每項要有 `id`、`path`、`checker`。

| `checker` | 怎麼查 |
|---|---|
| `text` | 必須出現 `contains`，不可出現 `forbids` |
| `json` | 能不能讀，有沒有 `keys` |
| `sha256` | 內容是否跟指定指紋一樣 |
| `command` | 執行 `cmd`，成功才算過，也要寫 `files` |
| `human` | 等人看過 |
| 沒寫 | 一律未驗證，不會放行 |

新的工作類型用 `command` 接自己的檢查程式，不用改 `avals.py`。

人看過的紀錄放在候選版外面，`candidate` 填 `check` 印出來的編號。候選版一改，這份紀錄自動失效：

```json
{"candidate": "編號", "approved": ["讀起來通順"]}
```

## 狀態檔

只有多步驟的工作才需要。里程碑就是依賴其他任務的任務，不另設欄位。

```json
{"tasks": [
  {"id": "整理資料", "deps": [], "state": "accepted",
   "evidence": {"logs/clean.txt": "檔案的 sha256"},
   "based_on": {"raw.csv": "檔案的 sha256"}},
  {"id": "寫報告", "deps": ["整理資料"], "state": "pending"}
]}
```

- `state`：`pending`、`running`、`review`、`accepted`、`blocked`
- `evidence`：證明做完的檔案。程式會打開重算指紋
- `based_on`：做的時候依據的檔案。檔案一變，這項和後面依賴它的都失效，不相干的保留

## 指令

```bash
python3 avals.py lock contract.json --baseline 舊版 --out locked.json
python3 avals.py check locked.json --baseline 舊版 --candidate 新版 --expect-lock 鎖定編號
python3 avals.py tasks state.json
python3 avals.py commit state.json --new 新狀態.json --expected 讀到的狀態編號 --reads 依據.json
```

`check` 會把每次結果記在鎖定檔旁邊的 `.attempts.jsonl`，用來判斷何時該換方法。要看完整輸出就加 `--report 檔名`。

結束碼：0 可保留，2 證據不足，3 拒絕，4 沒有進步。

## 做不到的事

- **不是沙箱。** 測試會執行候選版的程式。程式若蓄意造假，例如冒充測試工具，仍可能騙過檢查。不信任的內容請在可拋棄的環境跑。
- **AI 若能改到鎖定檔或人看過的紀錄，保護就失效。** 請放在它寫不到的地方，至少用 `--expect-lock` 核對擁有者自己保存的編號。
- **防覆蓋只限同一台機器的同一份檔案。** 分散在不同機器的對話，要另外共用一個寫入入口。
- **契約寫錯，它只會認真檢查錯的東西。**
- 花費、授權和正式上線，由執行環境和擁有者控管。
