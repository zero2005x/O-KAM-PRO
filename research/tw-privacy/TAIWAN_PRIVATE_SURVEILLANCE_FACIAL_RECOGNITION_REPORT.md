# Taiwan Law: Private/Home Surveillance Cameras & Facial Recognition
## Primary-source compliance research report

**Research date:** 2026-09-12 (ROC 115.09.12)
**Method:** Direct HTTP retrieval of primary sources (`mojlaw.moj.gov.tw`, `law.moj.gov.tw`,
`judgment.judicial.gov.tw`, `ly.gov.tw`, `moda.gov.tw`, `pdpc.gov.tw`).
Court judgments were retrieved from the Judicial Yuan 裁判書系統 by POST query and full-text fetch.
**No 函釋 number, case number, or statutory text below is invented.** Items that could not be
verified are explicitly marked.

**Confidence key:**
- **[P]** = verified primary (retrieved verbatim from an official government source)
- **[S]** = verified secondary (reputable non-government source quoting it)
- **[U]** = unverified / could not verify

---

# 0. CRITICAL CORRECTIONS TO THE BRIEFING PREMISES

Two 函釋 numbers supplied as "known candidates" are wrong. Verifying them was essential.

### 0.1 `法律字第10103106030號` is NOT about surveillance — MISATTRIBUTED **[P]**

Retrieved verbatim from the MOJ 主管法規查詢系統. It is about **神明會** (ancestral-worship
associations) and the **地籍清理條例** (Land Registration Clearance Act), addressed to 內政部.

> 發文字號：法律字第 10103106030 號　發文日期：民國 101 年 08 月 13 日
> 要旨：參照地籍清理條例第 24 條及法院實務見解，臺灣神明會乃多數特定人集資購置財產所組成…

*Gloss:* Issued 2012-08-13; concerns whether an 神明會 still exists as a legal subject after
land is re-registered under Art. 24 of the Land Registration Clearance Act. **No connection to
surveillance cameras or PDPA Art. 51.**

URL: https://mojlaw.moj.gov.tw/LawContentExShow.aspx?id=FE250387&type=E&kw=&etype=etype5

### 0.2 `法律字第10203501250號` — COULD NOT VERIFY; likely non-existent **[U]**

A direct 發文文號 lookup in the MOJ database returns 「查無資料」 ("no data found").

URL (returns 查無資料): https://mojlaw.moj.gov.tw/LawContentExShow.aspx?type=e&ecode=I00100&ecase=%e6%b3%95%e5%be%8b&eno=10203501250

**Do not cite this number.** The real, adjacent-numbered 函釋 on this topic is
`法律字第10203502790號` (§1.1 below) and `法律字第10203500150號` (§1.2).

---

# 1. 法務部 函釋 ON 個人資料保護法 ARTICLE 51(1)(1)

## 1.1 THE controlling 函釋 — `法律字第10203502790號` (102.03.27) **[P]**

This is the single most important document for the report. It addresses **building/dormitory
surveillance recording** under Art. 51(1)(1), **dashcams** under Art. 51(1)(2), and sharing
friends' photos.

URL: https://mojlaw.moj.gov.tw/LawContentExShow.aspx?id=FE257544&type=e

**Problem 3 — "posting intruder images from a building/dormitory surveillance recorder" (verbatim):**

> （三）問題三（大樓或宿舍公布監視錄影器錄下之侵入者影像）：
> 1.自然人為個人或家庭活動目的，錄存監視錄影畫面：
> 　自然人單純為個人或家庭活動目的而蒐集、處理或利用個人資料行為（例如：**為保障其自身
> 　或居家權益，而公布大樓或宿舍監視錄影器中涉及個人資料畫面之行為**），依本法**第51條
> 　第1項第1款**第規定，**並不適用本法**。
> 2.公務機關或非公務機關（非屬前述（三）、1、之情形）錄存監視錄影畫面：
> 　公務機關或非公務機關蒐集大樓或宿舍監視錄影器中涉及個人資料之畫面，非屬前述為個人或
> 　家庭活動目的情形時，**應有特定目的（例如：場所進出安全管理），並符合本法第15條、
> 　第19條所定要件**（例如：執行法定職務必要範圍內、法律明文規定、與公共利益有關）。
> 　另其如將上開個人資料予以公布，則應於蒐集之特定目的範圍內為之。否則應符合本法第16條
> 　但書、第20條但書所列各款情形之一…

