# AVAls｜把人寫的流程，改成適合 AI 執行的工作方式

**流程跑得通，還要看 AI 花了多少力氣。** AVAls 用同一份任務比較改動前後。讓 AI 能直接重用成果、少重讀、少返工的改動加分。只多轉交、重填表格或重複確認的改動扣分。必要授權、驗收和原始成果必須保住。

**v3.9 復原候選** · [AI 操作說明](ai-self-evolution/SKILL.md) · [實測設定](ai-self-evolution/references/format.md#native) · [跨對話交接](#handoff) · [下載候選 ZIP](https://github.com/upqq21477-star/AVAls/archive/refs/heads/review/avals-v3.9.zip) · [下期預告](#next-preview)

## 同樣算對，哪個流程值得留下？

[可重跑的示範](examples/native/contract.json)從「計算、轉交一次、抄一份報告、驗算、授權、交付」開始。兩個候選的算式與交付條件都相同。

| 候選流程 | 純轉交 | 重抄報告 | 裁決 |
|---|---|---|---|
| 分給四個窗口原樣轉送 | 1 → 4（−2） | 1 → 0（+2） | 拒絕，負分不能抵銷 |
| 直接將結果送驗 | 1 → 0（+1） | 1 → 0（+2） | 保留候選 |
| 連授權也省掉 | 1 → 0（+1） | 1 → 0（+2） | 拒絕，未授權也能交付 |

第一次退回後，AVAls 將已獲准的直送策略排到前面。它依鎖定的操作紀錄評分，無法光靠部門名稱判斷工作有沒有用。**改善 Skill、框架或作業流程時，先設定 `ai_native`。** 舊任務沒有這項設定時，不能宣稱已檢查行政負擔。

<details>
<summary>查看 v3.1 恢復的四項檢查及加減分標準</summary>

| 分級 | 對同一任務的影響 | 處理 |
|---|---|---|
| +2 | 明顯改善 | 保留並強化 |
| +1 | 局部改善 | 保留或優化 |
| 0 | 沒有變化 | 核對必要性 |
| −1 | 額外負擔 | 簡化或替換 |
| −2 | 明顯拖累 | 優先替換，移除須獲准 |
| 未知 | 缺乏可用對照 | 補測，不能當成 0 |

分數只衡量這個改動。正負兩分的門檻按用途事先鎖定。這個範例將多三次純轉交記為 −2，少重抄一份記為 +2。先處理交付阻塞，再依負分選擇可用的修正方法。若只記分、沒有指定可用的修正策略，系統仍按原序試作。

每輪以同一份狀態回答四個問題。

1. **AI 效益**　與最佳版本相比，哪一步讓 AI 更能自行完成任務，哪一步只多做了事？
2. **整體進度**　哪些里程碑有驗收證據，哪些仍在等資料？
3. **動態任務樹**　哪個輸入變了，哪些下游要重算，哪些結果仍可沿用？
4. **核心偏移**　目標、授權、成本與驗收都沒變時，架構有沒有變得更難執行？

[十項核心檢查與舊狀態格式](ai-self-evolution/references/governance.md) · [如何重跑](ai-self-evolution/references/format.md#native)

</details>

**AVAls 是一套讓 AI 反覆改善程式、資料和文章的技能。** 你提供作品、想改善的地方和不能改壞的部分。AI 在副本上試做，用同一套標準比較前後，留下有效版本，也記下哪些做法失敗了。

在名單去重範例中，第一種方法誤刪一位成員，AVAls 拒絕這版。換方法後，重複列從 **2 → 1 → 0**，三位成員都還在。[看這個範例](examples/learning/contract.json)

**v3.8 能記住哪次比較白費了。** 同一份名單上，若上次試過的備選方法只打成平手，或誤刪了成員，這次可以把試作機會留給原方法。在兩組重跑範例中，五次額度結束時各少留一筆重複資料。第一次遇到仍有試錯成本。[看前後對照](docs/changes.md#repeat-results)

**換版本，失敗紀錄跟著走。** 舊方法曾遭拒，接手的 AI 可以改試已核准的備選方法。連續兩次有機會對照卻沒試，系統會提醒。維護者可逐案檢查退步，再由擁有者獨立簽核。[查看驗收方式](ai-self-evolution/references/format.md#review362)

**進度與檔案保護。** 新任務把最新進度另存一份指紋，工作包被換回舊版就暫停。候選少了上一個最佳版本的檔案，未經核准就退回。[設定與限制](ai-self-evolution/references/format.md#checkpoint)

## 把這段貼給 AI

把括號換成你的需求，附上檔案或 AI 有權讀取的專案網址。用手機也能開始。

```text
請用 https://github.com/upqq21477-star/AVAls/tree/review/avals-v3.9
先讀 README 和 ai-self-evolution/SKILL.md。

我要改善〔作品或流程〕，問題是〔目前的錯誤〕。
必須保留〔已有效的部分〕，做到〔驗收條件〕就停。

改善流程時，保留必要控管，量測多餘轉交、重讀或返工。逐項列出加減分與下一步。
舊任務先核對進度，缺紀錄就停下查明。新任務先重現問題，
列出驗收方法和一個必須被拒絕的反例，等我確認再鎖定。
只改副本。逐檔申報增刪與修改，改名列出對照。回報測試證據、保留版本和下一步。
沒有實跑就標未驗證。不付費、不刪原件、不代我採用或發布。
```

**AI 接手入口**　收到此網址後，先讀[技能入口](ai-self-evolution/SKILL.md)。如果已有任務，依下表選路徑。若沒有任務，只問「想改善哪份作品？怎樣算改好了？」不要直接改動這個倉庫。

| 目前情況 | AI 第一步 |
|---|---|
| 使用者只要審核 | 列出問題、證據及最小修正，保持原檔不動 |
| 第一次改善 | 讀[驗收設定](ai-self-evolution/references/format.md)，把每個要求對應到檢查。反例能被攔下、擁有者確認後，才用 `lock` 固定標準 |
| 接手舊工作 | 用原編號執行 `status`，核對檔案與上輪結果，依[交接清單](#handoff)續做 |
| 讀不到 GitHub 或無法執行 | 讀不到就請對方提供 ZIP 或貼上操作說明。無法執行時只做審查，標明尚未驗證的項目 |

## 怎麼拿來改自己的東西

**先說清楚什麼不能退步。** 以「修好結帳金額」為例，只測折扣超額時有沒有歸零，會讓「所有訂單一律收 0 元」也通過。補上兩筆正常訂單，就能抓到這個錯誤。

| 你可以直接這樣交代 | 驗收時看什麼 |
|---|---|
| [修程式](examples/code/contract.json) · 10 元折 50 元要收 0 元，其他訂單照舊 | [原有測試](examples/code/old/tests/test_price.py)中，10 加 20 仍收 30，折 5 元仍收 25 |
| [整理資料](examples/data/contract.json) · 去掉完全重複的列，保留空白電話 | 比對姓名、電話和所有不同的資料列。即使人數相同，換掉一個人也不能過 |
| [改寫公告](examples/article/contract.json) · 讓住戶一眼找到停水日期和時間 | 程式先查欄位，再由人核對時間是否正確、語意是否清楚。未核准就暫停 |
| [改善 AI 流程](examples/tuning/contract.json) · 試幾種分批方式，減少批次但不能超量 | 同一批輸入，分開記錄批次、超量與試作次數，確認新方法是否值得沿用 |

AI 把要求寫入專案自己的 `contract.json`，保留原件，另做一份候選，再用 `check` 比較。若需多步協作，用 `tasks` 找出能先做的任務，完成後用 `commit` 記錄狀態。每輪只重做受影響的部分。

**想讓 AI 自己換方法？** 對能自動評分的單步工作，先核准可用腳本、參數範圍、停止條件和最多次數。啟用 `learning` 後，`advise` 會根據成敗紀錄推薦方法，`step` 每次試一個。已授權且剩餘至少兩次、有替代方法時，可用 `step --compare` 做同條件對照。

這裡的「學習」靠保存的試作紀錄。AVAls 不改模型權重，不會在背景自行運行。AI 需要能讀取專案並執行 Python 才能實測。

<a id="handoff"></a>

## 換 AI 或換對話，怎麼交接

**網址帶走做法，交接包帶走進度。** 若接手的 AI 有權讀取同一個工作區，直接提供路徑即可。換環境時，把下列資料放在私人交接包中，保留原本的目錄關係。

1. **作品**　原始基準 `baseline`、已採用版 `current`、最佳候選 `best` 的實體檔案與對應路徑。版本指紋無法還原檔案。
2. **驗收紀錄**　保留原始設定 `contract.json` 供查閱，續做時沿用鎖定檔。假設鎖定檔叫 `locked.json`，一起帶走 `locked.json.progress.json` 與已產生的 `locked.json.progress.json.reports/`。由擁有者另外保存鎖定編號，接手時獨立核對。
3. **接手資訊**　技能版本、執行環境、最後裁決、失敗原因、剩餘預算、阻塞與下一步。多步工作附任務狀態、輸入及證據，人工驗收附核准紀錄。測試輸出若含私人資料，勿上傳到公開倉庫。

**另行交接核對檔。** 自 v3.6.1 起，新任務還需要最新的 `<鎖定編號>.json`。請由擁有者從執行環境的 `~/.local/state/avals/` 或自訂的 `AVALS_LEDGER_DIR` 分開保存與移交。用手機換對話前，先確認原執行環境會保留這份檔案。若環境會重置，先取回最新核對檔，勿把它放進工作包。舊鎖的 `status.checkpoint` 為 `null`，需另查最新進度。

**請目前的 AI 整理交接包**

```text
請依 https://github.com/upqq21477-star/AVAls 的 README
交接清單，打包作品、驗收紀錄與接手資訊。
保留相對路徑，只交給我。最新進度核對檔請另外交給我保管。
附一份交接摘要，寫出各版本的路徑、最後裁決及下一個動作。
在新目錄解壓，用原編號和最佳副本執行 status。
若無法測試，列出缺口並標未驗證。不要把密鑰放進包裡。
```

**交給下一個 AI 的題詞**

```text
請用 https://github.com/upqq21477-star/AVAls 接續附件中的工作。
先讀 ai-self-evolution/SKILL.md。沿用原契約與我另給的鎖定編號。
確認已掛載擁有者另存的最新核對檔，舊鎖先人工核實。
用 status 核對目標、現行版、最佳副本、上輪裁決與未完成事項。
若有中斷，先查副作用。若缺必要檔案或版本對不上，列出差異，
暫停受影響的工作，不重新鎖定、不用舊成果覆蓋現行版。
核對通過後，在原授權內從最佳副本繼續，達標就停。
交回實體副本、證據路徑、剩餘次數和下一步。
```

接手時用 `status --candidate` 指向最佳副本，確認 `matches_best` 為 `true`。多步工作另加 `--state`。若 `matches_current` 為 `false`，代表這份副本與已登記的現行版不同，請分開保留。[完整命令](ai-self-evolution/references/format.md)

若只是想把過去的經驗用在**另一個專案**，可用 `distill` 匯出摘要，另行核對指紋與適用條件。新專案只在首次試作參考排序，重新實測，不繼承舊專案的核准或通過結論。

## 何時讓 AI 自行對照

先讀 `advise.auto`。若要求在限額內盡量接近目標，沿用普通 `step`。若優先爭取達標，且接受一次探索落空的代價，可在這一輪用 `step --auto`。系統會重讀紀錄，決定單試或對照。它不會自行啟動下一輪。[判斷規則與命令](ai-self-evolution/references/format.md#auto37)

**有相同任務的對照紀錄時**，可另外提供舊鎖、原始報告與獨立保存的編號。系統會核對條件，跳過已證實無益的自動對照。舊贏家仍要重測。接續同一任務請沿用原鎖，勿重開預算。[使用舊對照與修正預估](ai-self-evolution/references/format.md#prior38)

## 如何讀取裁決

| 裁決 | 退出碼 | 下一步 |
|---|---:|---|
| `accept_candidate` | 0 | 通過已配置的必要檢查，且有新改善。保留最佳副本，另行決定採用 |
| `blocked` | 2 | 依據、權限或執行結果不足。補齊後重驗 |
| `reject` | 3 | 測試失敗、違反保護、指標退步或未達硬門檻。維持先前成果 |
| `no_gain` | 4 | 無新改善或未滿足最小改善要求。停止該路徑 |

比較時區分原始基準 `baseline`、已登記採用版 `current`、最佳候選 `best` 和本輪 `candidate`。各指標依歷史最佳值及允許退步量分別把關，不以總分抵銷缺陷。相同策略對不同候選累積相同拒絕原因達上限，下一次會要求換方法。

## 操作手冊與範例

**想先試用？** 把這句貼給能執行 Python 的 AI。

> 請從 https://github.com/upqq21477-star/AVAls 讀取 README，檢視並在隔離環境跑「實作一」的名單範例。只用範例資料，回報第一輪為何拒絕、後兩輪的重複列數，以及原件有沒有改變。

手動試跑需要 Python 3.9 以上和 Bash。從倉庫根目錄執行下方範例。給 AI 使用時可直接讀取[操作規格](ai-self-evolution/references/format.md)，該文件中的命令從技能目錄開始。

<details>
<summary>分工、範例與第一次執行</summary>

## 哪些工作由誰完成

| 工作 | 負責方式 |
|---|---|
| 找出缺陷、選改善策略、施工 | AI 或操作者先重現問題。選用 learning 時，程式可在已核准的方法中挑選並試作 |
| 鎖定標準 | `lock` 記錄契約、原始目錄、保護檔及判分檔的指紋 |
| 追蹤計畫 | `tasks` 依實際證據列出可沿用、過期、等待和下一個可做的任務 |
| 比較新舊成果 | `check` 在暫存副本執行命令、核對成品、量測指標並保存報告 |
| 續跑與協作 | `status` 讀取進度和版本，`commit` 防止舊狀態覆蓋新狀態 |
| 採用與部署 | 由擁有者決定。`adopt` 只登記已確認採用的版本，不會替換檔案或發布 |

「演化」指可驗證的成果、操作方式和技能修訂。工具不訓練模型，可在授權範圍內產生參數組合，不自行撰寫新演算法。AI 實際少做幾次、節省多少 Token 或提升多少品質，都需要專案內的量測。

## 選擇練習範例

| 範例 | 改善方法 | 防止誤判 |
|---|---|---|
| [程式](examples/code/contract.json) | 折扣超過總價時歸零 | 舊版必須跑出預期錯誤，候選須同時通過舊功能測試 |
| [資料](examples/data/contract.json) | 減少重複列 | 比對完整欄位、所有不同列的集合與人數，禁止同人數換人 |
| [文章](examples/article/contract.json) | 補齊日期與時間 | 先查必要詞，再由人確認內容。未核准時停在 blocked |
| [策略學習](examples/learning/contract.json) | 根據上一次結果換方法 | 保留受保護成員，失敗也計入試作上限 |
| [批量調整](examples/tuning/contract.json) | 產生不同參數，跨專案借用首輪建議 | 換資料就重新量測批次與容量 |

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

</details>

<details>
<summary>實作一｜從名單誤刪到成功去重</summary>

## 讓 AI 從實際錯誤學習

想要逐輪試不同做法時，先讓擁有者確認可執行的腳本、目標、不可破壞的成果和最多次數。預設每次呼叫 `step` 在新副本試一個方法，驗收結果會影響下一次選擇。`advise` 可以先看推薦理由，不施工。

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

</details>

<details>
<summary>實作二｜讓新專案參考過去的經驗</summary>

## 將試作經驗用在另一個專案

**適合有重複工作、資料每次不同的情境。** 先讓 AI 在已核准的範圍內試參數。保留原始證據，另用 `distill` 把成功、拒絕與無收益次數整理成小型 JSON。新專案比對契約、腳本、判分檔與執行環境後，可選擇只在第一次試作參考這份摘要。新資料仍須實測。摘要不能改標準、授權、次數或已採用成果。

[批量調整範例](examples/tuning/contract.json) 要把所有工作分成最多兩批，每批總量最多 12。程式依契約產生每批 1 到 5 件的五種設定，先試 5。超量時，改試較小值中的中間值 3。這個例子能示範經驗何時有幫助，以及何時會降低品質。

| 測試資料 | 實測結果 |
|---|---|
| 六件工作，每件 4 單位 | 首次試 5 件超量，改成 3 件成功，用兩次建立經驗 |
| 六件工作，3、4 單位交錯 | 從頭試需兩次，參考經驗一次通過。兩組成品指紋相同 |
| 四件工作，每件 6 單位 | 參考經驗先試 3 件遭拒，下一次按本地結果改試 2 件成功 |
| 五件工作，每件 2 單位 | 從頭試只需一批，參考經驗用了兩批。兩者都達標 |

**達標不保證最佳。** 若少用一批也很重要，先把要求寫進停止條件。只想比較建議時，讀 `advise` 的 `next` 和 `policy.without_experience`，後者是未使用摘要時的首選，並未實跑。未指定摘要時預設只使用本地紀錄。

### 在倉庫根目錄試一次

以下用 Bash 建立兩個獨立暫存專案。範例從本次產生的輸出取得編號，正式工作須另外保管並核對可信來源提供的編號。

```bash
(
set -eu
TOOL=ai-self-evolution/scripts/avals.py
JOB=examples/tuning
WORK=$(mktemp -d)
avals_demo_field() {
  python3 -c 'import json,sys; print(json.load(sys.stdin)[sys.argv[1]])' "$1"
}
A="$WORK/a.json"
B="$WORK/b.json"
EXP="$WORK/experience.json"
cp -R "$JOB/old" "$WORK/other"
echo '[3,4,3,4,3,4]' > "$WORK/other/jobs.json"

A_ID=$(python3 "$TOOL" lock "$JOB/contract.json" --baseline "$JOB/old" --out "$A" | avals_demo_field lock)
python3 "$TOOL" step "$A" --expect-lock "$A_ID" --baseline "$JOB/old" --source "$JOB/old" --out "$WORK/a5" || test "$?" = 3
python3 "$TOOL" step "$A" --expect-lock "$A_ID" --baseline "$JOB/old" --source "$JOB/old" --out "$WORK/a3"
HASH=$(python3 "$TOOL" distill "$A" --expect-lock "$A_ID" --baseline "$JOB/old" --out "$EXP" | avals_demo_field sha256)

B_ID=$(python3 "$TOOL" lock "$JOB/contract.json" --baseline "$WORK/other" --out "$B" | avals_demo_field lock)
python3 "$TOOL" advise "$B" --expect-lock "$B_ID" --experience "$EXP" --expect-experience "$HASH"
python3 "$TOOL" step "$B" --expect-lock "$B_ID" --baseline "$WORK/other" --source "$WORK/other" --out "$WORK/b3" --experience "$EXP" --expect-experience "$HASH"
python3 "$TOOL" advise "$B" --expect-lock "$B_ID"
)
```

最後應見 `used` 為 1、`stop` 為 `target_reached`、`batches` 從 6 降至 2，`overflow` 維持 0。這是第二個專案的試作次數，建立摘要另花兩次。細節見 [命令與格式](ai-self-evolution/references/format.md) 和 [可重現的對照測試](ai-self-evolution/scripts/test_transfer.py)。

</details>

<details>
<summary>實作三｜比較兩個方法的品質與成本</summary>

## 如何判斷舊經驗有沒有幫助

**預設先試一個方法。** 如果達標後的差距仍影響品質，而且願意用兩次試作換取對照證據，可在該輪指定 `step --compare`。先讀 `advise` 的 `next`、`alternative` 和 `remaining`。沒有第二個可用方法或只剩一次時，對照不會啟動。

| 情況 | 程式會比較什麼 |
|---|---|
| 外部經驗改變首選 | `transfer` 將經驗首選和原本的本地首選各跑一次 |
| 沒有外部經驗或首選相同 | `explore` 將推薦方法和另一個尚未試過、未受阻的方法各跑一次 |
| 已經達標 | 維持停止。若要比較，須在達標前的那一輪啟用 |

兩組從相同的最佳副本開始，獨立跑完契約檢查。若兩者都合格，替代方法需在所有指標上不退步，且至少一個目標達到最小改善幅度，才會取代首選。平手或各有取捨時保留首選。執行受阻或基準量測不一致時，保留原來的最佳成果。採用決定仍由擁有者負責。

**實測反例**　五件工作，每件 2 單位。沿用經驗每批放 3 件，需兩批。本地首選每批放 5 件，一批完成。兩者都符合最多兩批的要求。開啟對照後，`comparison.transfer_effect` 顯示 `negative`，選出 `batch@5`。此輪花了兩次試作。

### 手機交接題詞

```text
沿用原契約與進度，先讀 advise。預設單次試作。
若我已授權對照、剩餘至少兩次且 alternative 有值，才在本輪用 step --compare。
只在副本執行。回報兩組原始裁決、品質、試作次數、量測秒數及最後保留的版本。
受阻先查核。沒有可比證據就寫未知，不替我採用或部署。
```

### 重跑四組對照

在倉庫根目錄執行。此命令使用暫存範例，不讀取你的工作進度。

```bash
python3 -B examples/tuning/benchmark.py
```

[測試程式](examples/tuning/benchmark.py) 分別跑本地、參考經驗和首輪對照三種方式。四組資料中，單用經驗試了 5 次，成品合計 8 批。首輪都做對照試了 9 次，成品合計 7 批。只用本地規則試了 7 次，也是 7 批。建立經驗另用 2 次。詳見 [成本與限制](docs/changes.md) 和 [對照命令](ai-self-evolution/references/format.md)。

</details>

<details>
<summary>維護者｜測試技能本身的四項能力</summary>

## 如何驗證技能自身的改動

本版沿用 v3.6.2 的[版本驗收工具](ai-self-evolution/scripts/review.py)。先在獨立環境執行 `evaluate`，舊測試、逐案對照和跨版接手都通過時仍為 `awaiting_review`。只有可信驗收端執行 `verify` 核准才可交給人決定是否發布。這兩個指令使用[獨立退出碼](ai-self-evolution/references/format.md#review362)，不會變更 GitHub 權限。復原部分另跑[治理和流程反例](ai-self-evolution/references/format.md#native)，保留 v3.1 的 50 項原測試。歷史版本可依 [v3.8 驗收說明](ai-self-evolution/references/format.md#prior38) 核對 193 項原版測試與新增對照。

其中第一關使用[外部驗收程式](ai-self-evolution/scripts/guard.py)。由驗收者從候選目錄外執行已審定的副本，指定可信原版、候選與施工者的差異申報。它會先比對檔案，再用原版測試與四項行為挑戰檢查候選引擎。原始輸出會留在 JSON 報告。缺少證據就暫停，通過也不自動合併。[查看重跑方式](ai-self-evolution/references/format.md#release-guard)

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

</details>

## 使用邊界

工具只能核對已寫入契約的檢查，不理解任意自然語言要求。檔案一致並不能證明內容正確。成本、權限、主觀品質、實際資料是否被下游使用，仍需相應的宿主控制、測試或人工確認。

驗收會執行專案程式，暫存副本無法隔離系統權限。不信任的專案請在可拋棄、無敏感資料的隔離環境執行。鎖定檔、進度和核准紀錄應由獨立可信任的操作者保管。有權改寫整套紀錄的人仍能改變裁決依據。

試作依賴本地腳本，無背景排程，不改模型權重，不自動新增程式或取得執行權。

v3.2 的契約不能直接套用。請依 [遷移步驟](docs/changes.md) 對照舊設定，保留既有成果後重新驗收。

v3.8 可讀取舊進度，舊鎖維持原保護範圍。程式指紋更動後，舊試作仍計入額度，不參與新版排序。若即將重試舊環境曾拒絕的方法，先查核原因。詳見[版本差異與遷移](docs/changes.md)。

<a id="v39-preview"></a>
<a id="next-preview"></a>

## 下期預告｜如何辨別有用的分工及首次探索的成本

計畫用相同資料比較「新增獨立檢查」與「只轉寄同一結果」，再以實際錯誤率、重讀量和人工介入次數核對評分。

**規劃中，尚未發布。** 第一次遇到陌生方法，沒有舊對照可查。下一步會用沒參與調整的案例，檢查三件事。

- 只剩少量額度時，預留一次推進機會能否減少損失？
- 舊資料換了一部分，哪些經驗仍可用，哪些應重新驗證？
- 比較修正前後的預估誤差，同時公開達標率與未完成量。

---

## 廣告欄位：
**本欄僅幫忙宣傳頻道。AVA - 凜**

### AVA - 凜

[![AVA - 凜｜頻道廣告｜做遊戲、玩 AI，把想法變成作品。點圖前往 YouTube 頻道 @AvaLab](docs/ava-rin.webp)](https://www.youtube.com/@AvaLab)


[Instagram](https://www.instagram.com/rinchengg/)　·　[Twitch](https://www.twitch.tv/rinchengg)　·　[Facebook](https://www.facebook.com/RinChengg)　·　[YouTube](https://www.youtube.com/@AvaLab)
