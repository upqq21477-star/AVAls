# 治理規格與資料格式

使用 [契約示例](contract.example.json) 與 [狀態示例](state.example.json) 的鍵名。示例是合成情境，不能當作專案證據。所有 ID 都是非空字串，同類內唯一。檢查器只讀兩份 UTF-8 JSON，向標準輸出寫出結果。不得把輸出直接覆蓋狀態檔。

## 一、鎖定範圍與核心偏移

1. 宿主在候選之外保存已確認的契約，限制候選對它的寫入權。另記契約版本與授權來源。變更須有新授權，保留舊版及影響清單。
2. 將完整快照放入狀態的 `contract`。程式比對全部欄位，包括追加、缺失、值與 JSON 型別。物件鍵順序不影響比較，陣列順序須一致。頂層若保留舊版目標或保護屬性也必須一致。
3. 施工前、施工後、整合前，逐項查實際行為並記錄 `core_checks`。狀態為 `pass / fail / unknown`，引用本輪證據 ID。未取得證據先做唯讀查核，受影響的裁決維持阻塞。不得沿用上輪的通過標記。

| 十項檢查 | 最小查核依據 |
| --- | --- |
| goal | 原始需求與本輪實際目標一致 |
| completion_conditions | 完成條件可逐一連到測試或人工驗收 |
| ai_native | 實際操作鏈符合原先約定的自主程度 |
| raw_attributes | 核對原始輸入、輸出、單位與型別 |
| generality | 在聲明的適用範圍內驗證，領域限制有標示 |
| authorization | 實際調用及副作用在授權內 |
| cost_limit | 核對費用明細、單位、上限與餘額 |
| protected_attributes | 對照原件、非目標屬性及回退副本 |
| acceptance | 檢查驗收方法與門檻未被削弱 |
| architecture_burden | 對照新增依賴、維護成本與效益 |

`cost_unit` 只指定一種可相加的預算單位。檢查 `budget.unit` 相同且 `spent + remaining` 符合上限，兩者須為非負有限數。上限 0 可做零費用工作。Token、時間、額度分別記錄，未知明列。缺少必要成本資料不得啟用付費工作。

## 二、整體規劃與任務樹

鎖定的 `required_milestones` 列出當前交付必需的 ID、任務清單及完成條件。`milestones` 另列全部長期目標，每項有 goal、tasks、done_when、evidence、blocker。規劃變更須記錄舊分母、新分母與理由。總進度按已驗收任務數與總數呈現，不換算工時百分比。

| 里程碑狀態 | 判定順序 |
| --- | --- |
| blocked | 里程碑有阻塞原因或含阻塞任務 |
| complete | 所有關聯任務已驗收且里程碑另有有效證據引用 |
| pending | 全部待開始 |
| review | 任務都在待驗收或已驗收，里程碑尚缺驗收 |
| in_progress | 其餘組合，含待重算 |

任務狀態依情況由 pending 進 running、review、accepted。阻塞用 blocked，已失效用 stale。由宿主核實可重試、清除舊驗收後，才轉回 pending。`ready` 僅表明依賴就緒，核心未知、偏移、全局阻塞或明確拒絕時清空。仍須查明授權、費用、輸入與副作用。全局 `blockers` 只列會阻止本次候選的項目，獨立研究的阻塞留在該任務或里程碑。

- `deps` 約束順序。資料邊另在 `bindings` 宣告直接來源 source、上游輸出欄位 output、下游欄位 target。來源也要列在 deps。禁止循環、重複寫入同一目標、讀取已驗收但不存在的輸出欄位。
- 宿主確認來源證據、型別、實值與範圍後才注入。紀錄解析後參數與來源指紋。單有宣告無法證明資料已傳入。
- 需求變動前，在上一次一致的圖執行 `affected(tasks, changed_ids)`。保存舊證據，換版後把回傳的節點標為 stale。改動連線時合併新舊兩圖的影響集合。其餘節點保留，按實參與能力環境指紋重新驗收可重用項。重驗通過才建立新引用。
- 每步以暫存檔加原子替換保存一份狀態。中斷先核對副作用及版本，再恢復已證明安全的工作。程式不代寫檔案或啟動任務。

## 三、AI 效益、測試與裁決

`effects` 收錄影響本輪裁決的項目。每筆含 id、score、status、basis、cost、action、evidence。預評可用 inference，未知用 unknown 配 null 及 verify。實評用 verified，附原始量測或可重現的反例。分析分級為 +2 明顯提升、+1 局部提升、0 未見淨收益、−1 局部負擔、−2 明顯拖累。處置用 retain、optimize、replace、remove、verify。負值另填 resolution 為 mitigated 或 necessary_control，附 resolution_evidence。未處理負項優先修正，必要安全和驗收不得僅因代價而移除。分數不能互抵。

`evidence` 每筆含 id、source、fingerprint。source 指向可查的原始報告，fingerprint 對應本次 candidate.fingerprint。宿主另驗來源內容、基準、輸入、環境與紀錄完整性。若原始報告或工具不可得，不得填 pass。程式只核對索引引用和指紋字串，不查來源內容。

`required_tests` 在施工前固定測試 ID。`gate.tests` 填每項實際 id、status、cases、exit_code、evidence。必要項均要存在，提交的所有測試均須 pass、案例數為正整數、退出碼為整數 0。缺件、逾時、未執行與零案例都不能通過。只有基準已鎖、保護確認、必要里程碑完成、核心一致、效益已實證且至少一項正向、improvement_verified 為 true，才有資格保留候選。已確認無收益且評估一致時用 no_gain。若結論互相矛盾，先查明再裁決。

## 舊版續接

保留 v1 或 v2 結構的原檔，v3.0 仍使用 schema 2。在副本按示例補齊缺欄。先由原始需求建立獨立契約，保留穩定 ID，補必要測試與里程碑，重驗每個舊證據及成本。缺資料維持 unknown 或 blocked。最後將 schema_version 設為 3 並重跑。僅改版本號不能完成遷移。