*Gloss:* (1) A natural person who collects/processes/uses personal data **purely for personal or
family-activity purposes** — e.g. **to protect their own or their household's interests, publishing
images containing personal data from a building or dormitory surveillance recorder** — falls under
Art. 51(1)(1) and the PDPA **does not apply**. (2) Where recording is **not** for personal/family
activity (i.e. by a public or non-public agency), there must be a specific purpose (e.g. "premises
access security management") and the requirements of Arts. 15/19 must be met; publication requires
the purpose to be within the original collection purpose or a listed exception under Arts. 16/20.

**Problem 2 — dashcam footage posted online (verbatim):**

> （二）問題二（將行車記錄器畫面放到網路上）：
> 1.按本法第2條第1款規定…同法**第51條第1項第2款**規定：「…二、於公開場所或公開活動中
> 　所蒐集、處理或利用之未與其他個人資料結合之影音資料。」公務或非公務機關以行車記錄器
> 　所錄存畫面，**如僅涉及不特定自然人影像，且未與其他個人資料結合者，尚無本法之適用**
> 　（本部 99 年 4 月 13 日法律字第 0999009760 號函、100 年 6 月 9 日法律字第 1000014276
> 　號函、102 年 1 月 28 日法律字第 10203500150 號函參照）。
> 2.另…**倘經與其他個人資料結合而成為能識別特定個人之個人資料**，其將上開個人資料於網路
> 　上公布之利用行為，應於蒐集之特定目的範圍內，並符合本法第16條、第20條第1項規定要件…

*Gloss:* Dashcam footage involving only **unspecified** natural persons' images, not combined with
other personal data, is outside the PDPA under Art. 51(1)(2). Once combined with other data such
that a specific person is identifiable, the PDPA applies to publication.

**Problem 1 — sharing friends' photos/videos online (verbatim):**

> 1.按本法第51條第1項第1款規定…自然人為單純個人活動目的，而將其親友個人資料（例如：
> 　照片、影片或電話），於網路上分享予其他友人等利用行為，**尚無本法之適用**。
> 2.惟上開行為**若有侵害民眾人格權或隱私權者，受害人仍得根據民法第18條、第184條及第195
> 　條等規定，請求法院除去侵害或防止侵害及損害賠償**，併予敘明。

*Gloss:* **The Art. 51 exemption is a PDPA-only carve-out. It does NOT immunise the person from
Civil Code tort liability.** Civil Code Arts. 18 (personality rights), 184 (tort), 195
(non-pecuniary damages) expressly remain available. This is the pivotal point for camera cases.

## 1.2 Supporting 函釋 in the Art. 51(1)(2) chain

### `法律字第10203500150號` (102.01.28) **[P]**
URL: https://mojlaw.moj.gov.tw/LawContentExShow.aspx?id=FE256412&type=E&kw=&etype=etype5

> 警察機關所建置未具車牌辨識功能之監錄系統，**如確僅錄存不特定自然人影像，且不足以識別
> 個人資料，尚無本法之適用**…至如前開監錄系統所錄存之影像，倘經與其他個人資料結合而成為
> 能識別該特定個人之個人資料，進而有本法之適用…

*Gloss:* Police surveillance systems **without licence-plate recognition** that record only
unspecified persons' images do not engage the PDPA; once combined to identify a specific person,
the PDPA applies (rights under Arts. 10, 11 then considered).

### `法律字第0999009760號` (99.04.13) **[P]** (要旨 only; issued under the *old* 電腦處理個人資料保護法)
Found via MOJ full-text search; 要旨 retrieved verbatim:

> 內政部警政署提案修正「金融機構安全維護管理辦法」第 5 條之規定，擬將金融機構「**營業處所
> 前道路**」納入攝錄範圍，其取得之資料須為**建立個人資料檔案而取得足資識別該個人之影像
> 資料，予以電腦處理者，始有電腦處理個人資料保護法之適用**；反之，若尚無建立個人資料檔案，
> 且僅錄存不特定自然人影像而未予識別該個人以前，相關監視錄影系統之設置管理問題，則應無
> 該法之適用。

*Gloss:* Recording a **public road in front of** a business premises engages the (then) Act only if
an identifiable personal-data file is created. Note this predates the 2010 PDPA and turns on the
old "computer-processed personal data file" concept — treat as historical/superseded reasoning,
but it is the root of the Art. 51(1)(2) line.

### `法律字第1000014276號` (100.06.09) — **ABOLISHED (廢)** **[P]**
URL: https://mojlaw.moj.gov.tw/LawContentExShow.aspx?id=FE240667&type=E

The MOJ record carries a prominent 編註 marking it **stopped from applying**:

> 編　　註：1.本筆資料，依據**國家發展委員會民國 108 年 3 月 19 日發法字第 1082000406 號函，
> **自即日起停止適用**：配合個資法修正後，已擴大非公務機關之適用範圍，且個資定義已修正為
> 直接或間接識別該個人之資料，本函釋與現行個資法不合，為避免正確概念被混淆，爰予以停止適用。

*Gloss:* **ASP 108.03.19 (2019-03-19) this 函釋 was repealed** by the NDC because the amended PDPA
broadened the definition of 非公務機關 and of personal data. **Do not cite it as current law.**
It remains interesting for one passage, still quoted in commentary:

> 惟本案縱無個資法之適用，然依多數學者之見解，**一般人於公共場所之活動，仍有合理隱私權
> 之期待**（黃慧娟著「設置防犯監視器與個人資料保護」…參照）

*Gloss:* Even absent PDPA coverage, a person active in a public place may still hold a
**reasonable expectation of privacy** (academic view). This anticipates the civil-court reasoning
in §3.

## 1.3 公寓大廈 (apartment building) management-committee CCTV 函釋

### `法律字第10603505040號` (106.05.10) **[P]** — committee is a 非公務機關; 規約 ≠ 法律
URL: https://mojlaw.moj.gov.tw/LawContentExShow.aspx?id=FE297710&type=E&keyword=&etype=etype5

> 其管理委員會於完成社團法人登記前，性質上為非法人團體…**屬個資法第2條第8款之非公務機關**。
> 該管理委員會如有委任公寓大廈管理維護公司執行管理維護事務…則於個資法適用範圍內，應以該
> 社區管理委員會為權責機關（個資法第4條規定參照）
>
> 本件社區保全人員為執行「場所進出安全管理」之特定目的（代號 116），要求訪客出示身分證件、
> 拍照並提供姓名、身分證字號、電話等個人資料供社區建檔，**不論其係依「社區規約」…或
> 「管理委員會指示」，均非個資法第19條第1項第1款之「法律明文規定」，自不得作為蒐集、
> 處理社區訪客區個人資料之依據。**
>
> …如另要求拍照並提供姓名、身分證字號、電話等個人資料以供社區建檔，**似已逾越特定目的之
> 必要範圍**

*Gloss:* A building management committee is a **非公務機關** subject to the PDPA. **Neither the
community's 規約 (house rules) nor a management-committee instruction counts as "express
provision of law"** under Art. 19(1)(1). Requiring visitors to be photographed and to give name/ID/
phone likely exceeds the necessary scope of the purpose (Art. 5 proportionality).

### `法律字第10603506450號` (106.05.11) **[P]** — whether 公寓大廈管理服務業 must be designated under Art. 27(2)
URL: https://mojlaw.moj.gov.tw/LawContentExShow.aspx?id=FE297726&type=E&keyword=&etype=etype5

> 本法第2條第8款定有明文…中央目的事業主管機關在指定應訂定個人資料檔案安全維護計畫等之
> 非公務機關並訂定相關規範時，宜審酌「非公務機關之規模、特性」及「非公務機關保有個人資料
> 之性質及數量」等事項，本於權責依實際需要訂定之

*Gloss:* The MOJ leaves it to the competent authority (內政部) to decide whether to designate the
building-management-services industry for mandatory data-security maintenance plans.

## 1.4 The 立法理由 (legislative rationale) of Art. 51(1)(1) — quoted by a court **[P]**

Quoted verbatim by 臺灣臺南地方法院 111 年度訴字第 58 號民事判決:

> 該條立法理由明載：「依本法第2條第8款規定，本法所稱非公務機關包括自然人，惟有關自然人
> **為單純個人（例如：社交活動等）或家庭活動而蒐集、處理或利用個人資料，因係屬私生活目的
> 所為，與其職業或業務執掌無關，如納入個資法之適用，恐造成民眾之不便亦無必要，應予以排除**。」

*Gloss:* The exemption's rationale: personal/family activity is a **private-life purpose unrelated
to one's profession or business**; applying the PDPA would be inconvenient and unnecessary.

**Key analytical consequence:** the exemption turns on the **purpose** (private-life vs.
professional/business), not on the **location** of the camera. A camera is not automatically
exempt merely because it is attached to a home.

## 1.5 The MOJ training compendium (secondary-but-official slide deck) **[S]**

111-page MOJ training deck retrieved at
https://www.ilrc.edu.tw/var/file/0/1000/img/7/1020723.pdf (pages 70, 72–74 restate
`法律字第10203502790號` and carry the disclaimer 「簡報內容僅供參考，並非任何法律意見，請先
確認該函釋再斟酌使用」). Page 12 of the same deck classifies **「特徵」and「指紋」as ordinary
個人資料 under Art. 2(1)**, and lists 醫療/基因/性生活/健康檢查/犯罪前科 as Art. 6 特種資料 —
**with no biometric category**.

The MOJ's official compendium landing page is
https://www.moj.gov.tw/2204/2528/2529/2545/12806/ ("(105年)法務部編印個人資料保護法規及參考
資料彙編"). **I could not resolve its direct PDF file URL** — see §6.

---

# 2. 生物特徵 / 人臉辨識 — Article 6 vs Article 2(1)

## 2.1 The statutes as they actually stand **[P]**

Retrieved from 全國法規資料庫.

