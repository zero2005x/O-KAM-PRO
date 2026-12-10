> 此任務已完成並於2026-10-26驗收修正；先讀[驗收](HI3861L_HOST_ACCEPTANCE_2026-10-26.md)，後續使用[producer→host Prompt](HI3861L_PAYLOAD_ROUNDTRIP_NEXT_PROMPT_2026-10-26.md)。

# 下一輪 Agent Prompt：host SDIO extend consumer（2026-10-25）

直接複製下方給接手 Agent：

```text
TARGET: T4 hichannel.ko，research/firmware/rootfs_extract/lib/modules/3.10.14-Archon/hichannel.ko
        SHA-256 49b0351904c6eb469652f28e7b96384a3dbbdca99d412aa9090d7bf7e9ef8441
        對照 T5 research/firmware/analysis/hi3861_code.bin
        SHA-256 e3b68afd01d2a39d3fa059d3143a8650329584ac14b0b7ac1674880830d36ba7
QUESTION: host 是否讀取與 MCU FUN1 extend block 對應的寄存器／資料，如何解碼
          comm_reg 的每包長度、總長、包數與 padding？能否以 host bytes 獨立驗證
          MCU 的 u8(span>>5)、32-byte 單位、總長對齊及回傳 application payload 邊界？
MODE: static
LIMITS: 只讀原始 binaries；可修改研究工具／文件／測試；保留既有未提交修改。
        不連相機、不送 CGI/P2P/netlink/SDIO、不 dump ROM、不寫分區、不執行 target code。
        不讀 research/private、憑證檔、tag blob；輸出不含 UID/密碼/token。
        不建立或傳送其他聊天。本輪只交付靜態研究，不宣稱 L3 或 wire capture。
OUTPUT: docs/HI3861L_SDIO_HOST_CONSUMER.md
        research/firmware/sdio_host_consumer_evidence.json
        必要的可重跑 ET_REL/relocation／MIPS 解析程式、反例測試與 validation.json。

工作順序與完成門檻：
1. 先讀 AGENTS.md、docs/AGENT_HANDOFF.md、HI3861L_ROM_ABI_ACCEPTANCE_2026-10-25.md、
   HI3861L_ROM_ABI_SOURCES.md、HI3861L_KERNEL_BRIDGE.md、HI3861L_PENDING_CONSUMER.md。
   核對兩輸入 SHA，重跑既有驗證到新的 acceptance_host_baseline 目錄。
   基線122 tests；環境不足如實列未跑項，不拿舊 JSON 當本輪測試。

2. 先枚舉 module symbols/relocations 與 sdio_readb/readl/memcpy_fromio、interrupt/RX
   路徑，找實際 register offset、function number、命令參數及資料流。
   優先從 RX/interrupt 到 hcc_adapt_rx_data_process 反追；既有
   oal_sdio_transfer_list、hcc_send_descr_control_data 只作入口，勿假設方向。
   ET_REL 的 section offset/file offset 與 runtime address 必須分開。
   MIPS 必須處理 branch delay slot、HI16/LO16 relocation、indirect call。

3. 逐欄建立雙端證據表：host 讀取 site、API/relocation、SDIO function/offset、
   解碼方式與 sink；另一欄列 MCU 對應欄位及成立條件。
   MCU 0x40340140 是 CPU register address，host SDIO offset 不能直接照抄。
   若兩者缺少 address translation 證據，標候選，列出中間缺口。
   每個肯定結論至少有可重現 bytes/指令和資料流；負面掃描說明覆蓋範圍。

4. 用純本機合成輸入驗證 host 解碼數學，至少 N=1/4/31/32、混合 span20/40/60/80、
   零長、截斷、count/總長不一致；以實際解析器行為決定是拒絕、截斷或未知。
   測試應能在長度單位、字序、mask、branch 或 relocation 被改壞時失敗。
   沒有支撐就不新增假想 wire frame 或 target allocator 行為。

5. 更新完整路徑圖與未解清單，重跑適用驗證、記錄輸入 SHA 前後一致。
   最後報告結論、精確坐標、L2/L1 邊界、變更檔案與缺失物證。
   若 module 只委派外部 symbol 或實作根本不在本檔，定位委派邊界並停止，
   交付可證的否定／缺口結果；不要為了閉環補填未知硬體或 ROM 行為。

必須沿用的已修正事實：
- MCU load base0x40d3c0；G 是 headroom，obj+0xc=L+G，不是 H+L。
- node+4=align_up(L+G,32)，consumer comm_reg[i]=u8(span_i>>5)。
- table0xebd00 entries 存 span 和 node address；不是把 header pointer 當 node。
- 0x490e20 強匹配 hi_sdio_write_extendinfo：credit flag0 跳過0x4034013c，
  commreg flag1 寫0x40340140；count=N&~3，inclusive loop。
  N32 寫9 words=36 bytes，最後零 word 的硬體語義未證。
- SDK caller relocation 指向 memcpy_s，明確 a0–a3 setup；0x3fb822 恢復候選。
  舊5-vs-4 args排除已撤回；0x48d0fc 是 copy-like call，不是 memset。
- ROM registration/ADMA/complete/getter API 都是候選；callback SDK 事件名稱有條件。
  source ADMA entry8 bytes 不等於已讀 target ROM 實作。
- 原始 application bytes：version180a68a6（L4）；wakeup/reset 各 L2 且有動態欄位。
  L4/L2、G40 都得到 span60(hex)，不能靠 span 證明 application 內容。
- source revision 檔案相同不能證明 target SDK build；本輪完全沒有 runtime/wire。

驗收不要求湊出完整閉環：只接受 bytes 能支持的結果，明確的否定與缺口也算完成。
```
