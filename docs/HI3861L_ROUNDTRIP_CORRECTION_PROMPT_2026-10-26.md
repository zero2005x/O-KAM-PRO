> 本工作已有局部成果並經驗收修正；「host lifetime假設已消除」尚不成立。剩餘工作使用[alias/callee修正Prompt](HI3861L_ALIAS_CORRECTION_PROMPT_2026-10-26.md)，先讀[驗收](HI3861L_LIFETIME_ACCEPTANCE_2026-10-26.md)。

# 接手修正 Prompt：補齊roundtrip的host生命週期與SG證據

完整複製以下內容：

```text
TARGET: T4 research/firmware/rootfs_extract/lib/modules/3.10.14-Archon/hichannel.ko
        SHA-256 49b0351904c6eb469652f28e7b96384a3dbbdca99d412aa9090d7bf7e9ef8441
        T5 research/firmware/analysis/hi3861_code.bin
        SHA-256 e3b68afd01d2a39d3fa059d3143a8650329584ac14b0b7ac1674880830d36ba7
QUESTION: 修正既有payload roundtrip的剩餘假設：成功mode0 constructor的
          wrapper.header=skb.data及span/len，是否維持至SG讀取、RX queue與type1 sink？
          能否用host指令與relocation取代目前手填的pointer-lifetime/netbuf_len條件？
MODE: static
LIMITS: 原始binary只讀；可修改研究工具、測試、文件，保留現有未提交修改。
        不連裝置、不送CGI/P2P/netlink/SDIO、不dump ROM、不寫分區、不執行target code。
        不讀research/private、憑證或tag blob，不輸出UID/密碼/token，不另建／傳送聊天。
OUTPUT: 修正docs/HI3861L_PAYLOAD_ROUNDTRIP.md及research/firmware/payload_roundtrip_evidence.json；
        必要的lifetime/SG證據helper與反例測試；獨立validation目錄。
        結論須分local L2、條件式跨端、未解；可證的否定／反例也算完成。

已完成的驗收修正，不要再採用舊結論：
- wrapper writer在本檔：hcc_structure_conversion成功mode0，0x6310讀skb+0xa4，
  0x6314寫wrapper+0，0x631c寫wrapper+8=skb，0x6320寫len，0x6324寫mode0。
- 本地ops路徑：g_bus_ops(.data+0x114)的+4→hcc_alloc_unc_buf(0x1cfc)，
  讀handler+0x3b0的g_hcc_bus_opt(.data+0x120)，其+0x18→hcc_adapt_alloc_unc_buf(0x63e4)。
  之後skb_put(span)與hcc_structure_conversion(...,0)。
  ctx+0xc由oal_sdio_init_module 0xbfa0直接寫入；exported setter沒有named caller不是外部缺口。
  callback指標含section-symbol+addend，不能只搜named relocation。
- wrapper.header==skb.data只是constructor時的host身分；MCU H_mcu與host D_host
  位址空間不同，需要的是byte-stream origin對應，不是numeric VA相等。
- 修正後模型已真正materialize合成app/header並比較sink bytes，len(app)必須等於declared length。
  0xcc padding是人造；本機same_bytes不是runtime/wire。
- field48、G64、netbuf_len96案例node span128；sink可在synthetic backing內，
  因而只稱logical length excess，不能直接稱physical overread或漏洞。
- preclear模型現依0x48d132..13e bytes運算；host完整25個HCC word契約失敗時不得保留compatible標籤。
- G0x18/G0x80、未preclear及任意opt8反例有可達性限制；G0x24有setter但完整模式待證。

步驟與完成門檻：
1. 先讀AGENTS.md、docs/AGENT_HANDOFF.md、HI3861L_ROUNDTRIP_ACCEPTANCE_2026-10-26.md、
   HI3861L_PAYLOAD_ROUNDTRIP.md與HI3861L_HOST_ACCEPTANCE_2026-10-26.md。
   核對輸入SHA，重跑baseline到新目錄；基線185 tests。
   複用hi3861l_wrapper_identity.py、hi3861l_payload_roundtrip.py與獨立Capstone證據。

2. 建立成功mode0的def-use／ownership圖：constructor回傳wrapper→build_rx_list→
   hcc_transfer_rx_data_handler→SDIO SG API→queue/scheduler→hcc_adapt_rx_data_process→type1 sink。
   對每一段記錄wrapper+0/+4/+8/+0xc、skb+0xa4/+0x50的writer/reader、alias、函式參數與分支。
   ET_REL section/file/runtime分開，MIPS處理branch delay slot、call clobber及HI16/LO16/R_MIPS_32。
   所有「未被修改」結論必須附掃描覆蓋範圍，不能因三個函式沒store就當全域不變性。

3. 追實際SG目的地、每entry長度、總長padding、kernel SDIO API relocation及失敗處理。
   實際傳入data指標／len若可由wrapper/skb欄位推出，將證據接回roundtrip模型。
   若有buffer clone、copy、pointer move或另一mode，按路徑分開；外部kernel API效果須明列ABI假設。
   指令缺口或unknown alias出現就停在界線，不填成已證identity。

4. 合成model至少驗證正常L4/L2，constructor後pointer被改、len被改、SG destination不同、
   transfer失敗、queue分支不同與短netbuf；每個案例列能否由producer到達。
   對資料表callback、pointer store、SG參數、branch作mutation；要能在SHA bypass後辨識語義失敗。
   CLI仍強制原始SHA。bytes比較須實際切片，不能回退成range equality冒充內容比較。

5. 更新同一份canonical roundtrip文件與evidence，重跑適用驗證，保存命令/stdout/stderr及
   firmware/MCU/encoder/hichannel四input before/after SHA。
   最終交付哪些host假設已消除、哪些跨端條件仍保留、精確坐標與下一個最小缺失物證。
   沒有ROM/硬體物證時，端到端仍可保持conditional；本任務不要求湊出完整wire證明。
```