**個人資料保護法 第 2 條第 1 款 (verbatim):**

> 個人資料：指自然人之姓名、出生年月日、國民身分證統一編號、護照號碼、**特徵、指紋**、婚姻、
> 家庭、教育、職業、病歷、醫療、基因、性生活、健康檢查、犯罪前科、聯絡方式、財務情況、
> 社會活動及其他得以直接或間接方式識別該個人之資料。

**個人資料保護法 第 6 條第 1 項本文 (verbatim):**

> 有關**病歷、醫療、基因、性生活、健康檢查及犯罪前科**之個人資料，不得蒐集、處理或利用。
> 但有下列情形之一者，不在此限：一、法律明文規定。二、公務機關執行法定職務或非公務機關
> 履行法定義務必要範圍內，且事前或事後有適當安全維護措施。三、當事人自行公開或其他已
> 合法公開之個人資料。四、公務機關或學術研究機構基於醫療、衛生或犯罪預防之目的，為統計
> 或學術研究而有必要…五、為協助公務機關執行法定職務或非公務機關履行法定義務必要範圍內…
> 六、經當事人書面同意…

### FINDING (verbatim conclusion of the Legislative Yuan's own research service)

> 因該等資料具有特殊性或敏感性…爰原則上不得蒐集、處理或利用，**惟該等資料並未包含臉部
> 辨識資料**。

*Gloss:* **Article 6's 特種個資 list does NOT include facial-recognition data.** Facial images/face
templates are therefore **ordinary personal data** under Art. 2(1) — caught by the general
「特徵」/「其他得以直接或間接方式識別該個人之資料」 wording, not by Art. 6.

Source: 立法院法制局專題研究報告 編號 1815, `臉部辨識技術所涉個資保護議題探討`, 陳育靖 撰,
中華民國 114 年 11 月, p. 3.
URL: https://www.ly.gov.tw/Pages/ashx/File.ashx?FilePath=~/File/Attach/258510/File_19866278.pdf

Statute URLs:
- 個人資料保護法: https://law.moj.gov.tw/LawClass/LawAll.aspx?pcode=I0050021
- 個人資料保護法施行細則: https://law.moj.gov.tw/LawClass/LawAll.aspx?pcode=I0050022

## 2.2 個人資料保護法施行細則 does NOT define 特徵 / 生物特徵 / 指紋 **[P]**

I downloaded and parsed the full Enforcement Rules text (pcode I0050022). Occurrence counts:
`特徵` = **0**, `生物` = **0**, `指紋` = **0**, `臉` = **0**, `影像` = **0**, `影音` = **0**.

**There is no definition of biometric data anywhere in the Enforcement Rules.** The Legislative
Yuan research service recommends adding one (its recommendation 七: 「建議修正《個資法施行細則》，
明確生物特徵資料範圍（修正個資法施行細則第 4 條）」).

## 2.3 監察院 / 立法院 criticism and Legislative Yuan recommendations **[P]**

The Legislative Yuan 法制局 report (No. 1815, Nov 2025) concludes that Taiwan's PDPA is
inadequate for facial recognition and makes six recommendations (from its 目次, verbatim):

> 一、建議督促各相關機關檢視現行臉部辨識技術運用相關規定
> 二、建議儘速發布《**公務機關運用人臉辨識指引**》
> 三、建議研議制定**生物特徵資料保護專法**之可行性及必要性
> 四、建議修正《個資法》，**將生物特徵納入個人資料定義（修正個資法第 2 條）**
> 五、建議修正《個資法》，**將生物特徵列入特種個人資料（修正個資法第 6 條）**
> 六、建議修正《個資法》，明定大規模蒐集、處理或利用特種個人資料應辦理個資保護影響評估
> 七、建議修正《個資法施行細則》，明確生物特徵資料範圍（修正個資法施行細則第 4 條）

Its proposed Art. 2(1) amendment text (條文對照表, verbatim) would **delete** 「特徵、指紋」and
**insert** 「生物特徵」:

> 【本報告建議條文】一、個人資料：指自然人之姓名、出生年月日、國民身分證統一編號、護照號碼、
> 婚姻、家庭、教育、職業、病歷、醫療、基因、**生物特徵**、性生活、健康檢查、犯罪前科…
> 【現行條文】…護照號碼、**特徵、指紋**、婚姻…

**These are recommendations only — NOT enacted law.** As of 2026-09-12, Art. 2 and Art. 6 retain
「特徵、指紋」and the six-item sensitive list respectively.

## 2.4 法務部 函釋 on 人臉辨識 — NONE EXIST **[P]**

I ran the MOJ 行政函釋 database directly by keyword (POST-driven 綜合查詢, `check=etype5`):

| Keyword | 行政函釋 hits |
|---|---|
| `人臉` | **0** |
| `人臉辨識` | **0** |
| `生物特徵` | 3 |
| `指紋` | 54 |
| `監視器` | 9 |
| `監視錄影` | 7 |
| `行車記錄器` | 1 |
| `行車紀錄器` | 1 (unrelated) |
| `門禁` | 13 |

**There is no 法務部 函釋 interpreting 人臉辨識.** Any citation of a "法務部 人臉辨識 函釋"
should be treated as fabricated.

Search endpoint used: `https://mojlaw.moj.gov.tw/LawResult.aspx?id=&check=etype5&search=&valid=&star=&end=&number=&kw=<KW>&LawType=&sort=1`

## 2.5 The three 生物特徵 函釋 that DO exist

### `法律字第1000015826號` (100.07.18) — 內政部 國境 biometric plan **[P]**
URL: https://mojlaw.moj.gov.tw/LawContentExShow.aspx?id=FE241587&type=E

> 要旨：為釐清民眾疑慮，內政部為強化國境入出境管控所函報之「個人生物特徵識別資料蒐集
> 管理及運用建置計畫書（草案）」，**應就生物辨識應用對象之不同，分別敘明蒐集個人資料之
> 特定目的及法律依據**
>
> 說明三：…**故應就生物辨識應用對象之不同，分別敘明蒐集個人資料之特定目的及法律依據**…
> 說明四：另建請於適當章節…增加**存取紀錄及資料稽核等內部控制稽核措施之程序**，以強化
> 個人資料安全之維護

*Gloss:* Biometric collection requires a **specific purpose and legal basis stated per category of
data subject**, plus audit/logging internal controls. Note this was issued under the pre-2010
電腦處理個人資料保護法 and is addressed to the 行政院研究發展考核委員會.

### `法矯署安字第11204001710號` (112.03.17) — 監所 門禁 biometrics **[P]**
URL: https://mojlaw.moj.gov.tw/LawContentExShow.aspx?id=FE367325&type=E

> 二、次按監獄及看守所科技設備設置與使用及管理辦法…各機關得設置採集、辨識或門禁設備之
> 處所及運用、蒐集收容人以外人員之**個人生物特徵識別資料**（以下簡稱識別資料）前應告知
> 事項及各類人員識別資料之銷燬或刪除期限。
> 三、各機關蒐集收容人以外人員之識別資料，以輔助門禁管制…應於採集處所**張貼設置依據、
> 蒐集範圍、使用目的、保存期限**，並告知需配合使用設備並附帶輸入個人資料等程序事項…
> 五、…如進出人員結束與機關業務關係後，要求立即刪除留存之識別資料時，則應依**個人資料
> 保護法第 11 條第 3 項**規定，於個人資料蒐集之特定目的消失時，依當事人之請求，刪除該
> 個人資料

