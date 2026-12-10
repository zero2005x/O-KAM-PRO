# Clothing-Change ReID (CC-ReID) and the Limits of ReID as an Identity Check

Citation-backed notes. Every number below is quoted from the linked source; anything I could not confirm from a primary source is marked **UNVERIFIED**.

## 1. Core claim: ReID matches clothing/soft biometrics, not identity

### 1.1 Dataset provenance, sizes, and protocols

**PRCC** — introduced by Yang, Wu & Zheng, *Person Re-identification by Contour Sketch under Moderate Clothing Change*, IEEE TPAMI, DOI [10.1109/TPAMI.2019.2960509](https://doi.org/10.1109/TPAMI.2019.2960509). The [official project page](https://isee-ai.cn/~yangqize/clothing.html) states: **33,698 images, 221 identities**; "Each person in Cameras A and B is wearing the same clothes, but the images are captured in different rooms. For Camera C, the person wears different clothes, and the images are captured in a different day." The standard evaluation split is 71 test IDs / 3,384 gallery / 7,416 query, i.e. 150 training IDs ([GEFF, Table 1](https://arxiv.org/abs/2211.13807)), with three protocols — **General**, **Clothes-Changing (CC)**, **Same-Clothes (SC)**; under CC, "gallery samples with the same identity and the same clothes are discarded" ([GEFF §5.1.1](https://arxiv.org/abs/2211.13807)).

> ⚠️ **UNVERIFIED premise:** the task brief attributes PRCC to an ICCV 2021 paper titled "Person Re-identification on Clothes-Changing". I could not verify that paper exists. PRCC's own project page attributes the dataset to the TPAMI paper above, and an [arXiv advanced search for 2021](https://arxiv.org/search/advanced?advanced=&terms-0-operator=AND&terms-0-term=clothes+changing+person+re-identification&terms-0-field=all&date-filter_by=date_range&date-from_date=2021-01-01&date-to_date=2021-12-31&date-date_type=submitted_date&size=50) returns 7 papers, none introducing PRCC. Likewise **"Clothing Change Aware Person Re-identification" (CVPR 2020, Wang et al.) is UNVERIFIED** — the CVPR 2020 clothes-changing dataset paper is COCAS ([Yu et al.](https://www.openaccess.thecvf.com/content_CVPR_2020/html/Yu_COCAS_A_Large-Scale_Clothes_Changing_Person_Dataset_for_Re-Identification_CVPR_2020_paper.html)); the ICCV 2021 clothes-status paper is [Huang et al.](https://www.openaccess.thecvf.com/content/ICCV2021/html/Huang_Clothing_Status_Awareness_for_Long-Term_Person_Re-Identification_ICCV_2021_paper.html).

**LTCC** — [Qian et al., ACCV 2020](https://arxiv.org/abs/2005.12633): **17,138 images, 152 identities, 478 outfits, 12 cameras**, 24 h of video over two months; cloth-change subset = 91 persons / 417 outfits / 14,756 images, cloth-consistent subset = 61 IDs / 2,382 images; "On average, there are 5 different clothes for each cloth-changing person, with the numbers of outfit changes ranging from 2 to 14." Eval split: 75 test IDs / 7,050 gallery / 493 query ([GEFF Table 1](https://arxiv.org/abs/2211.13807)). *(The [dataset-release PDF](https://naiq.github.io/images/arxiv2020_LTCC/Restrictions%20for%20The%20Use%20of%20LTCC%20Dataset.pdf) says 17,119 images — a 19-image discrepancy vs the paper; unresolved.)*

**VC-Clothes** — "**Virtually** Changing-Clothes" (not "Video-based"): [Wan et al., CVPRW 2020](https://arxiv.org/abs/2003.04070) / [official page](https://wanfb.github.io/dataset.html): **512 identities, 4 scenes (cameras), ~9 images/scene per identity, 19,060 images**, split 256 train / 256 test IDs, plus a real subset (28 IDs, 4,324 images); rendered with a game engine. Eval split 256 IDs / 8,591 gallery / 1,020 query ([GEFF Table 1](https://arxiv.org/abs/2211.13807)).

### 1.2 The quantitative drop (same clothes vs. different clothes)

| Benchmark / protocol | Method | Rank-1 | mAP | Source |
|---|---|---|---|---|
| Market-1501 (same-domain) | BoT baseline ResNet50 | 94.5 | 85.9 | [Luo et al., Table 1](https://arxiv.org/abs/1903.07071) |
| Market-1501 (same-domain) | osnet_x1_0 | 94.2 | 82.6 | [TorchReID Model Zoo](https://kaiyangzhou.github.io/deep-person-reid/MODEL_ZOO.html) |
| LTCC **Standard** | OSNet | 67.86 | 32.14 | [LTCC Table 1](https://arxiv.org/abs/2005.12633) |
| LTCC **Cloth-changing** | OSNet | **23.92** | **10.76** | [LTCC Table 1](https://arxiv.org/abs/2005.12633) |
| LTCC Cloth-changing | ResNet-50 / PCB / authors' CESD | 20.08 / 23.52 / 26.15 | 9.02 / 10.03 / 12.40 | [LTCC Table 1](https://arxiv.org/abs/2005.12633) |
| PRCC **Same-Clothes** | PCB | 99.8 | 97.0 | [GEFF Table 3](https://arxiv.org/abs/2211.13807) |
| PRCC **Clothes-Changing** | PCB | **41.8** | **38.7** | [GEFF Table 3](https://arxiv.org/abs/2211.13807) |
| PRCC SC → CC | HACNN | 82.5 → 21.8 | – | [GEFF Table 3](https://arxiv.org/abs/2211.13807) |
| PRCC SC → CC | CAL / CCFA (CC-ReID-specific) | 100 → 55.2 / 99.6 → 61.2 | 99.8 → 55.8 / 98.7 → 58.4 | [GEFF Table 3](https://arxiv.org/abs/2211.13807) |
| LTCC Clothes-changing | CAL / CCFA | 40.1 / 45.3 | 18.0 / 22.1 | [GEFF Table 3](https://arxiv.org/abs/2211.13807) |
| PRCC, same training, two protocols | "Original" model | – | **SC 99.1 vs CC 45.4** | [Li et al., Table 1](https://arxiv.org/abs/2404.12611) |

So the best CC-specialised models still lose ~35–45 points of mAP between the same-clothes and different-clothes halves of the *same* benchmark. Note that CAL's PRCC numbers as compiled in GEFF are attributed there to CAL's own paper ([Huang et al., ICCV 2021](https://www.openaccess.thecvf.com/content/ICCV2021/html/Huang_Clothing_Status_Awareness_for_Long-Term_Person_Re-Identification_ICCV_2021_paper.html)); I could not open the CVF PDF directly (fetch failed), so treat them as **GEFF-compiled**.

### 1.3 Direct evidence that clothing, not identity, drives the match

- PRCC project page: existing models are "heavily relying on color appearance and thus they are inclined to match a person to another person wearing similar clothes" ([link](https://isee-ai.cn/~yangqize/clothing.html)).
- LTCC abstract: "A discriminative feature representation learned by existing deep Re-ID models is thus dominated by the visual appearance of clothing" ([link](https://arxiv.org/abs/2005.12633)).
- **The cleanest ablation:** relabel every identity *by its clothes* (so clothing becomes the label), retrain, and PRCC **SC mAP rises 99.1 → 99.9 while CC mAP collapses 45.4 → 27.8 (−17.6)**; training that *adds* clothes-changing pairs does the reverse (CC 45.4 → 61.7, SC 99.1 → 89.4). The authors conclude the two objectives conflict "because standard ReID places importance on clothing as a distinguishing factor" ([Li et al., §1, Table 1](https://arxiv.org/abs/2404.12611)).
- GEFF states the premise outright: "clothing-related features are often dominant features in the data" / "clothes are often the most dominant features" ([link](https://arxiv.org/abs/2211.13807)).
- Color alone is a usable proxy for clothing: CSCI (ICCV 2025) reports "a strong correspondence between learned color embeddings and clothing attributes, validating color as an effective proxy when explicit clothing labels are unavailable" ([arXiv 2507.07230](https://arxiv.org/abs/2507.07230)).
- **Uniform-bias ablation (all identities in identical uniforms) — UNVERIFIED.** I found no primary source that runs this controlled experiment. The nearest primary statements: LTCC notes that in the real world "some people will wear the same outfit or at least keep part of the outfit unchanged (e.g., shoes)… The network thus receives a mixed signal regarding what information is discriminative" ([link](https://arxiv.org/abs/2005.12633)); PRCC notes the dataset "includes many persons wearing similar clothing".
- **Hair/body-shape/clothing dominance quantified by a factor ablation — UNVERIFIED** as a controlled study. Proxy evidence: LTCC's shape-only model (pose keypoints + cloth-elimination distillation) scores 71.39/34.31 on LTCC *standard* but only 26.15/12.40 on *cloth-changing*, and parsing-based ResNet-50 scores 19.87/6.64 → 7.51/3.75 ([Table 1](https://arxiv.org/abs/2005.12633)) — i.e. non-clothing cues are far weaker than clothing-based ones.

## 2. Single-camera "re-appearance": a tracking problem, not a ReID problem

ReID is *defined* as cross-camera: "retrieving a person of interest across multiple **non-overlapping** cameras" ([Ye et al., TPAMI 2021](https://arxiv.org/abs/2001.04193)); "match people appearing in different **non-overlapping** camera views" ([OSNet, ICCV'19](https://arxiv.org/abs/1905.00953)); "identifying and associating a person at different locations and times monitored by a distributed camera network" ([LTCC](https://arxiv.org/abs/2005.12633)). The single-camera analogue is multi-object tracking: the canonical MOT review formulates it as estimating boxes *and identities within a video*, with "abrupt appearance changes and severe object occlusions" as the core challenges ([Luo et al.](https://arxiv.org/abs/1409.7618); [MOTChallenge, Milan et al.](https://arxiv.org/abs/1504.01942)).

Within a camera, association is dominated by motion/spatial continuity, not appearance. ByteTrack associates "almost every detection box" using detection-box similarity and a Kalman-filter motion model, with **no ReID network**, and reaches **80.3 MOTA / 77.3 IDF1 / 63.1 HOTA on MOT17 test at 30 FPS on a single V100** ([ByteTrack](https://arxiv.org/abs/2110.06864)). Appearance ReID is an *optional add-on*: DeepSORT "integrates appearance information to improve the performance of SORT", learning "a deep association metric on a large-scale person re-identification dataset", and reduces identity switches by **45%** ([Wojke et al.](https://arxiv.org/abs/1703.07402)); appearance-based association is likewise an auxiliary branch in FairMOT ([Zhang et al.](https://arxiv.org/abs/2004.01888)).

**Answer:** with one fixed camera, "same person re-appearing" is overwhelmingly handled by tracking (temporal/spatial continuity), and appearance ReID is only meaningful at track (re)initialisation or across long gaps — where it is exactly as fragile as §1 and §3 show. Note also that all standard CC-ReID benchmarks are multi-camera (PRCC 3 cameras, VC-Clothes 4, LTCC 12 — all verified above), so **no dedicated single-camera appearance-ReID benchmark exists; its absence is itself the evidence (UNVERIFIED that any exists).**

## 3. Domain gap: cross-dataset performance collapses

Official cross-domain numbers from the [TorchReID Model Zoo](https://kaiyangzhou.github.io/deep-person-reid/MODEL_ZOO.html) (Rank-1 (mAP), input 256×128, no target data used):

| Setting | Model | Rank-1 (mAP) |
|---|---|---|
| Market1501 → DukeMTMC-reID | osnet_ibn_x1_0 / osnet_ain_x1_0 | 48.5 (26.7) / 52.4 (30.5) |
| DukeMTMC-reID → Market1501 | osnet_ibn_x1_0 / osnet_ain_x1_0 | 57.7 (26.1) / 61.0 (30.6) |
| MSMT17 → Market1501 / → Duke | osnet_x1_0 | 66.6 (37.5) / 66.0 (45.3) |
| D+M+C → MSMT17 (multi-source DG) | osnet_x1_0 / osnet_ain_x1_0 | 33.2 (12.6) / 40.2 (16.2) |
| *Same-domain reference* | osnet_x1_0 | Market 94.2 (82.6) · Duke 87.0 (70.2) · MSMT17 74.9 (43.8) |

Cross-domain mAP is therefore **~1/3 of in-domain mAP or worse** (e.g. 26.7 vs 70.2 on Duke). Independently: training on Market1501 and testing directly on DukeMTMC-reID gives **Rank-1 27.5 / mAP 15.0** in the best "Bag of Tricks" variant, and Duke→Market **47.4 / 21.4** — versus 94.5 / 85.9 in-domain ([Luo et al., Table 3](https://arxiv.org/abs/1903.07071)). OSNet's TPAMI extension states the cause plainly: "directly applying a re-ID model trained on a source dataset to an unseen target dataset will typically lead to large performance drops… the learned re-ID features severely overfit the source domain data" ([arXiv 1910.06827](https://arxiv.org/abs/1910.06827)). Dataset scale for context (both from [OSNet Table 2](https://arxiv.org/abs/1905.00953)): MSMT17 = 1,041/3,060/3,060 IDs and 30,248/11,659/82,161 images (train/query/gallery); Market1501 = 751/750/751 IDs, 12,936/3,368/15,913. M3L ([CVPR 2021](https://arxiv.org/abs/2012.00417)) is the standard memory-based multi-source meta-learning baseline for this setting — **its exact numbers were not re-verified here (UNVERIFIED)**.

## 4. OSNet CPU inference latency

**No peer-reviewed or vendor-published CPU latency/FPS for OSNet was found — CPU-specific performance is UNVERIFIED.** What *is* published:

- **Complexity (primary, 256×128 input):** osnet_x1_0 = 2.2 M params / 0.98 GFLOPs; x0_75 = 1.3 M / 0.57; x0_5 = 0.6 M / 0.27; x0_25 = 0.2 M / 0.08 ([TorchReID Model Zoo](https://kaiyangzhou.github.io/deep-person-reid/MODEL_ZOO.html)). The ICCV'19 paper's Table 1 gives 2.2 M params / 978.9 M mult-adds for x1_0, and 6.9 M / 3,384.9 M for the same architecture with standard convolutions ([OSNet](https://arxiv.org/abs/1905.00953)). Nothing in the ICCV'19 or TPAMI papers reports latency or FPS.
- **GPU (community, official issue tracker):** all OSNet widths take **~30 ms/image at batch_size 1 on an NVIDIA M60 (CUDA 10.2)**, vs **~4 ms for ResNet-18** at similar FLOPs — "nearly 10x slower than ResNet18". Caveat: the timing loop in that report uses `torch.rand(1, 3, 128, 128)`, i.e. a non-standard input resolution ([issue #324](https://github.com/KaiyangZhou/deep-person-reid/issues/324)). The repo owner attributes the cost to "the multi-stream design" ([comment](https://github.com/KaiyangZhou/deep-person-reid/issues/324#issuecomment-606763191)).
- **CPU (community, same thread):** "Test with opencv + cuda, one image is 140ms, cpu is 50ms per image, tensorRT is 540ms per image. gpu: gtx1060 6G, cpu: intel i5 6400" → **~50 ms/image (≈20 FPS) on an Intel i5-6400** ([comment 687179273](https://github.com/KaiyangZhou/deep-person-reid/issues/324#issuecomment-687179273)). This is **not a controlled benchmark**: the model variant, input resolution, precision, backend build and thread count are unspecified, and it is a user report, not a measurement by the maintainers.
- **Edge (vendor):** Qualcomm AI Hub lists OSNet (256×128, checkpoint `osnet_x1_0_market_256x128_…`, 2.68 M params including classifier, 8.69 MB float / 3.57 MB w8a8) and advertises per-device profiling, but the latency fields on [the model page](https://aihub.qualcomm.com/models/osnet) are JS-rendered and were not retrievable → **per-device latency UNVERIFIED**. The [model repo README](https://github.com/quic/ai-hub-models/blob/main/src/qai_hub_models/models/osnet/README.md) likewise publishes no numbers.
- A widely-circulated "OSNet (x0.25) ~50 ms/image CPU, batch 1" figure appears only in AI-generated summary documentation ([DeepWiki/BoxMOT](https://deepwiki.com/mikel-brostrom/boxmot/1.4-performance-modes:-motion-only-vs-motion+appearance)); it is not in the [BoxMOT README](https://github.com/mikel-brostrom/boxmot) and is therefore **UNVERIFIED as a primary measurement**.

**To get a defensible CPU number you must measure it yourself**, stating: model (osnet_x1_0 vs x0_25), single 256×128 crop, batch 1, runtime (PyTorch/ONNX Runtime/OpenVINO/OpenCV DNN), precision (fp32/fp16/int8), thread count, warm-up iterations, and CPU SKU. None of the OSNet papers, the TorchReID README/model zoo, or the Qualcomm AI Hub page currently supplies this.

### Source-access log
Fetched successfully: isee-ai.cn (PRCC), arXiv 2005.12633 + ar5iv, wanfb.github.io (VC-Clothes), arXiv 2003.04070, arXiv 2211.13807, arXiv 2404.12611, arXiv 2507.07230, arXiv 1903.07071, arXiv 1905.00953, arXiv 1910.06827, arXiv 2001.04193, arXiv 2110.06864, arXiv 1703.07402, arXiv 1409.7618, TorchReID docs (index + Model Zoo), GitHub REST API (issues #324, #542; search). Failed/blocked: all `openaccess.thecvf.com` fetches (CVF PDFs/HTML), `dl.acm.org`, `dblp.org` (bot wall), Semantic Scholar API (HTTP 429), TorchReID `raw.githubusercontent.com` and jsDelivr README mirrors (404).
