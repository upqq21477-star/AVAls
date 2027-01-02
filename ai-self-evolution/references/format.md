# 契約、狀態與命令 · v3.9 復原候選

範例可直接讀取 [程式](../../examples/code/contract.json)、[資料](../../examples/data/contract.json) 與 [文章](../../examples/article/contract.json)。以下命令以技能資料夾為起點，檔名代表你的工作檔。正式專案請在倉庫外保管工作資料。

## 契約 schema 5

| 欄位 | 如何使用 |
|---|---|
| `schema_version` | 固定為 5 |
| `ai_native` | 新的 AI 流程優化任務採用[效益量測](#native)。一般任務與未啟用的舊契約維持原裁決 |
| `goal` | 一句話描述要改善的結果 |
| `done_when` | 非空物件，每項條件對應至少一個已宣告檢查 ID |
| `ask_owner`、`limits` | 需擁有者決定的行動與成本限制，供 AI 和宿主管控 |
| `protected` | 不可變更的檔案、目錄或 glob。鎖定時至少匹配一檔，候選不可增刪或改寫匹配檔 |
| `tests`、`outputs` | 至少一類非空。所有宣告的檢查都會執行，受保護檔案不符時提前拒絕 |
| `metrics` | 比較原始版、歷史最佳值與候選值 |
| `plan`、`required_tasks` | 任務 ID 到直接依賴的對照表，以及本階段必須通過的任務清單 |
| `max_same_failures` | 同一策略使用不同候選得到相同拒絕原因的上限，預設 2 |
| `require_declared_diff` | 選填布林值。設為 `true` 時，每次 `check` 必須附 `--declared-diff`，未附即 `blocked`。自動 `step` 由程式直接記錄實際差異 |
| `env_allow` | 除基本系統變數外准許傳給命令的變數名稱。不要提供金鑰 |

三類檢查 ID 必須全域唯一。`done_when` 會查核是否存在對應檢查，不能判斷檢查是否完整代表目標。至少要有能提供進步證據的修復測試、目標指標、文字、JSON、雜湊或人工驗收。自訂命令與集合比對只作保護。

### 命令與測試

- 命令項都需要 `id`、`cmd`（參數陣列，`{python}` 指目前直譯器）、`files`（要保護的判分檔案或資料夾）。可指定 `timeout`，每次預設 60 秒，最高 3600 秒。每次從新副本執行，不能依賴上一個命令的暫存產物。
- 測試用 `min_cases` 指定最低有效案例數，預設 1。支援常見 unittest 和 pytest 摘要。自訂輸出可設 `count` 正規表示式，使用一個擷取群組，最後一次匹配須為數字。輸出解析無法抵抗偽造，重要測試需獨立保管。
- `fixes: true` 必須設定可辨識目標錯誤的 `expected_failure` 字串。首次比較時，基準須達最低案例數、確實失敗且包含該訊息，候選通過才算修復。基準原已通過的項目不計改善。已有最佳候選後，該測試繼續作為必要回歸。
- `used_but_not_guarded` 只提示直接出現在命令參數的檔案。請另行檢查間接載入的判分程式與環境版本。不要把預定要修改的產品檔列入判分檔。

### 指標

最後一行需是有限數字或 `{"value": 12}`。設定 `better` 為 `higher` 或 `lower`。`repeat` 為 1 到 50，取中位數。記錄兩側數值與各自最後一次量測輸出。

- `role: goal` 是要改善的項目，預設使用。必填正數 `min_gain`。未設 `target` 時，每個目標都要維持相對原始版的最低改善量，否則無收益。
- `role: guard` 是保護項，不會單獨產生收益。
- 可選 `target` 是絕對門檻。越高越好時至少達到該值，越低越好時至多該值。未達門檻拒絕。已達門檻仍須至少一項新收益才保留候選。
- 所有指標都與當輪原始值和已保存的最佳值中較好者比較。退步超過 `max_loss` 就拒絕，預設 0。目標改善達 `min_gain` 才算一次新收益。不同指標的最佳值可來自不同版本，事先決定可接受的取捨。

### 成品

每項需填 `id`、`path` 與 `checker`。檔案路徑相對於被檢查的目錄。缺檔拒絕，未設檢查器則阻塞。

| checker | 判準 |
|---|---|
| `text` | 非空白 UTF-8，符合 `contains` 及 `forbids` 字串清單，至少設定一項 |
| `json` | 可解析，可指定頂層 `keys` |
| `sha256` | 與指定的 `sha256` 完全相同 |
| `csv_set` | `columns` 為完整有序欄名。比較原始與候選的不同資料列集合，忽略順序和重複次數。搭配指標判斷重複次數 |
| `command` | 執行自訂檢查命令，退出碼須為 0。使用 `files` 鎖住檢查器 |
| `human` | 須有本輪有效的人工核准 |

先跑 `check` 取得 `lock`、`against` 與 `candidate`。擁有者審核後在候選外提供核准檔，三個編號都必須匹配。僅確認合格時省略 `improved`。只有確實對照後判定優於比較版，才把該 ID 加入 `improved`。

```json
{
  "lock": "本次鎖定編號",
  "against": "本輪比較版本",
  "candidate": "候選指紋",
  "approved": ["讀起來通順"],
  "improved": ["讀起來通順"]
}
```

### 檔案變動與核准

`check` 和成功產生副本的 `step` 都依路徑與內容指紋比較。`diff` 對照上一個最佳版本，首次對照原版。完整報告的 `from_baseline` 對照原版。略過 `.git`、`__pycache__`、`.DS_Store`，不檢查空目錄、檔案權限或語意。舊進度若缺少最佳清冊且已有改善，請給 `check` 加上 `--best-source 最佳副本`。程式會核對指紋。

施工者在候選外提交 `diff.json`，三欄都需要，路徑依字串升序。用 `check ... --declared-diff diff.json` 對帳。多報、漏報或分類錯誤都退回。沒有啟用強制申報時，省略該選項只會生成實際清單，不會分析自然語言摘要。

```json
{"added":["new.txt"],"changed":["price.py"],"removed":["old.txt"]}
```

刪除或改名原則上退回。擁有者確認後，可在原 `--approvals` 檔加入 `removed` 對照表。鍵須完整等於本輪消失的檔名。純刪除填 `null`，改名或合併填候選中實際存在的路徑。程式只確認對照與三個編號，內容是否正確合併仍要測試。受保護檔案不能用此方式解禁。`step` 沒有刪除授權入口。

```json
{"lock":"鎖定編號","against":"最佳版本指紋","candidate":"候選指紋","approved":[],"removed":{"old.txt":"new.txt"}}
```

<a id="checkpoint"></a>

### 工作包外的進度核對

1. 在可信執行環境使用預設 `~/.local/state/avals/`，或在 `lock` 前指定 `AVALS_LEDGER_DIR` 為工作區外的持久絕對路徑。續做時使用相同紀錄，勿使用隨工作包還原的磁碟快照。
2. 新鎖每次寫入進度，更新 `<鎖定編號>.json` 的 `lock`、`revision`、`progress`。`revision` 是寫入序號，包含試作預留、結算、中斷處理與採用。實際用量看 `advise.used`。每次讀取會驗證進度與歷史報告。另一份相同鎖的工作包若落後，將會被擋下。
3. 換環境前停止所有寫入，將最新核對檔獨立保存。交接時由擁有者復原核對檔，再以原編號執行 `status`。核對檔遺失、過舊或不符，停止並找回可信的配對備份。不得用候選資料自行重建。
4. 若出現 `locked.json.progress.json.next`，保留現場，勿直接刪除或重試。由可信操作者比對正式進度和 `.next`。以 `avals.digest(avals.read_json(路徑))` 比對外部 `progress`，同時核對鎖與序號。另存兩份檔案後，只恢復完全匹配者為正式進度，移開暫存檔，再執行 `status`。兩者都不符就停止。若有 `pending`，依中斷流程查明副作用。
5. 舊鎖沒有外部紀錄，`status.checkpoint` 顯示 `null`。舊版已發生的回退無法追溯。此保護不涵蓋獨立的 `tasks/commit` 狀態檔。若有人能同步改動外部指紋與工作包，或自行換掉可信鎖定編號，仍無法保證歷史完整。請由獨立操作者控制寫入、核准及正式採用。

<a id="release-guard"></a>

### 獨立驗收 AVAls 本身

驗收者使用已審核且位於候選外的 `guard.py`。基準用完整的可信 v3.6 或含相同驗收器的後續版本。兩個目錄不可互相包含。申報檔與輸出放在兩者之外。以下從技能目錄執行，路徑換成實際位置。

```bash
python3 -I -B /trusted/guard.py --baseline /trusted/AVAls --candidate /work/AVAls --declared-diff /review/diff.json > /review/result.json
```

- 先核對原版 `audit.py` 指紋、檔案存續、原有驗收與範例檔案及差異申報。移除檔案、變更既有測試及驗收程式等需另案審核。
- 在暫存原版中只替換 `avals.py` 和 `learning.py`，實測四項能力，再執行原版測試，核對實跑 ID、跳過數與最低 139 項。另對候選完整執行 `python3 -B -m unittest discover -s scripts`，確認新增測試。若引擎新增依賴，需獨立審核驗收流程後才納入。
- 成功退出碼 0 且 `decision=pass`，其他結果一律暫停。`audit` 和 `regression` 保存命令、退出碼、原始輸出，若執行中斷則證據不完整。它只檢查列入的能力，不會自動在 GitHub 上執行或強制權限。執行不可信程式需另行隔離。

## 多步驟任務

在契約內加入以下兩個欄位。依賴其他步驟的驗收任務可以當里程碑。獨立且不影響本次交付的任務可以留待後續。

```json
{
  "plan": {"整理": [], "報告": ["整理"], "附錄": []},
  "required_tasks": ["報告"]
}
```

狀態檔放在候選外。證據及依據檔案放在候選內，填入實際 SHA-256。下例是欄位示意，佔位文字無法通過驗收。

```json
{
  "tasks": [
    {"id": "整理", "deps": [], "state": "accepted",
     "based_on": {"raw.csv": "實際輸入雜湊"},
     "evidence": {"clean.csv": "整理成果雜湊"}},
    {"id": "報告", "deps": ["整理"], "state": "pending"},
    {"id": "附錄", "deps": [], "state": "pending"}
  ]
}
```

1. 執行 `tasks state.json --root new` 取得狀態編號、`ready`、`next` 及 `inputs`。`next` 按拓撲次序提供一個可開始項目，仍需檢查實際權限、成本與優先級。
2. 施工前讀取 `inputs` 中的上游檔案，固定當時的 `proof`。將直接讀取的輸入與必要依據記在 `based_on`，成品或驗收檔記在 `evidence`。外部工具或設定改變會影響結果時，應把版本資訊保存成可核對的檔案。
3. 實際完成並驗收後，在下游任務填入 `"upstream": {"整理": "本次實際用到的 proof"}`，再標為 `accepted`。上游證據改變時，相關後代持續失效，直到重驗。不可只替換編號。程式提供資料來源並核對版本，實際傳值及語意正確性由任務執行器驗證。
4. 以 `commit` 和上一個狀態編號保存，第一次用 `new`。可傳入 `--reads`，格式為相對檔名對應雜湊，避免施工期間輸入已變更。狀態可保存部分進度，成功寫入不表示所有任務已驗收。
5. `pending`、`running`、`review`、`accepted`、`blocked` 為允許的狀態。過期項由程式推導，沒有強制重試。發現 `running` 中斷時先查副作用，再決定是否重做。

## 常用命令

```bash
python3 scripts/avals.py lock contract.json --baseline old --out locked.json
python3 scripts/avals.py tasks state.json --root new
python3 scripts/avals.py commit state.json --new next.json --expected "$STATE" --root new --reads reads.json
python3 scripts/avals.py check locked.json --expect-lock "$ID" --baseline old --candidate new --state state.json --strategy local-fix
python3 scripts/avals.py status locked.json --expect-lock "$ID" --candidate new --state state.json
python3 scripts/avals.py adopt locked.json --expect-lock "$ID" --candidate new --expected "$CURRENT" --state state.json
```

`ID` 取自獨立保存的鎖定編號，`STATE` 取自讀取任務時的 `state`，`CURRENT` 取自 `status` 的 `current`。單步工作省略狀態選項及任務命令。`check` 可加 `--approvals approval.json` 或另存一份 `--report result.json`，既有報告不覆蓋。

每輪正常完成的裁決會寫入鎖定檔旁的進度與獨立報告。前置條件錯誤、鎖定衝突或中斷時，先讀 `status` 查明最後成功寫入的輪次。若進度遺失，從可信備份恢復，不可清空重來。多機協作要共用同一個寫入入口。本地檔案鎖不會同步多台裝置。

`adopt` 只接受最後一輪通過或成功重驗的最佳候選，會核對實體檔案、報告與當時的任務狀態。實際採用權限、執行環境、付費和發布由宿主掌握。

## 選用策略學習

[可執行的契約](../../examples/learning/contract.json) 在 schema 5 加上 `learning` 物件。既有契約未啟用時，`advise` 和 `step` 會阻塞。自動試作適用於單步、無人工驗收、具數字目標的工作。

- `strategies` 列出允許的方法，各有唯一的 `id`、不重複的 `cmd`、`files` 和選填的 `timeout`。命令以 `{python}` 和相對路徑的本地 .py 檔開始。腳本必須列在該方法的 files，連同實際依賴一起保護。請審核每個腳本、參數、外部操作和判分依據。檔名與雜湊無法限制腳本行為。
- `max_steps` 是正整數，限制本次鎖定可執行的試作次數。拒絕、無收益、啟動後的阻塞和已登記中斷也佔用次數。讀取建議及一般 check 不計入。此上限無法控管外部費用、Token 或總耗時。
- `until` 對每個 goal 指標設定數字停止值，方向沿用 better。若希望分輪改善，把最終值放在 until。指標內的 target 是每輪硬門檻，未達就拒絕。基準已達停止值時 step 會在試作前停止。初次 advise 僅讀歷史，尚未量測原始資料。

```bash
python3 scripts/avals.py advise locked.json --expect-lock "$ID"
python3 scripts/avals.py step locked.json --expect-lock "$ID" --baseline old --source "$BEST_DIR" --out "$NEW_DIR"
```

首次 BEST_DIR 指向原始目錄。後續每次核對 advise 的 source，使用相符的最佳實體副本。NEW_DIR 必須尚未存在，上層已存在，位於所有來源及報告目錄之外。step 預設一次嘗試一個方法，依一般四種裁決回傳。新副本可能未通過驗收。只有 accept_candidate 能變更最佳候選，採用仍需另行決定。

### 換環境後的失敗紀錄

若引擎或環境更動，舊觀察不參與排序。首選或對照方法在舊環境曾明確遭拒，且新環境還沒有該方法的有效結果，`advise.retry_review.failures` 會列出各自最近一次失敗原因和報告檔名。只有對照方法在列時，單次首選可照常執行。

本輪要重試列出的方法時，先讀原報告，確認原因已處理且擁有者同意，再於 `step` 加上 `--reviewed-retry 本輪的retry_review.id`。未提供相符編號會在扣額度前停止。編號綁定進度、環境及當前選項，無法證明操作者身分。若不重試，仍可手工提交其他候選用 `check` 驗收。

### 推薦依據

1. 每次重新核對報告、指紋和比較順序。只有 step 實跑的策略才用來推薦。普通 check 填寫的策略名稱無法增加試作勝次。
2. 比照鎖定編號、Python 版本及路徑、平台與架構、驗收及策略選擇程式、env_allow 指定的環境變數。其他環境的紀錄列入 excluded_steps，消耗的次數仍保留。外部相依套件、系統服務和資料來源若有變動，須額外驗證，這些條件不會全部自動偵測。
3. 相同來源已確定失敗或無收益的方法不重試。受阻、執行異常、驗收同時有失敗與未知項目時，暫不判定方法無效。不同候選在同一方法連續出現相同拒絕原因達 max_same_failures，暫停推薦該方法。
4. 優先考慮最近一次有收益的方法，再考慮未試過及輸入改變後可重試的方法。同級按成功比例排序，平手依契約順序。耗時只供參考，不直接左右裁決。
5. 當同一來源曾沿用上次成功方法卻失敗或無收益，而且改用另一方法確實改善，記為 switch_won。最近最多三次可追溯的轉換中，至少兩次 switch_won 且無 reuse_won，則本輪優先考慮其他可用方法。缺對照時記 unknown。這是可測試的預設規則，尚未證實為最佳門檻。

### 效益與中斷

metrics 記錄最近獲接受候選與當輪原始值的差，正負要配合方向判讀。benefit 僅統計同範圍且已寫入報告的試作，seconds 包含試作前的基準量測、策略與驗收執行時間，不含等待人工、讀取歷史、寫入報告及未完成的中斷。seconds_per_win 為總秒數除以成功次數。沒有成功紀錄時為 null。

stop 出現 target_reached、step_limit、exhausted 或 interrupted 時不繼續施工。遇到 interrupted，先看 status 的 pending，核對輸出目錄、檔案及外部副作用。查明結果並確定可以恢復後，由操作者執行下列命令。這只保留註記並解除中斷，不會採用成品或退還次數。

```bash
python3 scripts/avals.py resolve locked.json --expect-lock "$ID" --pending "$PENDING_ID" --note "$VERIFIED_RESULT"
```

策略退出異常或逾時會回傳 blocked。即使沒有 pending，也須先查原因與副作用再決定是否繼續。策略與驗收輸出可能含私人資料，報告請另外保管。

### 限定參數範圍

[批量範例](../../examples/tuning/contract.json) 在 `learning` 加入兩個選填欄位。

- `ranges` 用策略 ID 對應 `{"min":1,"max":5,"step":1}`。三者均為整數，絕對值至多 2147483647。步長為正、上下限包含在內且必須剛好走到上限，每組最多 32 個值。腳本後要有一個獨立的 `"{value}"` 引數。只替換該引數，其他參數與依賴保持鎖定。展開後的 ID 如 `batch@3`，名稱與命令都不得重複。
- `inputs` 是本次必須保持原樣、但在另一專案可換資料的檔案相對路徑清單，例如 `["jobs.json"]`。逐檔鎖定，不填目錄、樣式、程式或判分依據。不可與 `protected` 或命令的 `files` 重疊。其他可修改資料仍由各專案自己的基準和驗收器判斷。

範圍預設按數值由大到小展開。同一來源最近一次明確拒絕後，在該組未試過且較小的值中優先取中間值，偶數取較大者。`selection=lower_midpoint` 代表調整順序的依據。較大的未試值仍保留，適用於效果沒有隨數值單向變化的情況。每個實際試作仍佔一次預算。搜尋順序是啟發式規則，適合先試較大值的任務。

### 蒸餾與跨專案首輪建議

1. 在來源專案執行 `distill`，指定原始目錄與尚不存在的輸出檔。先核對鎖、基準、進度、報告指紋及版本順序，保留同環境 `step` 明確裁決的次數。一般 `check`、執行受阻、結果不明與環境已改變的紀錄不列入。沒有有效紀錄或中斷未查清時停止。
2. 獨立保存輸出中的 `sha256`。摘要含格式、來源鎖編號、相容條件指紋、報告指紋清單的摘要及依策略指紋彙總的次數。無原始資料、腳本、路徑與日誌。指紋可核對檔案完整性，無法獨立證明提供者誠實或資料已匿名。只接受可信來源，原報告留在來源專案備查。
3. 新專案鎖定自己的原始資料。使用同一份契約，包含目標、預算與策略順序。核對保護檔、策略、判分依賴與執行環境指紋。`inputs` 內容、一般可編輯資料、基準編號及本次工作編號不納入相容條件。鎖定編號必須不同。外部套件與未宣告依賴仍需另外核對。
4. 將 `--experience` 和 `--expect-experience` 同時傳給 `advise` 或 `step`。只看建議不會保留設定，試作需要再帶同一對參數。格式、來源或指紋不合就停止，不扣試作次數。指定不相容摘要時先查原因，若決定只用本地紀錄，省略兩個參數即可。
5. 僅當尚無任何驗收、試作或中斷紀錄時，按 `(成功次數 + 1) / (有效次數 + 2)` 由高到低排序。未試過為 1/2，同分維持原順序。這是排序分數，無法預測新專案的實際成功率。`external_counts` 與本地統計分開。`experience.applied` 表示是否套用排序，`policy.without_experience` 列原本的首選。實際試作會在 `trial.experience_sha256` 留下來源指紋。
6. 後續只依本地證據選擇。外部經驗不會帶入最佳成品、目標達成、採用紀錄、停用策略或預算。再次蒸餾只統計本地實測，避免同一份經驗被反覆累加。

```bash
python3 scripts/avals.py distill source.json --expect-lock "$SOURCE_ID" --baseline old --out experience.json
python3 scripts/avals.py advise other.json --expect-lock "$OTHER_ID" --experience experience.json --expect-experience "$HASH"
python3 scripts/avals.py step other.json --expect-lock "$OTHER_ID" --experience experience.json --expect-experience "$HASH" --baseline other-old --source other-old --out other-trial
```

### 同一來源的兩個方法

`advise` 自動列出 `alternative`。有可信外部經驗改變首選時，選未匯入經驗的本地首選做對照，稱為 `transfer`。其他情況依契約展開順序，挑一個與首選不同且在本環境未試、未受阻的方法，稱為 `explore`。已停止、額度少於兩次或沒有替代方法時，欄位為 `null`。不修改原鎖，不放寬上限。

沿用上方兩個專案的設定，在新專案第一次試作時，以下方命令取代普通 `step`。做本地探索時省略經驗檔與指紋參數。對照只在此次呼叫生效。

```bash
python3 scripts/avals.py step other.json --expect-lock "$OTHER_ID" --experience experience.json --expect-experience "$HASH" --baseline other-old --source other-old --out other-trial --compare
```

- **次數**　第一組和第二組分別在開始前登記額度。第一組受阻或證據不完整就停，只扣一次。第一組通過、拒絕或無收益都可繼續第二組。兩組屬於一次事先指定的對照，兩組完成才判斷是否達標。不可在已達標後加試。
- **選擇**　兩組都通過時，按每個目標與保護指標的 `better` 判斷。所有指標都不差且至少一個目標超過或等於 `min_gain` 的差距才判為 `dominance`。只有一組通過則選該組。相同、差距太小或各有優劣時保留首選。耗時不參與品質裁決，除非已納入契約指標。
- **停止**　兩組都未過不輸出副本，有明確拒絕時回傳 `reject`，兩者都無進步則為 `no_gain`。遇到執行受阻、證據不完整或可比的原始基準與歷史最佳量測不一致，回傳 `blocked`，不提升任何候選。遇到中斷查核 `pending.slots`，完成 `resolve` 仍保留已登記次數。
- **輸出**　只有入選的合格副本寫至 `--out`。`comparison.arms` 依執行次序列出策略、原始裁決、指紋、指標、原因與秒數。`selected` 是入選策略，`reason` 記錄依據。頂層 `seconds` 對應最後登記的單一方法，兩組與共用前置量測合計見 `comparison.measured_seconds`。不含等候、讀取歷史、報告落盤、最終複製和未完成的中斷等成本。
- **經驗效應**　只在 `transfer` 下依結果標示 `positive`、`negative` 或 `tie`。無法分出優劣、執行失敗或本地探索時為 `unknown`。此欄只描述這一對方法的品質及通過狀況，不推估整個專案的成本或長期效益。
- **交接**　兩份驗收報告都要保留。兩組結果一併更新進度，入選候選最後登記。通過但未被選用的組別在內部記為 `not_selected`，會占用次數並避免對相同來源再試。蒸餾時略過，不計入成功或拒絕。`advise.last_comparison` 顯示同環境最近一組對照，`benefit.outcomes` 與 `benefit.comparisons` 彙整實測。每次重新推薦、蒸餾或登記採用時都會核對學習契約的歷史報告。

<a id="review362"></a>

## v3.6.2 候選版驗收與交接

### 一般任務

沿用原本的鎖、最佳副本和分開保存的進度核對檔。讀取 `advise` 後依下列欄位決定。

- `retry_alternative` 只在首選曾於不同環境被拒、尚可對照且另有未試又未列入重試審查的方法時提供。將原本的 `step` 加上 `--use-alternative` 即可只用一次額度，報告的 `avoided_retry` 留下原失敗來源。這不會消除舊失敗或核准重試。僅剩一次時不提供此捷徑。
- `exploration` 為空表示本輪不合條件。只有同環境、同一首選連續獲採為最佳候選，且每次都有相同的未試備選及足夠對照額度，才累計不同來源數 `deferred_sources`。兩個來源起 `suggest_compare` 提醒可用 `--compare`，總共預留兩次。舊報告缺欄位、中斷連續獲選的試作、已做對照都不補算。此數值無法證明其他方法更好或判斷施工者動機。

### 版本維護者

驗收器本身須先由擁有者審核並另存唯讀副本。兩端固定同一份 [review.py](../scripts/review.py)，不要從待測分支即時載入。基準使用 v3.6.1 的 `b538507d28fbad1f871d9052fd7a3d41e84500a6`。兩個乾淨目錄各自獨立，不含快取、捷徑或可執行檔。只忽略根目錄的 `.git` 資料夾。申報與輸出均放在目錄外。

1. 在無金鑰、無敏感檔案的可拋棄環境執行。先用原版 guard 核對申報、四項能力與至少 161 項原測試。另跑候選全套測試，保存兩份原始輸出。

```bash
python3 -I -B /trusted/review.py evaluate --baseline /review/v361 --candidate /review/v362 --declared-diff /review/diff.json > /review/report.json
python3 -B -m unittest discover -s /review/v362/ai-self-evolution/scripts -v
```

2. 單看 `review.py` 的退出碼。`2` 表示阻擋，`3` 表示檢測通過、待人審核。中止、檔案缺失或其他錯誤都不得放行。先看 `performance.regressions`，再讀 `runs` 原始輸出。舊範例檢查容量、原始輸入、完成條件與成品批數。三種策略各跑四組，逐案比較批數、試作數、拒絕數，任一增加就攔下待查。訓練另比。`completed_with_rejections` 指曾遭拒仍達標的案例數，拒絕減少時此數也會下降。中途失敗無完整分母時不提供成功率。另用真實舊鎖驗證換版後仍能保留拒絕、阻擋未確認重試並用備選完成。時間只列觀察值。

3. 擁有者獨立核對報告來源、全套測試與版本指紋。驗簽端在 `/trusted/allowed_signers` 放一行 `avals-owner`、空格及擁有者的 OpenSSH 公鑰。施工者不能修改該檔、驗收器或啟動命令。擁有者同意後才在獨立可信設備簽署原始報告。私鑰不進專案、不交 AI、不進測試環境。

```bash
ssh-keygen -Y sign -f /private/owner_key -n avals-release-v1 /review/report.json
python3 -I -B /trusted/review.py verify --baseline /review/v361 --candidate /review/v362 --report /review/report.json --signature /review/report.json.sig
```

4. 只有驗簽端 `approved` 且退出碼 `0` 才代表這份報告與兩棵目錄通過簽核。驗簽只讀檔並呼叫 `/usr/bin/ssh-keygen`，不執行候選。簽章綁定報告原文、版本內容和驗收器指紋，不含分支名稱、有效期或撤銷清單。發布前核對仍是同一版。舊版與候選同帳號可改寫可信端時，此隔離無效。

這是離線流程，不會自動限制 `adopt` 或 GitHub 推送。未設定強制檢查的主線仍需另外管理。簽章只能證明誰簽了該份報告，不能代替可信的執行環境。[OpenSSH 指令說明](https://man.openbsd.org/ssh-keygen) · [GitHub 分支保護](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-protected-branches/about-protected-branches)

<a id="auto37"></a>

## v3.7 依進度選擇試作方式

原有 schema 5、`step`、`--compare` 和 `--use-alternative` 繼續適用。程式指紋改變時，舊試作照計額度，失敗仍須審查。新環境不沿用舊速度。跨專案摘要只用於原有首次排序。

從倉庫根目錄執行。先填入已核對的鎖檔、鎖定編號、原版與最佳副本路徑。`OUT` 要用新的目錄名稱。

```bash
python3 -B ai-self-evolution/scripts/avals.py advise "$LOCK" --expect-lock "$ID"
python3 -B ai-self-evolution/scripts/avals.py step "$LOCK" --expect-lock "$ID" --baseline "$BASE" --source "$BEST" --out "$OUT" --auto
```

第二行只在已同意本輪最多消耗兩次且接受部分成果風險時執行。勿同時傳入 `--compare`、`--use-alternative` 或 `--reviewed-retry`。每次都依當前紀錄重算。`auto.action` 可為 `single`、`compare`、`review` 或 `stop`。`slots` 是本輪最多需要的試作次數，實際消耗查 `used` 差額。`step --auto` 會把預測和理由留在報告。

### 判斷規則

1. 原停止與重試審查優先。只在單一目標、至少剩兩次、同一鎖尚無對照紀錄或已登記的中斷、最近兩次同一方法連續改善不同來源，且同一合格備選兩次都未試時估算。前後成品、指標與最佳來源必須連續。其餘沿用單試或停止。
2. `auto.evidence` 只讀同一執行條件、已核對的試作原始報告。按不同輸入由新到舊給 4、4、2、2、1、1 的權重，超出六個的仍保留原始紀錄。對照同一來源同權。採為候選算成功，拒絕和無改善計入分母。阻塞、證據未定及對照通過卻未獲選都不計。加權勝率是觀察值，沒有統計信賴區間。此衰減僅適用自動對照，原排序及拒絕保護不變。
3. `forecast` 將最近兩次改善量按舊 1、新 2 加權平均，再乘加權勝率，得到每次預估改善量。剩餘差距除以該值向上取整為 `estimated_trials`。第二個估算 `guarded_trials` 以「兩次中較慢的速度」與「較快的速度乘勝率」取較大者換算。任一估算仍能在剩餘次數內完成就沿用單試。兩者都超額才對照。
4. 兩次對照從同一份副本出發，最多只推進一輪。`required_gain_per_selected_step` 是剩餘差距除以剩餘次數減一後的值。`challenger_gain` 為 `null`，表示未試過的備選收益未知。只估算試作次數，不換算成金額、時間或 Token。
5. 一個鎖最多自動發起一次對照。先前有手動對照或已登記中斷也不自動加試。對照沿用成品、保護項與逐指標裁決。兩種方法都不合格時維持舊成果，不會自動採用或發布。

### 版本驗收

沿用上節的外部簽核程序。本次基準改為完整 v3.6.2 `861e8f12a3d380ffeffcc9622a7bc6fa415b20d0`。外部驗收者核對 `runs.guard.stdout` 中實跑的 178 項原版測試，另跑全套新版測試與[四組自動決策對照](../../benchmarks/auto.py)。外部驗收器保留原有最低數量門檻，新增對照與全套測試須另行審閱。自動決策的風險案例未獲接受前，不設為預設。

<a id="prior38"></a>

## v3.8 舊對照與預估修正

### 何時使用

接續原工作只用原鎖。以下選項用於**另經授權的獨立重跑**，例如相同輸入、相同工具的一次重現實驗。先由可信端取得舊鎖、相鄰的進度與報告資料夾、外部核對檔，並從獨立紀錄取得舊鎖編號。兩個鎖的外部核對檔須能在同一個 `AVALS_LEDGER_DIR` 讀取。舊鎖與施工目錄分開保存。切勿讓施工者同時管理核對檔。

在上節變數之外，將 `PRIOR` 設為舊鎖檔路徑，`PRIOR_ID` 設為獨立保存的舊編號。第一行只預覽。僅當本輪已授權自動對照且裁決允許時才執行第二行。

```bash
python3 -B ai-self-evolution/scripts/avals.py advise "$LOCK" --expect-lock "$ID" --prior-lock "$PRIOR" --expect-prior "$PRIOR_ID"
python3 -B ai-self-evolution/scripts/avals.py step "$LOCK" --expect-lock "$ID" --baseline "$BASE" --source "$BEST" --out "$OUT" --auto --prior-lock "$PRIOR" --expect-prior "$PRIOR_ID"
```

- 兩個參數須成對提供。自我引用、舊鎖缺外部核對、編號錯、紀錄損壞或有中斷時，在預扣額度前停止。外部檔案若能連同報告一起被改寫，這項核對無法保證真實性。
- 只考慮基準、契約和對照來源指紋相同的工作。舊試作須均符合當前執行指紋，包括引擎、Python、平台及契約指定環境變數。僅用一組完整自動對照，兩個方法順序也要相同。舊版引擎、手動對照、資料改變、無可比來源或多組對照會得到 `auto.prior.status=not_applicable`，依本輪原規則決策。指紋未涵蓋所有外部依賴。
- 只有本輪原先判為 `compare` 才能縮成單試。舊備選被拒為 `rejected`，平手、無實質增益或落敗為 `no_benefit`。主方法須已通過。兩者有取捨時不套用。舊備選明確勝出為 `recheck_winner`，仍須重測。
- 真正執行縮減才會留下舊進度指紋、報告指紋與對照編號。此鎖相同環境、同一對方法的自動探索機會視為已放棄，避免下一輪補扣。這項決定不會傳到下一個鎖。另行授權的手動對照仍依原門檻執行。

### 預估如何修正

沿用 v3.7 的速度和勝率，記為 `base_gain`。在目前執行條件最近六個不同來源中，最多取三次同方法、同目標、留有基礎預估的自動單試。以實際保留的進度減去當時的基礎預估，取平均得到 `mean_error`。被拒與無改善算零進度，排除對照、未定、阻塞與缺測。樣本數見 `samples`。無樣本時誤差為空，不修正。

至少兩筆誤差同向，且取樣內沒有零值或反向誤差才啟用修正。其餘保留原估值。修正量限制在原估值的正負一半，得到 `gain_per_trial` 後重算 `estimated_trials`。第二道 `guarded_trials` 仍沿用未校正的速度。六個來源、三筆與一半都是設計值。尚無證據顯示能普遍降低預測誤差。

### 候選驗收

固定 v3.7 基準 `8abca82ba17fd5051c04cfe8ba6ee03283f35d91`，沿用外部驗收程序，逐一比對原有 193 項測試。另跑全套候選測試與[獨立重跑範例](../../benchmarks/calibration.py)。從兩個乾淨目錄的上一層執行，將路徑替換為實際名稱。

```bash
python3 -I -B final38/benchmarks/calibration.py --baseline final37 --candidate final38
```

比較首次與重跑的已用次數、剩餘重複筆數、成員集合與原檔。未經外部簽核及擁有者採用，維持候選。

<a id="native"></a>

## AI 運行效益與行政負擔

從[完整範例](../../examples/native/contract.json)開始。每個鍵引用一項已鎖定的 `metrics`。給量尺、單位及顯著變化門檻，不能填分數。選填的 `repair` 只能引用已授權的試作方法。無自動策略的手動任務省略此欄。

```json
{
  "ai_native": {
    "transfers": {"axis": "handoffs", "major": 3, "unit": "次", "repair": "direct"}
  }
}
```

- 數值越低越好的負擔用 `better: lower`。可用 tokens、tool_calls、time、resources、rework、context、human_effort、handoffs、duplicate_reports、rereads、redundant_confirmations。
- 數值越高越好的效益用 `better: higher`。可用 correctness、completion、autonomy、execution、stability、recovery、reuse、generality。
- 每項量測須為有限非負數。相對已保存最佳值與原始基準中較佳的一方，改善為正、退步為負。差距達 `major` 算兩分，未達算一分，完全相同為 0。門檻按專案先訂，範例數字只用於示範。無有效量測給 null，阻塞相關裁決。未執行的檢查也不給分。
- `check`、`step` 的 `effects` 附原值、最佳值、新值、方向化差值、分數、單位及建議。報告的 `metrics` 留下對應指令輸出。負分直接拒絕，優先於一般的 `max_loss`。全零無收益。至少一項正分且原有驗收和改善門檻都過才保留。必要安全措施用獨立測試保護，不把必要核准算成多餘確認。
- `advise` 對同一環境和最佳起點的已核對試作拒絕報告排列 `repair_queue`。−2 排在 −1 前面，僅提早試未嘗試且未阻塞的指定方法。原排序記在 `policy.native_repair.previous_choice`。不重開已耗盡的額度，不自動核准重試。手動 `check` 不產生自動試作履歷。
- 計數依專案提供的可信量測器。請量實際執行的資料流，先用必要檢查及純轉交的反例驗證。此例的 run.py 解讀限定的 route.json 指令並記錄實際轉送、複製次數。無法從任意自然語言自動判讀分工價值。未設定的維度不計分。

在倉庫根目錄重跑流程範例與 v3.1 治理測試。測試使用拋棄式副本。

```bash
export AVALS_LEDGER_DIR="$(mktemp -d)"
for suite in native gate governance regression; do
  python3 -B -m unittest discover -s ai-self-evolution/scripts -p "test_${suite}.py" -v || exit 1
done
```

### v3.1 治理相容入口

舊專案在技能目錄執行 `python3 -B scripts/governance.py STATE.json LOCKED.json`。使用外部保管的 schema 3 [契約](contract.example.json)與[狀態](state.example.json)，示例故意阻塞。依[原規格](governance.md)核對十項核心、預算、里程碑、任務依賴及效益證據引用。這個工具不會查證原始檔內容。保留原件，不能將舊分數直接匯入新歷史。新舊格式各自執行，沒有自動轉檔。舊治理未通過時，暫停相關升級。任一工具通過都沒有部署權。