*Gloss:* This confirms **biometric identification data is treated as ordinary 個人資料 governed by
the PDPA** (Art. 11(3) deletion right applies) — not as Art. 6 特種個資. It also gives an
operational template: signage stating basis, scope, purpose, retention period.

### Related definitions in subordinate legislation **[P, via LY report]**

- 《監獄及看守所科技設備設置與使用及管理辦法》第 2 條第 5 款:
  > 個人生物特徵識別資料：指具個人特有之表徵，可資識別個人屬性之資料。包含生理特徵、
  > 行為特徵；生理特徵如指紋、掌紋、掌型、**臉型**、虹膜、聲音、靜脈等特徵；行為特徵如
  > 簽名、走路姿勢、行為動作等特徵。
- 《個人生物特徵識別資料蒐集管理及運用辦法》第 2 條第 1 款:
  > 個人生物特徵識別資料：指具個人專屬性而足以辨識個別身分之**指紋及臉部特徵資料**。

## 2.6 司法院釋字第603號 (94.09.28) — the constitutional floor **[P]**

URL: https://mojlaw.moj.gov.tw/LawContentExShow.aspx?id=D%2C603&type=c

> 解釋文：維護人性尊嚴與尊重人格自由發展，乃自由民主憲政秩序之核心價值。隱私權雖非憲法
> 明文列舉之權利，惟基於人性尊嚴與個人主體性之維護及人格發展之完整，並為保障個人生活私密
> 領域免於他人侵擾及個人資料之自主控制，隱私權乃為不可或缺之基本權利，而受憲法第二十二條
> 所保障…其中就個人自主控制個人資料之**資訊隱私權**而言，乃保障人民決定是否揭露其個人
> 資料、及在何種範圍內、於何時、以何種方式、向何人揭露之決定權，並保障人民對其個人資料之
> 使用有知悉與控制權及資料記載錯誤之更正權。
>
> **指紋乃重要之個人資訊，個人對其指紋資訊之自主控制，受資訊隱私權之保障。**
>
> …縱用以達到國民身分證之防偽、防止冒領、冒用、辨識路倒病人、迷途失智者、無名屍體等目的
> 而言，亦屬**損益失衡、手段過當，不符比例原則之要求**。戶籍法第八條第二項、第三項強制
> 人民按捺指紋並予錄存否則不予發給國民身分證之規定，與憲法第二十二條、第二十三條規定之意旨
> 不符，應自本解釋公布之日起不再適用。

理由書 (as quoted by the LY report, verbatim):

> 指紋係個人身體之生物特徵，因其具有**人各不同、終身不變**之特質，故一旦與個人身分連結，
> 即屬具備高度人別辨識功能之一種個人資訊…國家藉由身分確認而蒐集個人指紋並建檔管理者，
> 足使指紋形成**得以監控個人之敏感性資訊**。國家如以強制之方法大規模蒐集國民之指紋資料，
> 則其資訊蒐集應屬與重大公益之目的之達成，具備密切關聯之侵害較小手段，並以法律明確規定之…

**LY report's gloss (verbatim):** 「因臉部辨識亦具上開相同特性，依該解釋理由書意旨，**應與
指紋為相同程度之保護**，以避免隱私權之侵害。」

## 2.7 Related secondary item **[S]**
A lawbank headline dated 2026-03-09 reads 「虹膜與指紋同具高度人別辨識功能 仍受個資法保障」,
suggesting a recent judgment extending PDPA protection to iris data.
URL: https://www.lawbank.com.tw/news/NewsContent.aspx?AID=18
**I could not retrieve or verify the underlying judgment**; treat as a lead only.

---

# 3. COURT JUDGMENTS — individuals' cameras capturing neighbours

All judgments below were retrieved full-text from the Judicial Yuan 裁判書系統
(`https://judgment.judicial.gov.tw/FJUD/`). Case numbers, dates and 主文 are **[P]**.
Public URLs: `https://judgment.judicial.gov.tw/FJUD/data.aspx?ty=JD&id=<ID>`

## 3.1 Cameras aimed at a neighbour's door / shared corridor — **INJUNCTIONS GRANTED**

### (a) 臺灣士林地方法院 114 年度訴字第 1489 號民事判決 — 115.03.19 (2026-03-19) **[P]**
ID: `SLDV,114,訴,1489,20260319,1`　案由: 排除侵害等

**主文:**
> 一、被告應將設置在門牌號碼新北市○○區○○街00號20樓房屋**大門旁**如附圖1所示之
> **監視器壹支拆除**。
> 二、被告應給付原告黃奕喆、陳韋志**各新臺幣壹萬元**，及均自民國114年5月24日起至清償日止…

Facts: same-floor neighbours in a 集合式住宅; defendant installed a microphone-equipped private
camera above their own front door, recording the 梯廳 and 樓梯口 24/7. The community 規約 did not
permit private cameras in common areas.

Plaintiffs' causes of action included **個資法第29條第1項** (added by amendment at the 115.01.22
preparation stage, permitted as based on the same facts), plus 民法第18條、第184條、第195條,
and 民法第767條第1項中段、第821條 for removal.

**Core holding on reasonable expectation of privacy (verbatim):**

> 則系爭監視器攝錄原告自渠等住家大門口外走廊之往來活動情形，**等同對原告全天候之進出動態
> 亦一併攝錄**，此舉將使原告於上開區域之私人作息活動，完全暴露在被告得隨時監控攝錄之狀況下，
> 足徵系爭監視器攝錄之資訊，**已非單純該樓層公共區域內之影像，實已包含原告個人日常作息或
> 交友情況之非公開之個人資訊**，再參酌該樓層乃**集合式住宅，並非不特定多數人得出入之公共
> 場所**，應認原告就渠等於該樓層外走廊上之活動，對原告而言有一定之私密性，**當有隱私保護、
> 不受干擾之合理隱私期待**，被告辯稱系爭監視器攝得影像為公共空間，而無隱私保護之期待云云，
> 尚非可採。

*Gloss:* Corridor outside one's own front door in a **collective housing block is NOT a "public
place accessible to unspecified persons"**; residents retain a reasonable expectation of privacy.
The camera captured not just public-area images but **non-public personal information about daily
routine and social contacts**.

**Proportionality / 法益衡量 (verbatim):**

> 又被告架設系爭監視器之目的係為自清家中犬隻有無吠叫之情形，**所欲保護之權益並非涉及財產權、
> 身體權或生命權**，與原告因被告設置系爭監視器，全天候攝錄原告每天出入必經之該樓層走廊區域，
> 而侵害原告隱私權相較，**已顯失衡平**；倘若被告否認家中小狗有吠叫擾鄰情形，**較小且可達
> 同等蒐證目的之手段，應以僅具錄音功能之方式為之**…是以，被告裝設系爭監視器之**手段、目的
> 已有失衡**，難以執此作為侵害原告隱私權之正當理由。

