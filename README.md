# AVAls · AI 自我檢測與演化 v3.4

讓 AI 在多輪修改中保留有效成果，找出下一個需要改善的問題，並用同一套標準驗收。適用於反覆修正程式、整理資料、編輯文章，以及跨對話接手工作。

**例子**　名單原本有 3 筆重複資料。第一輪清到 0 筆，第二輪又出現 2 筆。即使優於最初版本，第二輪仍會被拒絕。若有人數相同但成員被替換，範例也會攔下。

[下載最新 ZIP](https://github.com/upqq21477-star/AVAls/archive/refs/heads/main.zip) · [技能入口](ai-self-evolution/SKILL.md) · [命令與格式](ai-self-evolution/references/format.md) · [版本差異與遷移](docs/changes.md)

## 手機開始使用

1. 下載整包 ZIP，連同要改善的內容交給能解壓和執行 Python 的 AI。只想審核時，明確寫「只審核」。
2. 複製下方題詞，填寫前三行。已有鎖定編號與交接資料就一併提供。
3. 首次確認每項檢查能抓到你真正關心的錯誤。將鎖定編號保存在工作區之外。下一次說「繼續」時，沿用同一個編號及進度。

```text
目標＝
要保留的成果與不能做的事＝
完成條件及可用額度＝

讀 ai-self-evolution/SKILL.md，優先接續現有狀態。
初次先列出每項要求、檢查方法及一個應被拒絕的反例。
確認後才鎖定。只改副本，先處理最影響交付的缺陷。
已核准自動試作時，先讀 advise，再從最佳副本執行一次 step。
每輪回報成果、進度、效益、核心偏移與裁決。
證據不足就明列缺口。未經授權不花額度、不刪除、不部署。
收尾時保留可供下一個對話接手的版本、狀態、證據和下一步。
```

只讀文字時，AI 可以分析缺陷與設計驗收方法，所有未執行的測試必須標記為未驗證。下載 ZIP 不會安裝背景服務，工作需要由 AI 或操作者啟動。

## 哪些工作由誰完成

| 工作 | 負責方式 |
|---|---|
| 找出缺陷、選改善策略、施工 | AI 或操作者先重現問題。選用 learning 時，程式可在已核准的方法中挑選並試作 |
| 鎖定標準 | `lock` 記錄契約、原始目錄、保護檔及判分檔的指紋 |
| 追蹤計畫 | `tasks` 依實際證據列出可沿用、過期、等待和下一個可做的任務 |
| 比較新舊成果 | `check` 在暫存副本執行命令、核對成品、量測指標並保存報告 |
| 續跑與協作 | `status` 讀取進度和版本，`commit` 防止舊狀態覆蓋新狀態 |
| 採用與部署 | 由擁有者決定。`adopt` 只登記已確認採用的版本，不會替換檔案或發布 |

「演化」指可驗證的成果、操作方式和技能修訂。工具不訓練模型，也不自動發明新策略。AI 實際少做幾次、節省多少 Token 或提升多少品質，都需要專案內的量測。

## 一次看懂三種範例

| 範例 | 改善方法 | 防止誤判 |
|---|---|---|
| [程式](examples/code/contract.json) | 折扣超過總價時歸零 | 舊版必須跑出預期錯誤，候選須同時通過舊功能測試 |
| [資料](examples/data/contract.json) | 減少重複列 | 比對完整欄位、所有不同列的集合與人數，禁止同人數換人 |
| [文章](examples/article/contract.json) | 補齊日期與時間 | 先查必要詞，再由人確認內容。未核准時停在 blocked |

## 實際試跑

需要 Python 3.9 以上。工具本身只用標準函式庫，專案測試所需套件另計。以下在解壓後的倉庫根目錄以 Bash 執行，練習使用獨立暫存目錄。正式使用時請改用可持久保存、由擁有者控管的目錄。

```bash
TOOL=ai-self-evolution/scripts/avals.py
WORK=$(mktemp -d)
LOCK="$WORK/locked.json"
JOB=examples/code

python3 "$TOOL" lock "$JOB/contract.json" --baseline "$JOB/old" --out "$LOCK" > "$WORK/id.json"
cat "$WORK/id.json"
ID=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["lock"])' "$WORK/id.json")

python3 "$TOOL" check "$LOCK" --expect-lock "$ID" --baseline "$JOB/old" --candidate "$JOB/new"
python3 "$TOOL" status "$LOCK" --expect-lock "$ID" --candidate "$JOB/new"
```

首次會得到 `accept_candidate`。此時 `best` 指向候選，`current` 保持原始版。原樣再驗一次會得到 `no_gain` 和 `reverified: true`，不重複計算同一次修復。正式驗收的 ID 要來自擁有者獨立保存的紀錄。

在倉庫根目錄執行完整測試，包含跨輪更新、資料替換、依賴變更、併發寫入和核准失效。

```bash
python3 -B -m unittest discover -s ai-self-evolution/scripts
```

## 讓 AI 從實際錯誤學習

想要逐輪試不同做法時，先讓擁有者確認可執行的腳本、目標、不可破壞的成果和最多次數。每次呼叫 `step` 都只在新副本試一個方法，驗收結果會影響下一次選擇。`advise` 可以先看推薦理由，不施工。

[練習案例](examples/learning/contract.json) 提供兩種方法。第一種直接移除末列，會遺失成員，必須拒絕。第二種只移除一列重複資料。再下一輪會優先沿用成功的方法，直到重複列為零。採用版本維持原本的資料。

以下在倉庫根目錄用 Bash 試跑。第一輪預期退出碼為 3。正式工作要先審核腳本，在工作區外保存鎖定編號和進度。

```bash
TOOL=ai-self-evolution/scripts/avals.py
JOB=examples/learning
WORK=$(mktemp -d)
LOCK="$WORK/locked.json"
python3 "$TOOL" lock "$JOB/contract.json" --baseline "$JOB/old" --out "$LOCK" > "$WORK/id.json"
ID=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["lock"])' "$WORK/id.json")
avals_example_trial() {
  python3 "$TOOL" step "$LOCK" --expect-lock "$ID" --baseline "$JOB/old" --source "$1" --out "$WORK/$2"
}
avals_example_trial "$JOB/old" first || test "$?" = 3
avals_example_trial "$JOB/old" second
avals_example_trial "$WORK/second" third
python3 "$TOOL" advise "$LOCK" --expect-lock "$ID"
```

看最後的 `metrics` 核對原始值與最佳候選值，`benefit` 列出有紀錄的試作次數、通過次數、耗時與每次成功分攤的秒數。Token 和費用缺乏來源時顯示 `null`。示範中的失敗也會消耗次數。遇到阻塞或中斷，先查證原因，禁止盲目重跑。

未設定 `learning` 的 v3.3 契約和進度可繼續使用。已鎖定的工作若要啟用試作，須先保留舊資料，核對歷史最佳，再經確認另建契約。只支援能以目標指標量測、自動驗收的單步工作。人工判讀或多步驟工作請用原有的 `tasks`、`check` 與 `status`。

## 如何驗證技能自身的改動

保留一份已確認版本的 [獨立驗收程式](ai-self-evolution/scripts/audit.py)，用它測試待更新的 `avals.py` 和同目錄的 `learning.py`。自測時可以在倉庫根目錄執行下列命令。正式比對時將第一個路徑換成獨立保存的驗收程式，並核對其指紋。

```bash
python3 -B ai-self-evolution/scripts/audit.py --candidate ai-self-evolution/scripts/avals.py
```

| 必須保留的能力 | 驗收方法 |
|---|---|
| 錯誤學習 | 故意產生有進度卻破壞保護項的成品，確認拒絕後會改試別的方法 |
| 持續迭代 | 跨程序承接中間成果，確認成果退回舊版時遭拒，未經採用不改現行版 |
| 自我優化 | 驗收程式另讀成品，確認目標達成後停止，並核對原始資料與效益 |
| 改善選擇方法 | 比較有無經驗的兩組。另以有效方法交替的任務，實測沿用失效後能否調整選擇順序 |

這些是小型行為測試。三組固定案例會把有效方法分別放在第一、第二、第三位。兩組從相同的中間成果開始，對照組用 `check` 登記該成果，實驗組有第一階段的試作經驗。只比較下一階段的次數，建立經驗與驗收本身也有成本。完整結果和邊界見 [版本紀錄](docs/changes.md)。

## 如何讀取裁決

| 裁決 | 退出碼 | 下一步 |
|---|---:|---|
| `accept_candidate` | 0 | 通過已配置的必要檢查，且有新改善。保留最佳副本，另行決定採用 |
| `blocked` | 2 | 依據、權限或執行結果不足。補齊後重驗 |
| `reject` | 3 | 測試失敗、違反保護、指標退步或未達硬門檻。維持先前成果 |
| `no_gain` | 4 | 無新改善或未滿足最小改善要求。停止該路徑 |

比較時區分原始基準 `baseline`、已登記採用版 `current`、最佳候選 `best` 和本輪 `candidate`。各指標依歷史最佳值及允許退步量分別把關，不以總分抵銷缺陷。相同策略對不同候選累積相同拒絕原因達上限，下一次會要求換方法。

## 跨對話交接

- 保留原始目錄、已採用版本及最佳候選實體副本。工具保存版本指紋，檔案備份由操作者管理。
- 一起保留鎖定檔、旁邊的 `.progress.json` 和 `.progress.json.reports/`，另帶任務狀態、人工驗收紀錄與擁有者保存的編號。報告可含私人測試輸出，請留在私人工作區。
- 接手先執行 `status`，比對版本和最終目標。對多步驟工作，提供 `--state` 及 `--candidate`，確認失效範圍和必要任務。中斷的操作先確認是否已產生副作用。
- 收斂前檢查完整回歸、實際使用環境、遷移、備份及回退。現行版與清冊不符時，先釐清差異，保留已採用成果。

## 使用邊界

工具只能核對已寫入契約的檢查，不理解任意自然語言要求。檔案一致並不能證明內容正確。成本、權限、主觀品質、實際資料是否被下游使用，仍需相應的宿主控制、測試或人工確認。

驗收會執行專案程式，暫存副本無法隔離系統權限。不信任的專案請在可拋棄、無敏感資料的隔離環境執行。鎖定檔、進度和核准紀錄應由獨立可信任的操作者保管。有權改寫整套紀錄的人仍能改變裁決依據。

試作依賴本地腳本，無背景排程，不改模型權重，不自動新增程式或取得執行權。

v3.2 的契約不能直接套用。請依 [遷移步驟](docs/changes.md) 對照舊設定，保留既有成果後重新驗收。
