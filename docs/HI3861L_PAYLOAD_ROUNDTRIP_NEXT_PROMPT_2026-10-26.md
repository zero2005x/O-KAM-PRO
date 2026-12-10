> 此任務已有成果且已驗收修正；後續改用[接手修正Prompt](HI3861L_ROUNDTRIP_CORRECTION_PROMPT_2026-10-26.md)。先讀[驗收](HI3861L_ROUNDTRIP_ACCEPTANCE_2026-10-26.md)，舊外部wrapper缺口已撤回。

# 下一輪 Agent Prompt：MCU producer → host payload 靜態 roundtrip

完整複製以下內容：

```text
TARGET: T5 research/firmware/analysis/hi3861_code.bin
        SHA-256 e3b68afd01d2a39d3fa059d3143a8650329584ac14b0b7ac1674880830d36ba7
        T4 research/firmware/rootfs_extract/lib/modules/3.10.14-Archon/hichannel.ko
        SHA-256 49b0351904c6eb469652f28e7b96384a3dbbdca99d412aa9090d7bf7e9ef8441
QUESTION: 在明列ROM copy/ADMA及bus mapping假設下，MCU 0x48d436生成的header、
          H/P與application bytes，經host RX wrapper及HCC parser後，type1 sink
          是否取得原application buffer的同一起點和長度？哪些正常路徑可閉合，
          哪些G/option/短buffer條件不相容或仍缺物證？
MODE: static
LIMITS: 原始binary只讀；可修正分析工具、測試與文件，保留現有未提交修改。
        不連相機、不送CGI/P2P/netlink/SDIO、不dump ROM、不寫分區、不執行target code。
        不讀research/private、憑證檔或tag blob，不輸出UID/密碼/token。
        不另建／傳送聊天。不把本機合成roundtrip稱wire或實機。
OUTPUT: docs/HI3861L_PAYLOAD_ROUNDTRIP.md
        research/firmware/payload_roundtrip_evidence.json
        必要的指令支撐模型、合成案例、反例測試及獨立validation目錄。

1. 先讀AGENTS.md與docs/AGENT_HANDOFF.md；再讀
   HI3861L_HOST_ACCEPTANCE_2026-10-26.md、HI3861L_SDIO_HOST_CONSUMER.md、
   HI3861L_SEND_ACCEPTANCE_2026-10-25.md、HI3861L_SEND_OBJECT.md、HI3861L_ROM_ABI_SOURCES.md。
   核對binary SHA並重跑baseline到新目錄；基線154 tests。
   複用現有hi3861l_send_arithmetic.py與host analyzer，先核對其適用分支。
   環境不足就明列未跑項，不使用舊validation冒充重跑。

2. 先建立兩端指標身分，完成條件為每個符號都有bytes/指令賦值鏈：
   MCU backing B、payload P、header H、object+0xc、node+0/node+4、ADMA候選目的地；
   host hcc_transfer_rx_data_handler及相關wrapper的header pointer（wrapper+0）、
   netbuf（wrapper+8）、skb data pointer（+0xa4）與len（+0x50）。
   追到它們如何被配置、填入、搬移，避免假設header pointer==netbuf data pointer。
   ET_REL section/file/runtime座標分開；MIPS處理delay slot、relocation與call clobber。

3. 在共同符號模型中，追MCU 0x48d436每個header byte的寫入，以及host 0x5da4的
   type/header_len/field12解析、strip branch與type1 sink實際參數。
   分開header低六位offset、byte1 bits5/6、seq/保留bit與payload_len。
   只有指標與欄位同時對上才能宣稱payload起點/長度相容；欄位解碼值相同仍不夠。
   type0/其他sink不得套用type1結果。

4. 合成案例至少涵蓋L4 version180a68a6、L2動態wakeup/reset欄位；
   G_pointer=G_header=0x40的正常路徑、G=0x18候選模式、兩次getter不相等、
   options/既有header高位非零、短netbuf與field12超過transport剩餘容量。
   每個案例都列前置條件及producer是否可達；獨立header函式反例不代表send可達。
   每個可達正常案例比對sink pointer相對P的差值及sink長度；未知則標unknown。
   用改壞mask/shift/分支/指標advance的mutation確保模型真的依指令，
   不要只測到binary SHA拒絕；CLI繼續強制input SHA。

5. 更新條件式producer→consumer圖、相容矩陣與缺口。若ROM/ADMA或host wrapper
   中間仍無實作，停在明確邊界，交付conditional compatibility或反例，勿填滿未知。
   重跑適用測試，保存命令/stdout/stderr與原始input before/after SHA。
   最終回報結論、精確坐標、L2/L1界線、變更檔案及下一個最小缺失物證。

已修正事實／必須沿用的界線：
- MCU base0x40d3c0；obj+0xc=L+G_pointer，node4=align_up(L+G_pointer,32)。
  H=P-G_pointer；兩次headroom getter值相等是條件，不是已證lock。
- header builder0x48d436已定位；不要把它再次報告成全專案未找到。
  101e4000僅為zeroed header/seq0/options/G條件下的例子，不是實機固定frame。
- MCU builder保留byte1 bits5..7；send前置清5/6但bit7可能保留。
  raw offset只有低六位被編碼，G0x80獨立算術例子不代表整條send可達。
- Host length loop=byte<<5、zero/64；總長相等還需非空列表，空列表return-22。
  模型假設有效context/初始空列表/allocator成功，不是完整錯誤恢復執行。
- Host 0x5e30/34先判old_len<header_len；正常路徑才strip。
  短路徑不移動data但仍讀field12；已審查片段未證payload-fit拒絕。
  不由此宣稱實機漏洞，需先核對caller invariant與producer可達性。
- Host offset+0x100到CPU register是候選mapping；block+8的MCU total來源未證。
  不必在本任務強行解決SDIO硬體或ROM total發布路徑。
- memcpy_s在SDK caller有relocation及a0..a3 setup；0x3fb822仍是候選，
  舊5-vs-4 args排除已撤回；ROM ADMA/registration helpers同樣只有候選身分。

可證的否定／條件式結果也算完成；不以湊出完整wire frame為成功門檻。
```