*Gloss:* Purpose must be weighed against the intrusion. Absent a threat to property/bodily/life
interests, 24/7 corridor filming is disproportionate; a **less intrusive alternative (audio-only)
existed**. Note the court **did not** treat 個資法第51條 as a defence — it decided on 民法 privacy
grounds and awarded damages.

Defendant's arguments and authorities **rejected** by the court (useful for anticipating
counter-arguments):
- 新北市政府工務局 112.05.11 新北工寓字第1120865722號函 and 113.03.14 新北工寓字第1130473350號函
  cited for the proposition 「自宅門前裝設監視攝影設備屬通常使用方式」 — **rejected via
  proportionality analysis**. *(I could **not** independently retrieve these two 函 numbers — [U].)*
- 臺灣士林地方檢察署 113年度偵字第2492、4058號 不起訴處分 (camera scope limited to a publicly
  accessible corridor) — **rejected** for the same reason.

### (b) 臺灣新北地方法院 114 年度訴字第 1029 號民事判決 — 115.05.20 (2026-05-20) **[P]**
ID: `PCDV,114,訴,1029,20260520,1`　案由: 排除侵害等　裁判日期: 民國 115 年 05 月 20 日

**主文:**
> 被告應給付原告Ａ０４**新臺幣捌萬元**…
> 被告應將設置於新北市○○區…**二樓房屋大門外樓道間**之如附圖所示**監視攝影器拆除，並回復
> 牆面原狀**。

Facts: upstairs/downstairs neighbours in the same 公寓. Defendant installed a camera in the
**shared stairwell outside their own 2nd-floor door**. Claims included noise nuisance and
privacy invasion. Plaintiffs relied on **臺灣高等法院 103 年度上易字第1034號** for the proposition
that installing a camera in a common area is an act of **managing common property**, requiring
consent of a majority of co-owners and of their shares.

**Court's framing of the privacy harm (verbatim, from 原告主張 as recorded by the court):**

> 且被告以系爭監視器拍攝系爭公寓樓道，係原告Ａ０４及其他公寓住戶出門、返家，及訪客到訪
> 必經之路徑，又系爭監視器攝影之影像後**僅傳送至被告住處**，其可透過攝影資料可取得原告
> Ａ０４及訪客進出影像，**進而掌握公寓其他住戶生活作息及交友情況**，自屬不法侵害原告周籽玗
> 之隱私權。

**Important history:** the SAME parties had previously litigated the same camera — **臺灣新北地方
法院 103 年度簡上字第404號** — and the plaintiff **LOST** (camera did not have to be removed). The
2026 court distinguished it on the facts (the earlier suit covered the period to Nov 2023 when the
defendant removed the camera). **This is direct evidence that Taiwan outcomes in this area are
fact- and time-sensitive and not uniformly pro-claimant.**

Defendant's counter-arguments recorded: public space carries no reasonable expectation of privacy;
a 「錄影中，請微笑」 notice was posted; the camera was aimed only at their own door; the claim was
time-barred after 11 years.

## 3.2 Cameras on common-property walls — building-committee actions

### 臺灣新竹地方法院 114 年度簡上字第 65 號民事判決 — 115.04.10 (2026-04-10) **[P]**
ID: `SCDV,114,簡上,65,20260410,1`　案由: 回復原狀
Appellant: 新竹市第一村第一區公寓大廈管理委員會

**主文:**
> 原判決廢棄。
> 被上訴人應拆除新竹市第一村第一區社區**共用部分之外牆面上**所裝設…之**3 個監視器鏡頭及
> 其底座與連接之電線**。

Facts: an owner-occupier installed **3 cameras on the community's common external wall** in
May 2024 **without a 區分所有權人會議 resolution or committee consent**, filming 24/7. The
committee sued under **公寓大廈管理條例第8條第1項** plus 住戶規約 §32(1)(2)(3) and the community's
camera-access rules. The first instance **dismissed** the claim; the appeal succeeded and removal
was ordered.

Defendant's arguments (recorded): installed for anti-theft; located above their own wall/roller
door/signboard, not on common property; camera covers only their own shopfront and window;
the community management rule is invalid as contrary to 公寓大廈管理條例第4條第1款; the cameras
predate the 2008 規約 so no retroactive effect.

*Gloss:* **Private cameras on common-property walls require community authorisation.** Note this
case was decided on 公寓大廈管理條例 + 規約 grounds, not on the PDPA.

## 3.3 Cases where the PDPA Art. 51(1)(1) exemption was APPLIED

### 臺灣臺南地方法院 114 年度小上字第 54 號民事判決 — 115.07.24 (2026-07-24) **[P]** ★ KEY
ID: `TNDV,114,小上,54,20260724,1`　案由: 侵權行為損害賠償

Facts: a community manager (社區經理) obtained lobby CCTV footage showing the plaintiff, and gave
it to the police to support his own criminal complaint against another resident. The plaintiff sued
the manager, the committee chair and the supervisory committee member under **個資法第29條第1項**.
The appeal was **dismissed** (上訴駁回).

**The court applied 法務部 10203502790 函 verbatim (this is judicial endorsement of the 函釋):**

> ②刑事告訴權為個人基本權利，為個人向國家告訴被害請求國家訴追，是性質上屬**單純個人告訴
> 之目的**，依個資法第56條第1項第1款規定，其因此取得個人資料並為利用（提供為證據），並無
> 個資法之適用（**法務部102.03.27法律字第10203502790號函示問題三參照**：「自然人單純為
> 個人或家庭活動目的而蒐集、處理或利用個人資料行為〈**例如：為保障其自身或居家權益，而
> 公布大樓或宿舍監視錄影器中涉及個人資料畫面之行為**〉，依本法第51條第1項第1款第規定，
> **並不適用本法**。」）

*Gloss:* The Art. 51(1)(1) exemption was applied to a resident obtaining building CCTV footage
**to protect his own interests** — including supplying it to police as criminal evidence.

**⚠ Quoting caveat — reproduce this carefully.** The judgment's own connecting sentence reads
「依個資法**第56條**第1項第1款規定…並無個資法之適用」, while the 函釋 it then quotes says
「依本法**第51條**第1項第1款第規定，並不適用本法」. Art. 56 of the PDPA is the
**commencement-date provision** and contains no exemption. The court's "第56條" appears to be a
typographical error for **第51條第1項第1款**, but **if you quote the judgment, quote it as it
stands** and note the discrepancy rather than silently correcting it.

The court also held the 特定目的 was properly classified under the MOJ's 《個人資料保護法之特定目的
及個人資料之類別》 as 代號「一七六、其他自然人基於正當性目的所進行個人資料之蒐集處理及利用」,
and that the manager's collection/use complied with 個資法第5條 proportionality and 第20條第1項
items 3, 4, 6, 7.

The court also emphasised a methodological point (verbatim):

> **申請文件是否有違反社區規約與是否違反個資法，係不同問題。**

*Gloss:* Breaching internal community rules ≠ breaching the PDPA. A compliance program must
analyse these separately.

