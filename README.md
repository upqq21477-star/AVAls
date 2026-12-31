# AVAls

**AI 說做好了不算，程式查得到才算。** v3.2 通用版

讓 AI 反覆修改同一份成果時，先鎖住完成條件，再由程式實際比較新舊版。真的變好才保留，變差、沒變或證據不足都不放行。

程式、資料、文章都能用。每種工作只要說明「怎麼查」，不用改核心程式。

## 手機怎麼用

1. [下載整包 ZIP](https://github.com/upqq21477-star/AVAls/archive/refs/heads/main.zip)，跟你要改的東西一起傳給**能執行程式**的 AI。
2. 貼上這段，把前兩行換成你的內容：

```text
目標：（一句話）
不能動的：（檔案、內容或規則）

讀 ai-self-evolution/SKILL.md，照著做。
先寫出契約給我看：完成條件是什麼、每一項怎麼查。
我確認後才鎖定，並把鎖定編號給我。
之後只改副本。每輪回報結果、改了什麼、還沒驗證的、要我決定的。
```

3. AI 會先給你看契約。**只要檢查一件事：它列的檢查，是不是你真正在意的。**
4. 把鎖定編號存起來。之後編號不同，代表標準被換過。

如果 AI 說它不能執行程式，這套只剩規則的作用，結果都要當成未驗證。

## 四種結果

| 結果 | 意思 |
|---|---|
| `accept_candidate` | 查得到進步，沒有東西變壞 |
| `reject` | 有東西壞了，或有人動了判分的檔案 |
| `no_gain` | 沒有變好，或根本沒改 |
| `blocked` | 證據不足，不能算過 |

## 試跑

需要 Python 3.9 以上，不用裝其他東西。

```bash
cd ai-self-evolution/scripts
python3 -B -m unittest test_avals
```

自己跑一個例子：

```bash
python3 avals.py lock ../../examples/code/contract.json --baseline ../../examples/code/old --out /tmp/locked.json
python3 avals.py check /tmp/locked.json --baseline ../../examples/code/old --candidate ../../examples/code/new
```

最後看到 `"decision": "accept_candidate"` 就對了。

## 內容

| 檔案 | 用途 |
|---|---|
| [SKILL.md](ai-self-evolution/SKILL.md) | 給 AI 的規則 |
| [format.md](ai-self-evolution/references/format.md) | 欄位寫法和**做不到的事** |
| [avals.py](ai-self-evolution/scripts/avals.py) | 檢查程式 |
| [examples](examples/) | 程式、資料、文章三個例子 |
| [changes.md](docs/changes.md) | 跟 v3.1 差在哪 |
