# Clothing-Change ReID (CC-ReID) and the Limits of ReID as an Identity Check

*Standalone supporting evidence for §B5–B6 of `PAD_AND_REID_RESEARCH_REPORT.md`. Every number sourced from a primary source; gaps marked UNVERIFIED.*

## 1. Core claim: ReID matches clothing/soft biometrics, not identity

### 1.1 Datasets, sizes, protocols

**PRCC** — Yang, Wu & Zheng, *Person Re-identification by Contour Sketch under Moderate Clothing Change*, IEEE TPAMI, DOI [10.1109/TPAMI.2019.2960509](https://doi.org/10.1109/TPAMI.2019.2960509). [Official project page](https://isee-ai.cn/~yangqize/clothing.html): **33,698 images, 221 identities**. *"Each person in Cameras A and B is wearing the same clothes, but the images are captured in different rooms. For Camera C, the person wears different clothes, and the images are captured in a different day."* Standard eval split: 71 test IDs / 3,384 gallery / 7,416 query → 150 train IDs ([GEFF Table 1](https://arxiv.org/abs/2211.13807)). Three protocols — General, **Clothes-Changing (CC)**, **Same-Clothes (SC)**; under CC *"gallery samples with the same identity and the same clothes are discarded"* ([GEFF §5.1.1](https://arxiv.org/abs/2211.13807)).

> ⚠️ **UNVERIFIED premise:** no ICCV 2021 paper titled *"Person Re-identification on Clothes-Changing"* could be verified; PRCC's own page attributes the dataset to the TPAMI paper. Likewise **"Clothing Change Aware Person Re-identification" (CVPR 2020, Wang et al.) is UNVERIFIED** — the CVPR 2020 clothes-changing dataset paper is **COCAS** ([Yu et al.](https://www.openaccess.thecvf.com/content_CVPR_2020/html/Yu_COCAS_A_Large-Scale_Clothes_Changing_Person_Dataset_for_Re-Identification_CVPR_2020_paper.html)); the ICCV 2021 clothes-status paper is [Huang et al.](https://www.openaccess.thecvf.com/content/ICCV2021/html/Huang_Clothing_Status_Awareness_for_Long-Term_Person_Re-Identification_ICCV_2021_paper.html).

**LTCC** — [Qian et al., ACCV 2020](https://arxiv.org/abs/2005.12633): **17,138 images, 152 IDs, 478 outfits, 12 cameras**, 24 h video over two months. Cloth-change subset 91 persons / 417 outfits / 14,756 images; cloth-consistent 61 IDs / 2,382 images. *"On average, there are 5 different clothes for each cloth-changing person, with the numbers of outfit changes ranging from 2 to 14."* Eval: 75 test IDs / 7,050 gallery / 493 query ([GEFF Table 1](https://arxiv.org/abs/2211.13807)). (The [dataset-release PDF](https://naiq.github.io/images/arxiv2020_LTCC/Restrictions%20for%20The%20Use%20of%20LTCC%20Dataset.pdf) says 17,119 — unresolved 19-image discrepancy.)

**VC-Clothes** — "**Virtually** Changing-Clothes" (NOT "Video-based"): [Wan et al., CVPRW 2020](https://arxiv.org/abs/2003.04070) / [official page](https://wanfb.github.io/dataset.html): **512 IDs, 4 scenes (cameras), ~9 images/scene/ID, 19,060 images**, 256 train / 256 test IDs, plus a real subset (28 IDs, 4,324 images). Game-engine rendered. Eval: 256 IDs / 8,591 gallery / 1,020 query ([GEFF Table 1](https://arxiv.org/abs/2211.13807)).

### 1.2 The quantitative drop (same clothes vs different clothes)

| Benchmark / protocol | Method | Rank-1 | mAP | Source |
|---|---|---|---|---|
| Market-1501 (same-domain) | BoT ResNet50 | 94.5 | 85.9 | [Luo et al. Table 1](https://arxiv.org/abs/1903.07071) |
| Market-1501 (same-domain) | `osnet_x1_0` | 94.2 | 82.6 | [TorchReID Model Zoo](https://kaiyangzhou.github.io/deep-person-reid/MODEL_ZOO.html) |
| LTCC **Standard** | OSNet | 67.86 | 32.14 | [LTCC Table 1](https://arxiv.org/abs/2005.12633) |
| LTCC **Cloth-changing** | OSNet | **23.92** | **10.76** | [LTCC Table 1](https://arxiv.org/abs/2005.12633) |
| LTCC Cloth-changing | ResNet-50 / PCB / CESD | 20.08 / 23.52 / 26.15 | 9.02 / 10.03 / 12.40 | [LTCC Table 1](https://arxiv.org/abs/2005.12633) |
| PRCC **Same-Clothes** | PCB | 99.8 | 97.0 | [GEFF Table 3](https://arxiv.org/abs/2211.13807) |
| PRCC **Clothes-Changing** | PCB | **41.8** | **38.7** | [GEFF Table 3](https://arxiv.org/abs/2211.13807) |
| PRCC SC → CC | HACNN | 82.5 → 21.8 | – | [GEFF Table 3](https://arxiv.org/abs/2211.13807) |
| PRCC SC → CC | CAL / CCFA (CC-specific) | 100 → 55.2 / 99.6 → 61.2 | 99.8 → 55.8 / 98.7 → 58.4 | [GEFF Table 3](https://arxiv.org/abs/2211.13807) |
| LTCC Clothes-changing | CAL / CCFA | 40.1 / 45.3 | 18.0 / 22.1 | [GEFF Table 3](https://arxiv.org/abs/2211.13807) |
| PRCC, same training, two protocols | "Original" | – | **SC 99.1 vs CC 45.4** | [Li et al. Table 1](https://arxiv.org/abs/2404.12611) |

Best CC-specialised models still lose **~35–45 mAP** between the same-clothes and different-clothes halves of the *same* benchmark. CAL's numbers are as compiled in GEFF (CVF PDFs were unreachable in this session) — treat as GEFF-compiled.

### 1.3 Direct evidence clothing drives the match

- PRCC project page: models are *"heavily relying on color appearance and thus they are inclined to match a person to another person wearing similar clothes."*
- LTCC abstract: *"A discriminative feature representation learned by existing deep Re-ID models is thus dominated by the visual appearance of clothing."*
- **Cleanest ablation:** relabel identities *by their clothes* → PRCC **SC mAP 99.1 → 99.9 while CC mAP collapses 45.4 → 27.8 (−17.6)**; adding clothes-changing pairs does the reverse (CC → 61.7, SC → 89.4). Authors: the objectives conflict *"because standard ReID places importance on clothing as a distinguishing factor"* ([Li et al. §1, Table 1](https://arxiv.org/abs/2404.12611)).
- GEFF: *"clothing-related features are often dominant features in the data"* / *"clothes are often the most dominant features."*
- CSCI (ICCV 2025): *"strong correspondence between learned color embeddings and clothing attributes, validating color as an effective proxy when explicit clothing labels are unavailable"* ([arXiv 2507.07230](https://arxiv.org/abs/2507.07230)).
- **Uniform-bias ablation (all IDs in identical uniforms): UNVERIFIED** — no primary source found running that controlled experiment. Nearest primary statements: LTCC notes people *"will wear the same outfit or at least keep part of the outfit unchanged (e.g., shoes)… The network thus receives a mixed signal regarding what information is discriminative"*; PRCC notes the data *"includes many persons wearing similar clothing."*
- **Hair/body-shape/clothing factor ablation: UNVERIFIED.** Proxy: LTCC's shape-only model scores 71.39/34.31 on LTCC *standard* but only 26.15/12.40 on *cloth-changing*; parsing-based ResNet-50 19.87/6.64 → 7.51/3.75 ([Table 1](https://arxiv.org/abs/2005.12633)).

## 2. Single-camera "re-appearance" = tracking, not ReID

ReID is *defined* as cross-camera: *"retrieving a person of interest across multiple **non-overlapping** cameras"* ([Ye et al., TPAMI 2021](https://arxiv.org/abs/2001.04193)); *"match people appearing in different **non-overlapping** camera views"* ([OSNet ICCV'19](https://arxiv.org/abs/1905.00953)); *"different locations and times monitored by a distributed camera network"* ([LTCC](https://arxiv.org/abs/2005.12633)).

The single-camera analogue is MOT: estimating boxes *and identities within a video*, with *"abrupt appearance changes and severe object occlusions"* as core challenges ([Luo et al.](https://arxiv.org/abs/1409.7618); [MOTChallenge](https://arxiv.org/abs/1504.01942)). Within a camera, association is dominated by motion/spatial continuity: **ByteTrack** associates *"almost every detection box"* with **no ReID network** and achieves **80.3 MOTA / 77.3 IDF1 / 63.1 HOTA on MOT17 test at 30 FPS on one V100** ([ByteTrack](https://arxiv.org/abs/2110.06864)); appearance is an optional add-on — **DeepSORT** *"integrates appearance information to improve the performance of SORT"* using *"a deep association metric on a large-scale person re-identification dataset"*, cutting ID switches by **45%** ([Wojke et al.](https://arxiv.org/abs/1703.07402)); appearance is likewise auxiliary in [FairMOT](https://arxiv.org/abs/2004.01888).

**Answer:** with one fixed camera, "same person re-appearing" is overwhelmingly handled by tracking (temporal/spatial continuity); appearance ReID matters only at track (re)initialisation or across long gaps, where it is as fragile as §1/§3 show. All standard CC-ReID benchmarks are multi-camera (PRCC 3, VC-Clothes 4, LTCC 12 — all verified), and **no dedicated single-camera appearance-ReID benchmark was found (UNVERIFIED that one exists)**.

## 3. Domain gap: cross-dataset performance collapses

Official [TorchReID Model Zoo](https://kaiyangzhou.github.io/deep-person-reid/MODEL_ZOO.html) numbers (Rank-1 (mAP), 256×128, no target data used):

| Setting | Model | Rank-1 (mAP) |
|---|---|---|
| Market1501 → DukeMTMC-reID | `osnet_ibn_x1_0` / `osnet_ain_x1_0` | 48.5 (26.7) / 52.4 (30.5) |
| DukeMTMC-reID → Market1501 | `osnet_ibn_x1_0` / `osnet_ain_x1_0` | 57.7 (26.1) / 61.0 (30.6) |
| MSMT17 → Market / → Duke | `osnet_x1_0` | 66.6 (37.5) / 66.0 (45.3) |
| D+M+C → MSMT17 (multi-source DG) | `osnet_x1_0` / `osnet_ain_x1_0` | 33.2 (12.6) / 40.2 (16.2) |
| *same-domain reference* | `osnet_x1_0` | Market 94.2 (82.6) · Duke 87.0 (70.2) · MSMT17 74.9 (43.8) |

Cross-domain mAP ≈ **1/3 of in-domain or worse** (26.7 vs 70.2 on Duke). Independently, Market→Duke direct transfer = **Rank-1 27.5 / mAP 15.0**, Duke→Market **47.4 / 21.4** vs 94.5/85.9 in-domain ([Bag of Tricks Table 3](https://arxiv.org/abs/1903.07071)). OSNet TPAMI: *"directly applying a re-ID model trained on a source dataset to an unseen target dataset will typically lead to large performance drops… the learned re-ID features severely overfit the source domain data"* ([arXiv 1910.06827](https://arxiv.org/abs/1910.06827)). Dataset stats ([OSNet Table 2](https://arxiv.org/abs/1905.00953)): MSMT17 = 1,041/3,060/3,060 IDs, 30,248/11,659/82,161 images (train/query/gallery); Market1501 = 751/750/751 IDs, 12,936/3,368/15,913. M3L ([CVPR 2021](https://arxiv.org/abs/2012.00417)) is the standard multi-source meta-learning baseline — **its exact numbers not re-verified (UNVERIFIED)**.

Also verified in the OSNet paper itself (Tables 17/20): Market→Duke `osnet_x1_0` **44.7 R1 / 25.9 mAP**, OSNet-AIN 52.4/30.5; Duke→Market OSNet 52.2/24.0, AIN 61.0/30.6; and **MSMT17 as target: Market1501-trained OSNet-AIN 23.5 R1 / 8.2 mAP** vs 94.2/84.4 in-domain.

## 4. OSNet CPU latency

**No peer-reviewed or vendor-published CPU latency/FPS for OSNet exists — CPU performance is UNVERIFIED in the literature.** What *is* published:

- **Complexity (primary, 256×128):** `osnet_x1_0` 2.2 M params / 0.98 GFLOPs; `x0_75` 1.3 M / 0.57; `x0_5` 0.6 M / 0.27; `x0_25` 0.2 M / 0.08 ([Model Zoo](https://kaiyangzhou.github.io/deep-person-reid/MODEL_ZOO.html)); ICCV'19 Table 1: `x1_0` 2.2 M params / 978.9 M mult-adds, standard-conv variant 6.9 M / 3,384.9 M ([OSNet](https://arxiv.org/abs/1905.00953)). **Neither OSNet paper reports latency or FPS.**
- **GPU (community, official issue tracker):** all OSNet widths **~30 ms/image at batch_size 1 on NVIDIA M60** (CUDA 10.2) vs **~4 ms for ResNet-18** at similar FLOPs — *"nearly 10x slower"*; caveat: that timing loop used `torch.rand(1,3,128,128)`, a non-standard input size ([issue #324](https://github.com/KaiyangZhou/deep-person-reid/issues/324)). Owner attributes cost to *"the multi-stream design"* ([comment](https://github.com/KaiyangZhou/deep-person-reid/issues/324#issuecomment-606763191)).
- **CPU (community, same thread):** *"opencv + cuda, one image is 140ms, cpu is 50ms per image, tensorRT is 540ms per image. gpu: gtx1060 6G, cpu: intel i5 6400"* → **~50 ms/image (≈20 FPS) on Intel i5-6400** ([comment 687179273](https://github.com/KaiyangZhou/deep-person-reid/issues/324#issuecomment-687179273)). Not a controlled benchmark: model variant, input resolution, precision, backend build and thread count unspecified.
- **Edge (vendor):** Qualcomm AI Hub OSNet page — 256×128, checkpoint `osnet_x1_0_market_256x128_…`, 2.68 M params incl. classifier, 8.69 MB float / 3.57 MB w8a8 — but per-device latency fields are JS-rendered and were **not retrievable (UNVERIFIED)**; the [model repo README](https://github.com/quic/ai-hub-models/blob/main/src/qai_hub_models/models/osnet/README.md) publishes no numbers either.
- The widely-circulated "OSNet (x0.25) ~50 ms/image CPU batch 1" appears only in AI-generated docs ([DeepWiki/BoxMOT](https://deepwiki.com/mikel-brostrom/boxmot/1.4-performance-modes:-motion-only-vs-motion+appearance)), not in the [BoxMOT README](https://github.com/mikel-brostrom/boxmot) → **UNVERIFIED as a primary measurement**.
- **STMicroelectronics publishes int8 OSNet latency on MCUs** — see §B4 of the main report (0.25: 495 ms on one Cortex-M7; 7.22 ms on an STM32N6 NPU).

**Measurement needed (and performed in §B4 of the main report):** model (`x1_0` vs `x0_25`), single 256×128 crop, batch 1, runtime (PyTorch/ONNX Runtime/OpenVINO/OpenCV DNN), precision (fp32/fp16/int8), thread count, warm-up iterations, CPU SKU.

---

**Source-access log.** Fetched OK: isee-ai.cn (PRCC), arXiv 2005.12633 + ar5iv, wanfb.github.io, arXiv 2003.04070, 2211.13807, 2404.12611, 2507.07230, 1903.07071, 1905.00953, 1910.06827, 2001.04193, 2110.06864, 1703.07402, 1409.7618, TorchReID docs (index, Model Zoo), GitHub REST API. Blocked/failed: all `openaccess.thecvf.com` fetches, dl.acm.org, dblp.org (bot wall), Semantic Scholar API (429) — so CVF-only papers (COCAS, CAL) and M3L numbers are cited by link but not number-verified.