### 臺灣臺南地方法院 111 年度訴字第 58 號民事判決 **[P]** — source of the Art. 51 立法理由 quote
Held the plaintiff had **no reasonable expectation of privacy** in attending a "secret"-graded closed
expert seminar, because a university Facebook page had already posted photos of it. The court set out
the 釋字第603 資訊隱私權 framework and the Art. 51 legislative rationale (§1.4 above), and found
the data outside PDPA protection on the facts.

## 3.4 Cases where NO reasonable expectation of privacy was found

### 臺灣臺南地方法院 114 年度簡上字第 242 號民事判決 **[P]**
> ①原告土地為**半開放空地**，與共有通道未完全阻擋，他人可於共有通道上看見原告空地內之狀況，
> 是原告就原告空地**無合理隱私期待**，自不得就該土地主張有隱私權。

*Gloss:* Where an area is semi-open and visible from a shared passage, there is no reasonable
expectation of privacy. Also note the defendant operated a **4-channel home camera system
(4 格畫面, CAM02)** — relevant to the fact pattern.

### 臺灣臺南地方法院 114 年度簡上字第 318 號民事判決 **[P]**
> 被上訴人所提原證5監視器畫面截圖係**拍攝自不特定多數人均得見聞之處，上訴人並無任何合理
> 之隱私期待**，被上訴人亦僅將上開監視器畫面用於民事訴訟之舉證，並無任何不法意圖，實無違反
> 個人資料保護法之情。

*Gloss:* Footage captured where unspecified persons could see, used only as evidence in civil
litigation, did not violate the PDPA.

## 3.5 Criminal (刑法第315條之1) — LIMITED, NOT A CLEAN CAMERA CASE

### 臺灣臺北地方法院 114 年度易字第 1259 號刑事判決 — 115.04.14 (2026-04-14) **[P]**
ID: `TPDV,114,易,1259,20260414,1`　案由: 妨害自由等

**主文:**
> 蘇青宏成年人故意對兒童犯恐嚇危害安全罪，處有期徒刑伍月…
> 又犯**無故利用工具窺視他人非公開活動罪，處有期徒刑陸月**…應執行有期徒刑拾月…

> 二、蘇青宏於113年12月1日20時26分許，基於無故利用工具窺視他人非公開活動之犯意，
> **爬上本案公寓1樓屋頂，持自身手機開啟手電筒功能，往A女位於2樓之居所照射，以此方式窺視
> A女居所內之非公開活動。**

**⚠ Accuracy note:** this is a **neighbour-vs-neighbour 刑法第315條之1 conviction**, but the
instrument was a **phone flashlight shone into a neighbour's flat**, **NOT an installed CCTV
camera**. Do not cite it as an example of a camera prosecution.

### Related non-camera or inconclusive criminal matters **[P]**
- 臺灣士林地方法院 114 年度聲自字第 81 號刑事裁定 — application to allow private prosecution
  over 刑法第315條之… involving a camera was **dismissed** (聲請駁回).
- 臺灣臺北地方法院 114 年度自字第 58 號刑事判決 — resident who mounted a recording camera on a
  shared wall above their back door; defendant **acquitted** (葉清鎮無罪).
- 臺灣臺南地方法院 115 年度易字第 805 號 / 115 年度易字第 924 號刑事判決 — both **無罪**
  (acquittal) in 無故竊錄 cases.

**I did NOT find a criminal conviction in Taiwan for a homeowner installing a CCTV camera aimed at
a neighbour.** The enforcement pattern observed is overwhelmingly **civil** (removal injunction +
non-pecuniary damages under 民法第18/184/195條, with 個資法第29條 frequently pleaded alongside).

## 3.6 What the judgment data shows about the Art. 51 issue

Running the 司法院 full-text search for the phrase 「自然人為單純個人或家庭活動」 over civil +
criminal judgments returned 17 judgments; only **two** (臺南 114 小上 54; 臺南 114 訴 2674) had the
phrase in the reasoning or cited statute appendix. **Taiwan courts rarely decide home-camera
neighbour disputes by applying the PDPA at all.** They decide them as **民法 privacy torts**, where
Art. 51 is irrelevant (it is a PDPA-only exemption — see §1.1 問題一.2). This is the single most
important structural finding for a compliance report.

---

# 4. FACIAL RECOGNITION REGULATION & THE AI BASIC ACT

## 4.1 人工智慧基本法 — PASSED and PROMULGATED **[P]**

| Item | Verified value |
|---|---|
| Third reading (三讀) | **立法院 114 年 12 月 23 日** (2025-12-23) |
| Promulgation (公布日期) | **民國 115 年 01 月 14 日** (2026-01-14) |
| 法規類別 | 行政 ＞ 國家科學及技術委員會 ＞ 科學技術目 |
| 主管機關 (Art. 2) | 中央：**國家科學及技術委員會 (NSTC)**；地方：直轄市、縣（市）政府 |
| law.moj.gov.tw ID | **H0160093** |

URLs:
- https://law.moj.gov.tw/LawClass/LawAll.aspx?pcode=H0160093
- https://law.moj.gov.tw/LawClass/FilesType.aspx?DataId=H0160093
- NSTC regulations system: https://law.nstc.gov.tw/LawContent.aspx?id=GL000592
- MOFA/moda press release: https://moda.gov.tw/press/press-releases/18316
  (建立日期 2025-12-24; 更新日期 2026-03-19)

moda press release (verbatim):

> **立法院114年12月23日三讀通過《人工智慧基本法》**，旨在促進以人為本之人工智慧研發與人工
> 智慧產業發展，建構人工智慧安全應用環境，落實數位平權並保障人民基本權利。
> …國科會於113年起著手規劃法案的草擬…於**113年7月15日進行草案預告**。而後於114年由
> **數位發展部接手推動法案立法作業**，並同時研議「人工智慧風險分類框架」。

## 4.2 ★ The enacted AI Basic Act contains ZERO facial-recognition / biometric provisions **[P]**

I downloaded and parsed the full enacted text (pcode H0160093). Keyword occurrence counts:

| Keyword | Occurrences in enacted text |
|---|---|
| `人臉` | **0** |
| `生物特徵` | **0** |
| `辨識` | **0** |
| `隱私` | 2 (both in Art. 4(3) + the footer link) |

**There is no facial-recognition provision, no biometric provision, and no moratorium/ban.**

**Article 4 (verbatim, the seven governing principles):**

> 政府推動人工智慧之研發與應用，應在兼顧社會公益、數位平權、促進創新研發與強化國家競爭力
> 之前提下，發展良善治理與基礎建設，並遵循下列原則：
> 一、永續發展與福祉：應兼顧社會公平及環境永續。提供適當之教育及培訓，降低可能之數位落差，
> 　　使國民適應人工智慧帶來之變革。
> 二、人類自主：應以支持人類自主權、尊重人格權等人類基本權利與文化價值，並允許人類監督，
> 　　落實以人為本並尊重法治及民主價值觀。
> 三、**隱私保護與資料治理**：應妥善保護個人資料隱私，尊重企業營業秘密，避免資料外洩風險，
> 　　**並採用資料最小化原則**；同時在符合憲法隱私權保障之前提下，促進非敏感資料之開放及
> 　　再利用。
> 四、資安與安全：人工智慧研發與應用過程，應建立資安防護措施，防範安全威脅及攻擊，確保其
> 　　系統之穩健性與安全性。
> 五、透明與可解釋：人工智慧之產出應做適當資訊揭露或標記，以利評估可能風險…
> 六、公平與不歧視：人工智慧研發與應用過程中，應盡可能避免演算法產生偏差及歧視等風險，
> 　　不應對特定群體造成歧視之結果。
> 七、問責：應確保承擔相應之責任，包含內部治理責任及外部社會責任。

**Article 5 (verbatim, in relevant part):**

> 政府應避免人工智慧之應用，有侵害人民生命、身體、自由或財產，破壞社會秩序、國家安全或
> 生態環境，或偏差、歧視、廣告不實、資訊誤導或造假等違反相關法規之情事。
> 政府應以兒少最佳利益為原則，**人工智慧產品或系統經中央目的事業主管機關會商數位發展部
> 認定為高風險應用者，應明確標示注意事項或警語。**

**Article 6 (verbatim):** 行政院應成立**國家人工智慧戰略特別委員會**，由行政院院長召集…
並訂定**國家人工智慧發展綱領**。…每年至少召開會議一次…幕僚作業由國家科學及技術委員會辦理。

**Article 11(1) (verbatim)** — an innovation-favouring interpretive rule worth flagging in a
compliance context:

> 相關法規之解釋與適用，如與其他法規扞格，**在符合本法第四條基本原則之前提下，以促進新技術
> 與服務之提供為優先原則**。

*Gloss:* Where AI-related rules conflict, the Act directs that **promotion of new technology and
services is the priority**, provided the Art. 4 principles are met. Facial recognition is not
regulated by name.

*Note on the 2023–2025 drafting history:* the moda release confirms the NSTC drafted from 2024 with
a 113.07.15 (2024-07-15) draft pre-announcement and moda took over in 2025. **I could not verify any
specific "facial recognition clause was dropped" claim from a primary source** — what is verifiable
is that the *enacted* text contains none. See §6.

## 4.3 The policy gap is officially acknowledged **[P]**

The Legislative Yuan's own research service (report No. 1815, Nov 2025) recommends that Taiwan
**issue a 《公務機關運用人臉辨識指引》** (Guidelines on Government Agencies' Use of Facial
Recognition) and consider a **biometric-data protection act**. Its recommendation 二 is
「建議**儘速發布**《公務機關運用人臉辨識指引》」 — i.e. as of Nov 2025 **no such guideline had
been issued.**

## 4.4 NCC / 行政院 / 國發會 **[U — could not verify a regulatory position]**

- **NCC**: the only relevant item found is a technical explainer,
  「指紋或是人臉？一機在手猜猜我是誰 電信行動身分認證機制簡介」,
  NCC NEWS Vol. 14 No. 1 (Feb 2020), https://newsweb.ncc.gov.tw/202002/ch1.html —
  **technical/educational, not a regulatory position on facial recognition.**
- **行政院**: no Executive Yuan guideline or draft rule specifically on facial recognition was
  verified. The 立法院 report's recommendation implies none exists.
- **國發會 (NDC)**: the NDC appears only as the body that repealed 函釋 `1000014276` in 2019
  (see §1.2). **No NDC facial-recognition policy was verified.**

---

# 5. 個人資料保護委員會 (PDPC) AND ITS 籌備處

## 5.1 Status: still a **籌備處** (Preparatory Office), not yet a commission **[P]**

`https://www.pdpc.gov.tw/` renders the site title **「個人資料保護委員會籌備處」**. As of the
research date, the Commission has **not** been formally established and no commissioners' site
branding is live.

Statutory basis for the eventual commission — 個人資料保護法 第 1-1 條 (verbatim):

> 本法之主管機關為**個人資料保護委員會**。

Transitional arrangement — 第 51-1 條第 1 項 (verbatim):

> 第二十二條第一項、第三項至第七項、第二十三條至第二十六條、第四十七條至第五十條所定對
> 非公務機關之監督管理事項，**於主管機關成立之日起六年內**，由主管機關報請行政院公告一定
> 範圍之非公務機關，仍由中央目的事業主管機關或直轄市、縣（市）政府管轄。

*Gloss:* For **six years from the establishment of the Commission**, supervision of a defined set of
non-public agencies remains with the central industry competent authorities / local governments.
**This means that until the Commission is stood up and the six-year clock runs, sector regulators
remain the practical enforcers for most private-sector camera/CCTV operators.**

## 5.2 PDPA amendment version and Article 51's stability **[P]**

From the statute appendix reproduced inside judgment `TPDV,114,國更一,1,20251027,1` and
`TNDV,114,小上,54,20260724,1` (the Judicial Yuan system reproduces the version history):

- **第 51 條（同民國 99 年 05 月 26 日）** — **Article 51 has NOT been amended since 2010.**
  This is significant: the Art. 51(1)(1) home/personal-activity exemption is a **15-year-old,
  unamended provision**.
- 第 41 條（民國 114 年 11 月 11 日修正；**尚未施行**）— criminal penalty provision amended
  2025-11-11, **not yet in force**.
- 第 53 條（民國 114 年 11 月 11 日）— the 特定目的/類別 catalogue duty moved from 法務部 to the
  **主管機關** (i.e. the PDPC).
- 第 51-1 條 and 第 53-1 條 refer to 「本法中華民國**一百十四年十月十七日**修正之條文」,
  indicating the Legislative Yuan passed the amendment on **2025-10-17** and the President
  promulgated it on **2025-11-11**.

## 5.3 PDPC/籌備處 published materials **[S]** — regulation pre-announcement (Jan 2026)

**個資籌法字第1140400391號函, 115 年 1 月 22 日 (2026-01-22)** — the Preparatory Office
pre-announced amendments to the PDPA Enforcement Rules and three new subordinate regulations:

> 有關個人資料保護委員會籌備處預告修正「**個人資料保護法施行細則**」部分條文，並預告訂定
> 「**個人資料檔案安全維護管理辦法**」、「**個人資料事故通知通報及應變辦法**」、
> 「**個人資料保護長及相關人員職掌職能條件及訓練辦法**」等 3 項子法草案

Sources (secondary relays of the primary 函):
- 中華民國會計師公會全國聯合會:
  https://www.roccpa.org.tw/news/more_nomal?id=ceb9ebad5957400c8f84859f75b39b15
  (發佈日期 2026-02-24; attachment `個資籌法字第1140400391號.pdf`, 1653kb)
- 理律法律事務所 (Lee and Lee) newsletter:
  https://mx4.leeandli.com/TW/NewslettersDetail/7584.htm
- lawbank 法規草案 entry dated 2026-01-22:
  https://www.lawbank.com.tw/news/NewsContent.aspx?nid=212046.00

**Could not verify**: I could not retrieve the PDPC's own copy of this announcement. `pdpc.gov.tw`
serves a JavaScript single-page application — every path (`/`, `/News`, `/About`, `/Laws`, …)
returns an identical 126,967-byte shell, and both `/Search?q=人臉辨識` and `/Search?q=監視`
returned only the shell with no server-rendered results. **No PDPC-specific 函釋, 指引 or 新聞稿
on 人臉辨識 or 監視錄影 could be verified.** See §6.

---

# 6. WHAT I SEARCHED FOR BUT COULD **NOT** FIND / VERIFY

Explicitly reporting these so they are not mistaken for findings:

1. **`法律字第10203501250號`** — MOJ 發文文號 lookup returns「查無資料」. **Likely non-existent.**
2. **`法律字第10103106030號` on surveillance** — the number is real but concerns 神明會 /
   地籍清理條例, **not** surveillance. The briefing premise was wrong.
3. **Any 法務部 函釋 on 人臉辨識** — MOJ 行政函釋 database returns **0** for both `人臉` and
   `人臉辨識`. If a report cites one, it is fabricated.
4. **A 法務部 函釋 specifically about an individual's home CCTV pointed at a neighbour** — none found.
   The closest authority is `10203502790號` 問題三, which is framed around 「大樓或宿舍監視錄影器」
   and 「為保障其自身或居家權益」.
5. **個人資料保護法施行細則 definition of 特徵 / 生物特徵 / 指紋** — verified **absent**
   (0 occurrences of each term in the full Enforcement Rules text).
6. **《公務機關運用人臉辨識指引》** — recommended by the 立法院 法制局 in Nov 2025 but **not
   issued** as of the research date.
7. **The `(105年)法務部編印個人資料保護法規及參考資料彙編` PDF** — the landing page exists
   (https://www.moj.gov.tw/2204/2528/2529/2545/12806/) but the direct PDF/document link could not
   be resolved via plain HTTP. The equivalent content (a MOJ training deck restating the 函釋) was
   obtained instead at https://www.ilrc.edu.tw/var/file/0/1000/img/7/1020723.pdf.
8. **PDPC / 籌備處 press releases and 函釋 on 人臉辨識 or 監視錄影** — `pdpc.gov.tw` is a JS SPA;
   its search and news results could not be retrieved by plain HTTP. **Unverified.** (The Jan 2026
   Enforcement Rules pre-announcement was verified only via secondary relays.)
9. **A criminal conviction (刑法第315條之1) for installing a home CCTV camera aimed at a neighbour**
   — not found. The nearest conviction involved a **phone flashlight**, not a camera.
10. **社會秩序維護法 cases on surveillance cameras** — **not searched** (out of remaining budget).
    Flagged as an open question.
11. **新北市政府工務局 112.05.11 新北工寓字第1120865722號函 and 113.03.14 新北工寓字第1130473350號函**
    (cited by 士林地院 114訴1489 as saying 「自宅門前裝設監視攝影設備屬通常使用方式」) — **could
    not retrieve the primary text.** I did retrieve two *different* 新北 函 numbers
    (`北府工使字第1000127444號`, `新北府工寓字第1041320591號`) which are about **delegation of
    authority**, not cameras. Treat the "usual use" proposition as **[U]** despite the court citing it.
12. **"The AI Basic Act dropped a facial-recognition ban"** — **could not verify** from primary
    sources. What *is* verified: the enacted text has 0 mentions of 人臉/生物特徵/辨識. The
    drafting-history claim should not be asserted without a primary citation.
13. **NCC / 行政院 / 國發會 facial-recognition policy documents** — **could not verify any.** Only
    an NCC technical explainer (NCC NEWS Feb 2020).
14. **The underlying judgment behind the lawbank headline 「虹膜與指紋同具高度人別辨識功能 仍受
    個資法保障」 (2026-03-09)** — headline seen, judgment not retrieved. **[U]**

---

# 7. BOTTOM LINE FOR THE COMPLIANCE REPORT

1. **The only authoritative 法務部 函釋 on point is `法律字第10203502790號` (102.03.27).** It says a
   natural person acting **for personal/family purposes — e.g. to protect their own or their
   household's interests — is exempt under PDPA Art. 51(1)(1)**. The exemption is **purpose-based,
   not location-based**.
2. **The exemption is NOT a defence to civil liability.** The same 函釋 (問題一.2) expressly says
   Civil Code Arts. 18, 184 and 195 remain available. Neighbour-camera disputes do produce
   **removal injunctions**, but the reported damages are **not** privacy awards across the board:
   士林地院 114訴1489 = removal + **NT$10,000 each** (privacy tort, proportionality);
   新北地院 114訴1029 = removal on **property grounds** (Civil Code Art. 767(1) mid, Art. 821 —
   filming equipment on common property without the co-owners' consent), with the **privacy claim
   rejected** (the judgment holds a common corridor/stairwell carries no reasonable expectation of
   privacy) and the **NT$80,000 awarded for noise disturbing 住居安寧**, not for the camera.
   **Do not cite 114訴1029 as a privacy-tort award.**
3. **A shared residential corridor does NOT automatically carry a reasonable expectation of
   privacy, and saying so is the safer reading.** 士林地院 114訴1489 recognises it for a
   systematic/24-7 corridor installation; 新北地院 114訴1029 holds the opposite for a
   common stairwell ("自不存有可以合理期待之隱私權"). **The practically important consequence is
   that removal does not require a privacy holding at all** — the property-law route (Art. 767,
   Art. 821) is independent of it. Semi-open areas visible from shared passages likewise carry no
   such expectation (臺南 114簡上242), and outcomes are fact-sensitive (same parties in 新北 won in
   2014 and lost in 2026).
4. **Proportionality is the decisive test**: filming must be justified by a real interest and must
   be the least intrusive means (士林 114訴1489 — audio-only would have sufficed).
5. **Cameras on common-property walls need community authorisation** (公寓大廈管理條例 §8(1) +
   規約): 新竹地院 114簡上65. A management committee is a **非公務機關** under the PDPA, and
   **neither 規約 nor a committee instruction is "法律明文規定"** for Art. 19(1)(1):
   法務部 `10603505040號`.
6. **Facial data is NOT 特種個資.** PDPA Art. 6 lists only 病歷/醫療/基因/性生活/健康檢查/犯罪前科.
   Facial images and templates fall under Art. 2(1) ordinary personal data (via 「特徵」 /
   「其他得以直接或間接方式識別該個人之資料」). The Enforcement Rules define nothing. The
   **立法院 法制局 (Report No. 1815, Nov 2025) has recommended amending Arts. 2 and 6 to add
   「生物特徵」 — but those amendments are NOT law.**
7. **The AI Basic Act is law** (passed 2025-12-23; promulgated 2026-01-14; NSTC is the competent
   authority) **and says nothing about facial recognition or biometrics.** Art. 4(3) privacy/
   data-governance and data-minimisation principles and Art. 5's high-risk labelling duty are the
   only handles; Art. 11(1) biases interpretation **toward** enabling new technology.
8. **Taiwan has no facial-recognition-specific regulation.** The gap is officially acknowledged by
   the Legislative Yuan's own research service.
9. **The PDPC is still a 籌備處.** PDPA Art. 51-1 gives a **six-year transitional period** from the
   Commission's establishment during which sector regulators keep supervising most non-public
   agencies. The PDPC did pre-announce Enforcement Rules amendments and three subordinate
   regulations on **2026-01-22** (`個資籌法字第1140400391號`).
