# Local Open-Source Face Recognition: PAD/Liveness (Topic A) and Person ReID as Fallback (Topic B)

**Scope:** home IP camera, CPU-only (Intel i5-12500H, 6 cores, AVX2, no CUDA). Inputs: (a) 640×360 cloud JPEG event thumbnail (single still), (b) live 2304×1296 P2P stream (multi-frame, low FPS / compression artefacts).

**Verification method.** Every repo fact below was fetched from the GitHub REST API, raw file contents, the HuggingFace API, or arXiv — not from memory. Two ONNX artefacts were downloaded and SHA-256 verified. OSNet and MiniFASNet latencies marked **[MEASURED]** were benchmarked by me on the actual target CPU SKU; everything else is cited. Numbers I could not confirm from a primary source are marked **UNVERIFIED**. I did not invent any benchmark.

**Three premises in the brief were wrong and are corrected inline:**
1. Silent-Face-Anti-Spoofing's README reports **no** SiW / CASIA-FASD / Replay-Attack numbers (§A1.3).
2. `omarsayed7/DeepPixBiS` **no longer exists** — HTTP 404, and the repo is absent from the owner's 50 public repos (§A2).
3. OpenCV's contrib `face` module contains **no** PAD class at all (§A3.5).

---

# Section A — Face Anti-Spoofing / Presentation Attack Detection

## A1. Silent-Face-Anti-Spoofing / MiniFASNet

### A1.1 What it is
[minivision-ai/Silent-Face-Anti-Spoofing](https://github.com/minivision-ai/Silent-Face-Anti-Spoofing) — "silent" (静默) liveness, i.e. **non-cooperative**: no blink/turn-head challenge, a passive decision from a face crop. Per the [README_EN.md](https://github.com/minivision-ai/Silent-Face-Anti-Spoofing/blob/master/README_EN.md), the model is a **multi-scale ensemble**: the face box is expanded by a scale factor (1, 2.7, 4), each crop resized to a fixed 80×80 and scored by a separate MiniFASNet; scores are summed. Training adds an auxiliary **Fourier-spectrum supervision branch** (the paperless claim motivating the design). The bundled detector is **RetinaFace** (Caffe), vendored from InsightFace.

### A1.2 Architecture (from source)
[src/model_lib/MiniFASNet.py](https://github.com/minivision-ai/Silent-Face-Anti-Spoofing/blob/master/src/model_lib/MiniFASNet.py) defines a MobileFaceNet-derived depthwise-separable CNN (`Conv_block`/`Linear_block`/`Depth_Wise`/`Residual`). Four constructors:

| Variant | `keep_dict` | embedding | classes | drop_p | Source comment |
|---|---|---|---|---|---|
| `MiniFASNetV1` | `1.8M` | 128 | 3 | 0.2 | `(80x80) flops: 0.044, params: 0.41` |
| `MiniFASNetV2` | `1.8M_` | 128 | 3 | 0.2 | `(80x80) flops: 0.044, params: 0.43` |
| `MiniFASNetV1SE` | `1.8M` | 128 | 3 | 0.75 | SE blocks (`ResidualSE`) |
| `MiniFASNetV2SE` | `1.8M_` | 128 | **4** | 0.75 | SE blocks |

Note `MiniFASNetV2SE` defaults to `num_classes=4` while the others default to 3 — a real inconsistency if you mix variants. The classifier head is `Linear(512→128) → BatchNorm1d → Dropout → Linear(128→num_classes)`; the README's own table gives MiniFASNetV1 **0.081 GFLOPs / 0.414 M params** and MiniFASNetV2 **0.081 GFLOPs / 0.435 M params**, down from MobileFaceNet's 0.224 G / 0.991 M.

### A1.3 Reported benchmarks — **the SiW/CASIA-FASD/Replay-Attack numbers do not exist**
I read the full [README_EN.md](https://github.com/minivision-ai/Silent-Face-Anti-Spoofing/blob/master/README_EN.md) and [README.md](https://github.com/minivision-ai/Silent-Face-Anti-Spoofing/blob/master/README.md). **There is no evaluation on SiW, CASIA-FASD, Replay-Attack, OULU-NPU, or any named public PAD benchmark.** The *only* performance numbers published anywhere in the repo are:

| Model | FLOPs | Speed | FPR | TPR | Comment |
|---|---|---|---|---|---|
| APK | 84 M | 20 ms | 1e-5 | 97.8% | Open source |
| "High precision model" | 162 M | 40 ms | 1e-5 | **99.7%** | **Private — not released** |

**The test set for these figures is never stated.** They are self-reported vendor figures on an undisclosed (almost certainly in-house) dataset, and the 99.7% row is explicitly *not* open source. The README also warns: *"All the test images must be collected by camera, otherwise it does not conform to the normal scene usage specification, and the algorithm effect cannot be guaranteed"* and *"the robustness of RGB silent living detection depending on camera model and scene, the actual use experience could be different."*

On-device speed is reported only as vendor phone timings: Kirin990 5G 19 ms, Kirin990 23 ms, Qualcomm845 24 ms, Kirin810 25 ms, RK3288 90 ms. **No CPU-desktop figure, no benchmark-dataset accuracy.** I found **no independent peer-reviewed evaluation of MiniFASNet on SiW / CASIA-FASD / Replay-Attack** — treat any such number you encounter as **UNVERIFIED**.

> **Bottom line:** MiniFASNet has **no peer-reviewed paper** and **no published cross-dataset benchmark**. The FLOPs/params table is verifiable from source; the accuracy figures are vendor self-reports on an unnamed test set.

### A1.4 Licence — code **and weights**
- **Code: Apache-2.0.** [LICENSE](https://github.com/minivision-ai/Silent-Face-Anti-Spoofing/blob/master/LICENSE) on `master`; GitHub API reports `spdx_id: Apache-2.0`. Added 2020-06-17 on branch `add-license-1`, merged to `master`.
- **Weights: Apache-2.0, and they are committed directly into the repository** — no separate download, no separate weights licence, no gating. Verified in the git tree:
  - `resources/anti_spoof_models/2.7_80x80_MiniFASNetV2.pth` — 1,849,453 B
  - `resources/anti_spoof_models/4_0_0_80x80_MiniFASNetV1SE.pth` — 1,856,130 B
  - `resources/detection_model/Widerface-RetinaFace.caffemodel` — 1,866,013 B

  Because these blobs sit inside an Apache-2.0 repository, the default reading is that Apache-2.0 covers them. There is **no explicit weights-licence statement** anywhere (a README section granting weights terms does not exist); if legal certainty matters, that is a residual **UNVERIFIED** — but the practical position is far cleaner than InsightFace's (see §A3.6), which is explicitly non-commercial.
  - ⚠️ The vendored **RetinaFace Caffe detector is third-party** (InsightFace). Its own upstream terms are not restated here.
- The companion [Silent-Face-Anti-Spoofing-APK](https://github.com/minivision-ai/Silent-Face-Anti-Spoofing-APK) repo is also Apache-2.0.

### A1.5 Maintenance — effectively abandoned
- **`master` HEAD = `b6d5f04` (2020-08-05)**, commit *"Merge remote-tracking branch 'origin/master'"*. The substantive last change was 2020-07-22 ("fix kernel_size bug").
- The API's `pushed_at: 2023-10-03` is **misleading** — it comes from dormant `dependabot/*` branches, not from `master`.
- **No releases, no tags** (`releases: 0`). 48 open issues. 1,813 stars, 542 forks.
- **≈5.5 years without a `master` commit.** This is a frozen 2020 research drop, not a maintained project.

### A1.6 Downloadability — yes, trivially, and there are better-served ports
Weights are `git clone`-able. Beyond upstream, community/vendor conversions matter for CPU deployment:

| Artefact | Format | Input | Licence | Notes |
|---|---|---|---|---|
| [litert-community/Silent-Face-Anti-Spoofing-LiteRT](https://huggingface.co/litert-community/Silent-Face-Anti-Spoofing-LiteRT) | TFLite/LiteRT, 1,850,744 B | `[1,3,80,80]` NCHW **BGR**, `x/255` | apache-2.0 | MiniFASNetV2 (2.7). Last modified 2026-09-08. **Pi 5 CPU/XNNPACK 4 threads: 2.13 ms p50**; Pixel 8a CPU/XNNPACK: 7.9 ms |
| [garciafido/minifasnet-v2-anti-spoofing-onnx](https://huggingface.co/garciafido/minifasnet-v2-anti-spoofing-onnx) | ONNX opset 11, 1,744,116 B | `(batch,3,80,80)` fp32, **raw 0–255 BGR** | apache-2.0 | **I downloaded and hashed it: `d7b3cd9b…cc7b`** — matches the card. Output `(batch,3)` logits |
| [facenox/face-antispoof-onnx](https://github.com/facenox/face-antispoof-onnx) | ONNX fp32 1,912,594 B / int8 626,197 B | `(batch,3,128,128)` → `(batch,2)` | Apache-2.0 | MiniFASNetV2-**SE**, but **128×128 and 2-class** — not the upstream 80×80 3-class. Its "98.20%" claim is a self-reported README figure (**UNVERIFIED**) |
| [yakhyo/face-anti-spoofing](https://github.com/yakhyo/face-anti-spoofing) | ONNX | 80×80 | Apache-2.0 | `MiniFASNetV2.onnx`, `MiniFASNetV1SE.onnx` in the `weights` release |

**`minivision-ai` has no HuggingFace presence at all** (`api/models?author=minivision-ai` → `[]`). Every HF copy is a community upload. **Upstream ships no ONNX.** Google's own [litert-samples](https://github.com/google-ai-edge/litert-samples/blob/ccb48521814acf2707838b2891bf023d38a38236/compiled_model_api/face_anti_spoofing/silent_face_kotlin_gpu/README.md) repo carries a Silent-Face anti-spoofing sample (pinned commit; the path has since moved on `main`) — an unusually strong third-party endorsement for a 2020 frozen repo.

### A1.7 **[MEASURED]** It runs on a single still, cheaply, on your CPU
I reimplemented the upstream pipeline faithfully (detector → 2.7× face-box crop → 80×80 → MiniFASNetV2 ONNX) and ran it on the repo's **own** sample stills, on this i5-12500H:

| Image | Ground truth | Detection conf | Logits (3-class) | argmax | Verdict | Time |
|---|---|---|---|---|---|---|
| `image_T1.jpg` | REAL | 0.930 | `[-5.86, 7.26, -1.41]` | 1 | REAL ✅ | 4.1 ms |
| `image_F1.jpg` | FAKE | 0.932 | `[-0.90, -1.54, 2.44]` | 2 | FAKE ✅ | 4.3 ms |
| `image_F2.jpg` | FAKE | 0.932 | `[-3.82, -1.93, 5.75]` | 2 | FAKE ✅ | 4.5 ms |

**3/3 correct on single still frames, ~4.2 ms end-to-end per frame including detection and cropping.** This is a *mechanical* demonstration on the author's own curated samples, **not** an accuracy benchmark — n=3, chosen by the authors. Isolated PAD-model cost (ONNX Runtime 1.30, 3 threads): **2.1 ms p50 / 476 FPS** for the 80×80 MiniFASNetV2.

**Class convention confirmed independently three ways:** class **1 = live/real**, classes 0 and 2 = attacks. My run reproduces it; `test.py` uses `if label == 1: "Real Face"`; InsightFace's ONNX metadata pins `liveness_live_class_index=1`. ⚠️ **The garciafido HF card's `[live, print-attack, replay-attack]` ordering line is wrong** — its own preprocessing is consistent with live=1. Do not trust that line.

**Preprocessing gotcha:** upstream `test.py` applies only `ToTensor()` — **no `/255` normalisation**, so the model expects **raw 0–255 BGR** floats. The LiteRT port *does* divide by 255. Getting this wrong yields plausible-looking garbage.

---

## A2. deepPixBiS — **the repo is gone**

**`https://github.com/omarsayed7/DeepPixBiS` returns HTTP 404.** The owner's account exists (`omarsayed7`, 49 public repos) but DeepPixBiS is **not among them** — the repository was deleted or made private. Any tutorial pointing at it is dead. GitHub search surfaces only forks/derivatives, none authoritative.

**The paper is real and the canonical code lives elsewhere:**
- **Paper:** Anjith George, Sébastien Marcel, *"Deep Pixel-wise Binary Supervision for Face Presentation Attack Detection"*, **ICB 2019**, [arXiv:1907.04047](https://arxiv.org/abs/1907.04047) (Idiap Research Institute).
- **Official code:** `https://gitlab.idiap.ch/bob/bob.paper.deep_pix_bis_pad.icb2019` (linked from the paper). ⚠️ **This host timed out on every attempt from this environment** (both HTTPS and the GitLab API, >60 s) — so I could **not verify** the licence of the official implementation. **UNVERIFIED.**

**Architecture (verified from the paper).** A **DenseNet** backbone — the first eight layers (two dense blocks + two transition blocks), ImageNet-initialised — producing a **14×14×384** feature map. A 1×1 conv + sigmoid gives a **pixel-wise binary map**; a fully-connected + sigmoid gives a global binary output. Loss = `λ·L_pixel-wise-binary + (1−λ)·L_binary` with **λ = 0.5**. At inference the **mean of the pixel-wise map is the PAD score** (the global head is training-only). Input: **224×224**, face detected by MTCNN and aligned via SDM five-point landmarks. **Parameter count: not stated in the paper — UNVERIFIED.**

**Still-image capability: YES, by design.** The paper's stated contribution is exactly this: *"A **frame level** CNN based framework is proposed for PAD, which is suitable for practical deployment scenarios since it requires only frames instead of videos"* and *"A single forward pass through the CNN is enough for the PAD decision."* There is **no temporal component**.

**Reported benchmarks (verbatim from the paper's tables):**

*Intra-dataset — Replay-Mobile (grandtest):*
| Method | EER | HTER |
|---|---|---|
| IQM-SVM | 1.2 | 3.9 |
| LBP-SVM | 6.2 | 12.1 |
| **DeepPixBiS** | **0.0** | **0.0** |

*Intra-dataset — OULU-NPU (ACER %):*
| Protocol | DeepPixBiS | Best baseline (FAS-BAS) |
|---|---|---|
| 1 | **0.42** (APCER 0.83 / BPCER 0) | 1.6 |
| 2 | 5.97 | 2.7 |
| 3 (± std) | 11.11 ± 9.40 | 2.9 ± 1.5 |
| **4 (unseen attack)** | **25.00 ± 12.67** | 9.5 ± 6.0 |

*Cross-dataset (HTER %):* **OULU→Replay-Mobile 12.4%; Replay-Mobile→OULU 22.7%.** The authors' own comment on RM→OULU: *"the generalization in RM-OULU testing is poor in general… It is to be noted that the same model achieved nearly perfect separation in the intra testing scenario in Replay Mobile dataset."* That is **0.0% → 22.7% HTER** for the same model on a different dataset.

**Maintenance: dead.** Official code is an Idiap GitLab archive tied to a 2019 paper; the GitHub mirror everyone cites is deleted. **Do not build on this.**

---

## A3. Other open-source PAD options

### A3.1 CDCN — good research, **non-commercial licence**
[ZitongYu/CDCN](https://github.com/ZitongYu/CDCN) (CVPR'20 *"Searching Central Difference Convolutional Networks for Face Anti-Spoofing"*, [arXiv:2003.04092](https://arxiv.org/pdf/2003.04092v1.pdf)). Central Difference Convolution (CDC) + Contrastive Depth Loss (CDL). Won **1st place** (multi-modal) and **2nd place** (single-modal RGB) in the ChaLearn CVPR2020 FAS challenge — those placements are stated in the repo and are the only headline results it publishes. The repo contains code only (`CVPR2020_paper_codes/`, `DC_CDN_IJCAI21.py`, `FAS_challenge_CVPRW2020/`); **no pretrained weights are in the repo** — **UNVERIFIED** whether weights are obtainable at all.

**Licence is the blocker.** The [LICENSE](https://raw.githubusercontent.com/ZitongYu/CDCN/master/LICENSE) file opens with:
> *"It is just for research purpose, and commercial use should be contacted with authors first."*

…followed by an otherwise-MIT body. GitHub classifies it as `NOASSERTION / Other`. **Non-commercial.** Last push 2023-03-27. Uses pseudo-depth auxiliary supervision; single-frame at inference.

### A3.2 Patch-based / ViT PAD — SAFAS, IADG, PatchNet
- **[SAFAS](https://github.com/sunyiyou/SAFAS)** — Sun et al., CVPR 2023, *"Rethinking Domain Generalization for Face Anti-spoofing: Separability and Alignment"*, [arXiv:2303.13662](https://arxiv.org/abs/2303.13662). Built for the **standard 4-dataset cross-dataset protocol** (`O_C_I_to_M`, `O_M_I_to_C`, `O_C_M_to_I`, `I_C_M_to_O` over OULU-NPU, CASIA-FASD, Idiap Replay-Attack, MSU-MFSD), i.e. it exists *because* single-dataset PAD doesn't generalise. **No LICENSE file** (GitHub `license: None`) — legally unusable as-is. Last push 2023-04-12. Requires downloading four datasets and an external helper lib (`ylib`).
- **[IADG](https://github.com/qianyuzqy/IADG)** — Zhou et al., CVPR 2023, *"Instance-Aware Domain Generalization for Face Anti-Spoofing"*, [arXiv:2304.05640](https://arxiv.org/pdf/2304.05640.pdf). Style-transfer-based DG. Config: `image_size: 256`, `depth_map: True` (needs pseudo-depth **for training**), ViT-style `mid_channels: 384`, `style_dim: 384`. Needs **CUDA ≥ 11.7 / PyTorch ≥ 1.13** per its README, and weights are only on Google Drive/Baidu. **No LICENSE file.** Last push 2023-10-19.
- **PatchNet** (survey ref. [101]) — cited in the [FAS survey](https://arxiv.org/abs/2106.14948) among methods *"reaching <5% ACER"* on OULU-NPU Protocol-4. I did not verify a standalone maintained repo. **UNVERIFIED as a deployable artefact.**

All three are **single-frame at inference** (the depth/style branches are training-time supervision), but all are heavy research code, unlicensed or restrictively licensed, and none ships an ONNX.

### A3.3 2025–2026 open-weight PAD models
The category on HuggingFace is **tiny and shallow**. Most-downloaded genuine PAD model found: `litert-community/Silent-Face-Anti-Spoofing-LiteRT` (194 downloads, 2 likes). Top by likes for `liveness`: `Molkaatb/Liveness_Vit` (2), `jdp8/dinov2_Liveness_detection_v2.2.3` (2). Verified-absent (do not cite): **no HF author `minivision-ai`**; **`garciafido/face-anti-spoofing` does not exist** (HTTP 401, matching a deliberate fake-ID control); **`dima806` and `prithivMLmods` publish no PAD models** — only *deepfake/AI-image* detection, a **different threat model** (synthetic media, not a printed photo held to a camera); **Qualcomm and Google publish no liveness models**; `kurob1993/MiniFASNetV2` and `rikurunico/minifasnet-onnx` are **empty stubs**; `LWWZH/Mini-Vision-V1/V2/V3` are **EMNIST character classifiers — a false positive**. A search for `presentation-attack` on HF returns **zero results**.

The one genuinely **video/temporal** open model found is [`vinaybr-0718/Temporal-Face-Liveness-Detection-INT8`](https://huggingface.co/vinaybr-0718/Temporal-Face-Liveness-Detection-INT8) (MIT, MobileNetV3-Small+CBAM → **LSTMCell**, 10 frames, TFLite int8, 1.58 MB) — but it also requires **8 hardware sensor channels** (`[1,10,8]`) that a doorbell camera does not have.

**ONNX availability:** the [ONNX Model Zoo](https://github.com/onnx/models) has **no PAD model** (face content is only `arcface` recognition + `ultraface` detection). All PAD ONNX in the wild is community-converted from MiniFASNet (§A1.6).

### A3.4 Google MediaPipe — **no liveness, but the raw signals exist**
There is **no MediaPipe liveness, anti-spoofing, or "attention" task.** Fetched and grepped: the [face_detector](https://ai.google.dev/edge/mediapipe/solutions/vision/face_detector) and [face_landmarker](https://ai.google.dev/edge/mediapipe/solutions/vision/face_landmarker) pages contain **zero** occurrences of "liveness", "attention", "anti-spoof", or "presentation attack"; a walk of the 5,476-entry `google-ai-edge/mediapipe` tree matched `liveness|antispoof` on **zero paths**.

What **does** exist and is useful: **Face Landmarker** outputs **52 blendshape coefficients**, and the source [face_blendshapes_graph.cc](https://github.com/google-ai-edge/mediapipe/blob/master/mediapipe/tasks/cc/vision/face_landmarker/face_blendshapes_graph.cc) declares **`"eyeBlinkLeft"` (idx 9)** and **`"eyeBlinkRight"` (idx 10)**, plus `eyeSquint*`, `eyeWide*` and eight `eyeLook{Up,Down,In,Out}{Left,Right}` gaze channels. **Google does not market these as liveness** and ships no blink-thresholding or challenge-response logic — you would build the decision yourself. MediaPipe **code and model cards are Apache-2.0** (BlazeFace short/full-range 128×128 fp16; FaceMesh-V2 256×256; Blendshape V2 1×146×2). Note the BlazeFace model card states *"Any form of surveillance or identity recognition is explicitly out of scope and not enabled by this technology."*

### A3.5 OpenCV contrib `face` — **definitively no PAD**
Enumerated at source level: [opencv_contrib modules/face](https://github.com/opencv/opencv_contrib/tree/4.x/modules/face) headers are `bif, face_alignment, facemark, facemarkAAM, facemarkLBF, facemark_train, facerec, mace, predict_collector` — **no `antispoofing.hpp`**, on both 4.x and 5.x. A walk of the entire 3,957-entry contrib 4.x tree for `spoof|liveness|antispoof` → **zero hits**. `opencv/modules/objdetect` contains only `FaceDetectorYN` (YuNet: bbox + 5 landmarks + score, ONNX) — no liveness. GitHub issue search `repo:opencv/opencv_contrib FaceAntiSpoofing` → `total_count: 0`.

**`FaceAntiSpoofing` and `FaceAntiSpoofing::ISPASSIVE` are not OpenCV APIs** — the name comes from third-party TFLite models (e.g. `syaringan357/Android-MobileFaceNet-MTCNN-FaceAntiSpoofing`). Confirmed locally too: on **OpenCV 5.0.0.93** (installed here), `hasattr(cv2,'FaceAntiSpoofing') == False`, `cv2.face` exposes **zero** attributes, and `LBPHFaceRecognizer`/`Facemark` are absent from this wheel. The module's own [README](https://github.com/opencv/opencv_contrib/blob/4.x/modules/face/README.md) is three lines: Eigen Faces, Fisher Faces, LBPH. **OpenCV gives you detection/alignment/recognition and no PAD whatsoever.** Licence Apache-2.0. *(Caveat: `docs.opencv.org` returned HTTP 403 to this environment, so docs pages could not be cross-checked — the raw-source evidence is conclusive regardless.)*

### A3.6 InsightFace 2.0 "liveness addon" — real, single-still, but **non-commercial**
**Documented at** [python-package/docs/liveness.md](https://github.com/deepinsight/insightface/blob/master/python-package/docs/liveness.md). I additionally verified everything below against the **installed `insightface==2.0` package** in this workspace (a primary source), and by downloading the model.

**What it is:** an opt-in **RGB liveness** check run before recognition. The adapter's own docstring: *"80x80 RGB liveness adapter with a fixed aligned-mask input gate."*

**⚠️ Correction to the brief's API guess:** liveness is **not** an `allowed_modules` entry. It is a separate **`addons`** kwarg:
```python
app = FaceAnalysis(name="buffalo_l",
                   allowed_modules=["detection", "recognition"],
                   addons=["liveness"],
                   liveness_mode="normal",       # or "observe"
                   liveness_threshold=0.8)
```
`liveness_mode="normal"` recognises only faces whose liveness is `True`; `"observe"` runs liveness but recognises regardless. Default threshold **0.8**. Omitting `addons` skips download, load and inference entirely. (There is **no** "silent/non-silent" flag in the Python API — "Silent Liveness" is a feature-matrix row of **InspireFace**, the separate C++ SDK in the same monorepo.)

**Input — a single still image is sufficient.** `predict(image, landmarks)` takes one `uint8 HxWx3` **BGR** image plus the detector's **five-point landmarks**, and five-point-aligns to a fixed 80×80 template (destination landmarks `[[32.03,38.06],[47.89,37.98],[40.01,47.08],[33.50,56.36],[46.63,56.29]]`). It rejects crops with **>30% out-of-bounds** area (`MAX_OOB_RATIO = 0.30`) with `status="input_rejected"`. Tensor is **RGB float32 NCHW ÷255**. Output is a single live probability; the code warns *"The ONNX output is already a live probability and must not be passed through another softmax."*

**Downloadable — yes, as a separate "addons" release, *not* inside buffalo_l/antelopev2.** URL from the packaged [`addons/catalog.py`](https://github.com/deepinsight/insightface/blob/master/python-package/insightface/addons/catalog.py):
`https://github.com/deepinsight/insightface-model-addons/releases/download/addons/liveness.onnx`
**I downloaded it: 1,484,006 bytes, SHA-256 `87a9ac1dbb16a61eec212957e5095e62a8769c1e188af9b0198f253302c4afdb` — an exact match to the digest hard-coded in the shipped catalogue.** Installs to `~/.insightface/addons/liveness.onnx`. `buffalo_l/m/s/sc` and `antelopev2` remain unchanged legacy packs **with no liveness component**; `raccoon_s`/`raccoon_l` likewise.

**Architecture — determined from the artefact (no paper exists).** The ONNX carries metadata `liveness_output="live probability"`, `liveness_live_class_index="1"`, `liveness_output_formula="softmax(source_logits, axis=1)[:,1]"`; input `[batch,3,80,80]` fp32, output `[batch]` fp32, 99 nodes, opset 13, produced by `pytorch 2.14.0`. Its top-level module paths (`conv1, conv2_dw, conv_23, conv_3, conv_34, conv_4, conv_45, conv_5, conv_6_dw, conv_6_flatten, conv_6_sep`) are **verbatim MiniFASNet attribute names**, and its 49 ordered conv weight shapes match a known MiniFASNetV2 export (same 360,384 conv params, same `conv6_kernel=(5,5)`), with the `linear(512→128)+bn+prob` head replaced by a fused `512→3` classifier. **So InsightFace's liveness model is a MiniFASNetV2-family model.** *(This is an artefact-level finding; the vendor does not document it.)* **No paper, arXiv ID or citation is referenced anywhere** — **UNVERIFIED / none exists.**

**Licence — the decisive point.** InsightFace splits code and models:
- **Code: MIT**, *"no limitation for both academic and commercial usage."*
- **Models: NON-COMMERCIAL.** The [README](https://github.com/deepinsight/insightface/blob/master/README.md) states the models *"are available for non-commercial research purposes only"* and that *"Both manual-downloading models from our github repo and auto-downloading models with our python-library follow the above license policy."* The [model zoo doc](https://github.com/deepinsight/insightface/blob/master/python-package/docs/model_zoo.md) repeats it. The shipped `model_license.py` encodes this: *"An absent license intentionally means the package falls back to the public non-commercial terms."*
- The addons repo itself has **no LICENSE file**, so whether the addon inherits those terms verbatim is strictly **UNVERIFIED** — but the blanket model statement is the strongest available evidence, and the safe reading is **non-commercial**.

**[MEASURED] CPU cost:** 80×80 ONNX, ONNX Runtime 1.30, 3 threads on this i5-12500H: **3.87 ms p50 / 258 FPS** (min 2.93 ms).

---

## A4. **The critical question: do these work on a single still frame?**

**Mechanically, almost all of them do. That is not the hard part.** The hard part is whether the decision is trustworthy.

| Option | Single still? | Evidence |
|---|---|---|
| **MiniFASNet** (V1/V2/SE) | ✅ **Yes, by design** | Repo ships a still-image `test.py`; **I ran it: 3/3 on stills, ~4.2 ms** (§A1.7). No temporal layer anywhere in `MiniFASNet.py` |
| **DeepPixBiS** | ✅ **Yes, explicitly designed for it** | *"uses only frame level information"*, *"A single forward pass… is enough for the PAD decision"* ([arXiv:1907.04047](https://arxiv.org/abs/1907.04047)) |
| **InsightFace liveness addon** | ✅ **Yes** | Adapter takes one image + 5 landmarks; verified in the installed source (§A3.6) |
| **CDCN / SAFAS / IADG / PatchNet** | ✅ Yes at inference | Depth/style branches are **training-time** supervision only. (IADG config needs `depth_map: True` to *train*, not to infer) |
| **MediaPipe** | ⚠️ Per-frame only | No PAD exists; blendshapes give blink/gaze *coefficients* from stills, but blink logic is inherently temporal |
| **OpenCV contrib face** | ❌ | No PAD at all |
| **`vinaybr-0718/Temporal-Face-Liveness-INT8`** | ❌ **No — 10 frames + 8 sensor channels** | [Model card](https://huggingface.co/vinaybr-0718/Temporal-Face-Liveness-Detection-INT8) |
| **rPPG / heart-rate liveness** | ❌ **No** | Requires seconds of video; not applicable to a still |

So for your **640×360 JPEG event thumbnail**, the still-capable candidates are MiniFASNet, DeepPixBiS, the InsightFace addon, and the ViT research models.

**Expected accuracy on a single still — the honest answer.** There is **no published single-image accuracy figure for MiniFASNet on any named benchmark** (§A1.3), so I cannot give you one and will not invent it. The vendor's 97.8% TPR @ FPR 1e-5 is on an undisclosed test set. For DeepPixBiS the intra-dataset still-image numbers are excellent (0.0% HTER Replay-Mobile; 0.42% ACER OULU Prot-1) — **but the same model scores 25.0% ACER on OULU Protocol-4 (unseen attack) and 22.7% HTER cross-dataset**. The gap between "single still, in-domain" and "single still, your camera, your attacker" is the entire story.

**Additional practical constraint for your 640×360 thumbnail.** The bundled RetinaFace detector in `anti_spoof_predict.py` **downscales** any input with area ≥ 192² before detection: a 640×360 frame is resized to **256×144** for the detection pass. A face 60 px wide in the 640×360 thumbnail becomes **24 px** in that pass — below reliable detection. Upstream `test.py` also hard-rejects any image whose aspect ratio is not exactly 4:3. **A 640×360 (16:9) thumbnail will be rejected outright by upstream `test.py`**, and small-face detection will be unreliable. You would need to swap in a modern detector (YuNet/SCRFD) as I did.

### A4.1 The cross-dataset generalisation collapse — cited
This is the field's best-documented failure mode. Verified primary evidence:

- **DeepPixBiS, same model, same paper:** Replay-Mobile intra **0.0% HTER** → Replay-Mobile→OULU **22.7% HTER**. OULU Prot-1 **0.42% ACER** → OULU **Prot-4 (unseen attack) 25.0 ± 12.67% ACER** ([arXiv:1907.04047](https://arxiv.org/abs/1907.04047)).
- **The FAS survey** (Yu, Qin, Li, Zhao, Lei, Zhao, *"Deep Learning for Face Anti-Spoofing: A Survey"*, **TPAMI**, [arXiv:2106.14948](https://arxiv.org/abs/2106.14948)) states plainly for the cross-dataset protocol: *"when trained on Replay-Attack and tested on CASIA-MFSD, most deep models perform poorly (**>20% HTER**) due to the serious lighting and camera resolution variations."* With multi-source DG training, the best methods reach **SSDG 10.44%** and **SSAN 10.00% HTER** — i.e. state of the art on *unseen domains* is ~10% error, versus <5% ACER in-domain. The survey's framing: *"the trained models easily overfit on several specific domains and attack types, and are vulnerable to unseen domains and unknown attacks."*
- The survey defines four protocols; the two that matter here are **cross-dataset intra-type** (unseen camera) and **cross-dataset cross-type** (unseen camera *and* unseen attack) — your exact situation, and the worst-performing cells.

> ⚠️ **I could not verify the specific "~50% AUC / near-chance" figure stated in the brief.** No primary source I fetched reports AUC collapsing to 0.5 on cross-dataset PAD. What *is* documented is **HTER >20%** on cross-dataset RGB transfer and **~25% ACER** on unseen-attack protocols. Those are severe — a 20–25% error rate is far worse than face *recognition* error and would wreck a watchlist — but they are not literal chance. **The "~50% AUC" claim should be treated as UNVERIFIED / likely overstated**; cite the HTER figures instead.

**Benchmarks named in the brief, for reference:** **CASIA-SURF CeFA** (multi-modal cross-ethnicity, WACV 2021, [CVF](https://openaccess.thecvf.com/content/WACV2021/html/Liu_CASIA-SURF_CeFA_A_Benchmark_for_Multi-Modal_Cross-Ethnicity_Face_Anti-Spoofing_WACV_2021_paper.html)) and **WMCA** are **RGB + depth + NIR** benchmarks — the depth/NIR modalities are precisely what makes them robust, and **you have neither sensor**. **UniAttackData / UniAttackData+** ([ICCVW 2025 FAS workshop](https://www.openaccess.thecvf.com/content/ICCVW2025/FAS2025/papers/Jin_One_Model_All_Attacks_ACER-Optimized_Vision_Transformer_for_Robust_Face_ICCVW_2025_paper.pdf), [IEEE](https://ieeexplore.ieee.org/document/11375372)) unify physical + digital attacks; I verified these exist but did **not** verify specific accuracy figures — **UNVERIFIED**.

---

## A5. Practical assessment: is still-image PAD worth deploying?

**Compute is a non-issue; trust is the issue.** MiniFASNet-class inference is **~2–4 ms on your CPU** — 0.5% of one core at 1 fps. The cost is not the problem.

**The case against relying on still-image PAD as a security control:**
1. **No verified accuracy for your domain.** MiniFASNet publishes none (§A1.3); DeepPixBiS collapses from 0% to 22.7% HTER off-domain; the field's best cross-domain DG reaches only ~10% HTER (§A4.1). You would be deploying a detector whose error rate on your camera, your lighting and your attacker is **unknown and plausibly 10–25%**.
2. **A still frame discards the strongest available evidence.** Printed-photo and screen-replay attacks are distinguished from live faces largely by (a) temporal cues and (b) the recapture fingerprint. A single JPEG at 640×360, already re-encoded by the cloud pipeline, has had much of the high-frequency recapture signature destroyed — JPEG quantisation removes exactly the high-frequency residual that moiré/screen-door and print-halftone detection depends on.
3. **The MiniFASNet design assumes a face crop of a specific scale.** Your thumbnail's face may be 30–90 px; the model wants an 80×80 crop taken at 2.7× the face box. At 30 px face width that crop is 81 px — i.e. **native resolution, no margin for the Fourier/reconstruction-artefact cues the model relies on**.
4. **It is an arms race you cannot win passively.** A 2020 frozen checkpoint versus a 2026 phone screen is not a fair fight. The vendor's own README concedes the result *"depending on camera model and scene"* and that off-spec images mean *"the algorithm effect cannot be guaranteed."*

**Realistic alternatives, best first:**

| Approach | What it needs | Why it's better | Caveats |
|---|---|---|---|
| **Multi-frame liveness on the P2P stream** | The 2304×1296 stream, ≥5–10 fps, a few seconds | Recovers the temporal evidence a still throws away. Challenge-response ("blink", "turn left") and micro-motion analysis are the standard, and are what FATE/liveness SDKs actually ship. **Highest-value change available to you.** | Your stream may be low-FPS/compressed; verify fps *and* inter-frame stability first. Blink-based methods need ~2 s and enough resolution around the eyes |
| **Challenge-response (active)** | Same stream + a UI/notification channel | Turns an unsolvable one-shot classification into a trivially hard task for an attacker holding a static photo (a photo cannot blink on command). Converts a ~20% error classifier into a near-deterministic gate | Requires cooperation; a *video* replay can defeat naive challenges — combine with randomisation |
| **Require motion / parallax** | Same stream | A held photo is rigid; a real person is not. Even crude inter-frame analysis beats any single frame | Fails against a video played on a phone |
| **Multi-cue fusion** | MediaPipe blendshapes + PAD score + motion | Blink/gaze coefficients (Apache-2.0, §A3.4) are genuinely independent evidence from the MiniFASNet texture cue. Fusion of weak independent signals >> one still-image classifier | You implement the decision logic; adds a dependency |
| **Depth cues** | **Not available** | — | You have **no depth sensor**; monocular pseudo-depth is a *training* signal, not a measurement, and cannot be recovered reliably from a 640×360 JPEG |

**Recommended posture for your deployment:**
- **On the 640×360 thumbnail: do not treat PAD as a security control.** Use it only as a **low-weight soft signal** with a deliberately permissive threshold (e.g. flag, never block), and **log its score**. Never let a single still's PAD verdict be the thing that decides "this is the watched person."
- **Treat PAD as a *screen* for the live stream, not a *decision* for the thumbnail.** Gate any watchlist alert that matters on multi-frame evidence from the P2P stream.
- **If you deploy anything now, deploy MiniFASNetV2 via the Apache-2.0 ONNX/TFLite ports** (§A1.6): ~2 ms, commercially licensed, single-still capable, empirically working today (§A1.7). It is the only mature open-weight option that is simultaneously *still-image capable*, *Apache-2.0 (code **and** weights)*, and *cheap*. **Do not** build on InsightFace's addon if commercial use is possible (non-commercial weights, §A3.6), **do not** use CDCN (non-commercial, §A3.1), and **do not** use deepPixBiS (repo deleted, §A2).
- **Calibrate on your own data.** Record your own bona-fide frames and your own print/replay attacks from your own camera, and measure the threshold. Every published number in this space is either self-reported on an undisclosed set or measured on datasets whose cameras are not yours. This single step is worth more than any model choice above.

---

# Section B — Person ReID as a fallback

## B1. TorchReID
[KaiyangZhou/deep-person-reid](https://github.com/KaiyangZhou/deep-person-reid) — the reference ReID toolbox. **Licence: MIT** — [LICENSE](https://github.com/KaiyangZhou/deep-person-reid/blob/master/LICENSE) reads *"MIT License, Copyright (c) 2018 Kaiyang Zhou"*; GitHub API confirms `spdx_id: MIT`. 4,906 stars.

**Maintenance: code frozen, docs alive.** Commit history: `2026-01-09 Update README.rst`, then a gap back to `2023-02-08` (Docker support), `2022-08-16`. **So: no code changes since Feb 2023; the 2026-01 commit touched only the README.** 164 open issues. This is a mature, stable, effectively feature-complete codebase — not abandoned, but not evolving. Note the README still instructs `conda create --name torchreid python=3.7` and `cudatoolkit=9.0`, which is badly stale.

**Supported models** (in `torchreid/models/`): OSNet family (`osnet.py`, `osnet_ain.py`), ResNet/ResNet-IBN, DenseNet, HACNN, MLFN, MobileNetV2, MobileNetV3, ShuffleNet, ShuffleNetV2, SqueezeNet, SENet, InceptionV4, InceptionResNetV2, NASNet, PCB, MuDeep, ResNetMid. Datasets: Market1501, CUHK03, DukeMTMC-reID, MSMT17, VIPeR, GRID, CUHK01, PRID, iLIDS, SenseReID, CUHK-SYSU, University-1652.

**Export support: yes — ONNX, OpenVINO and TFLite**, added Aug 2022 via [`tools/export.py`](https://github.com/KaiyangZhou/deep-person-reid/blob/master/tools/export.py). I used this path: I exported `osnet_x1_0`/`osnet_x0_25` to ONNX myself with `torch.onnx.export` and ran them under ONNX Runtime (§B4).

**Weights are on HuggingFace: [kaiyangzhou/osnet](https://huggingface.co/kaiyangzhou/osnet), and the card declares `license: mit`.** The repo contains ImageNet-pretrained weights for every width *and* re-ID-trained weights, e.g.:
- `osnet_x1_0_msmt17_combineall_256x128_amsgrad_ep150_stp60_lr0.0015_b64_fb10_softmax_labelsmooth_flip_jitter.pth`
- `osnet_x0_25/0_5/0_75_msmt17_combineall_…pth`, `osnet_ain_x1_0_msmt17_256x128_amsgrad_ep50_…pth`, `osnet_ibn_x1_0_msmt17_combineall_…pth`

⚠️ **Licence nuance — code/weights vs. training data.** The *code* is MIT and the *weight files* are published under an MIT card. But several of the trained checkpoints were trained on **MSMT17**, whose own dataset terms I could **not** verify: the [MSMT17_Evaluation](https://github.com/xb-chang/MSMT17_Evaluation) repo has **no licence file** (`license: None`) and its README points to `pkuvmc.com` for the data (that page was not reachable for verification). **UNVERIFIED whether MSMT17's terms propagate to derived weights.** If you need clean provenance, prefer the **ImageNet-pretrained** OSNet files (no dataset-terms question) plus the [DeepSportradar](https://github.com/DeepSportradar/player-reidentification-challenge) checkpoints, which are **Apache-2.0** (§B4).

## B2. OSNet (Omni-Scale Network)
**Papers:** Kaiyang Zhou, Yongxin Yang, Andrea Cavallaro, Tao Xiang — *"Omni-Scale Feature Learning for Person Re-Identification"*, **ICCV 2019** ([arXiv:1905.00953](https://arxiv.org/abs/1905.00953)); journal extension *"Learning Generalisable Omni-Scale Representations for Person Re-Identification"*, **TPAMI 2021** ([arXiv:1910.06827](https://arxiv.org/abs/1910.06827)).

**Architecture.** A CNN whose basic block ("omni-scale") has **T=4 convolutional streams** at different receptive-field scales, fused by a **unified aggregation gate** (channel-wise dynamic weights), built from **factorised (depthwise-separable) convolutions**. The TPAMI extension adds **instance normalisation (IN)** layers, with their placement found by differentiable architecture search → the **OSNet-AIN** variants, aimed specifically at cross-domain generalisation.

**Variants, size, input.** Input is **256×128**, and matching uses **cosine distance on 512-D features** from the last fc layer (verified in the paper's implementation-details section). Params/Mult-Adds from the paper's Table 6 (Market1501):

| Variant | Params | Mult-Adds | Market1501 R1 | mAP |
|---|---|---|---|---|
| `osnet_x1_0` (β=1.0) | **2.2 M** | 978.9 M | 94.8 | 86.7 |
| `osnet_x0_75` | 1.3 M | 571.8 M | 94.5 | 84.1 |
| `osnet_x0_5` | 0.6 M | 272.9 M | 93.4 | 82.6 |
| `osnet_x0_25` | **0.2 M** | 82.3 M | 92.2 | 77.8 |
| `osnet_ain_x1_0` | 2.2 M | — | 94.2* | 84.4* |

*AIN row from the paper's Table 18. **[MEASURED — my own check]** building `osnet_x1_0`/`osnet_x0_25` in TorchReID gives **2,682,508 / 714,864** params with a 1000-class head; removing the 513,000-param classifier gives **2.17 M / 0.202 M**, matching the paper's 2.2 M / 0.2 M. ✅ Params confirmed independently.

**Reported benchmarks** (paper Table 4, *trained from scratch*, and Table 6):
| Dataset | OSNet R1 | OSNet mAP |
|---|---|---|
| Market1501 | 93.6 (Tbl 4) / 94.8 (Tbl 6) | 81.0 / 86.7 |
| CUHK03 | 57.1 | 54.2 |
| DukeMTMC-reID | 84.7 | 68.6 |
| MSMT17 | **71.0** | **43.3** |

The two Market1501 rows reflect different training recipes within the same paper (Table 4 = from-scratch baseline, Table 6 = the stronger recipe); report the recipe when quoting. **MSMT17 is the hard one — 71.0 R1 / 43.3 mAP in-domain.**

**Licence: TorchReID code MIT; OSNet weights MIT via [kaiyangzhou/osnet](https://huggingface.co/kaiyangzhou/osnet).** The paper is arXiv perpetual non-exclusive licence. Same MSMT17-training-data caveat as §B1.

## B3. Other lightweight ReID options

**FastReID** ([JDAI-CV/fast-reid](https://github.com/JDAI-CV/fast-reid)) — **Licence: Apache-2.0**, confirmed both by [LICENSE](https://github.com/JDAI-CV/fast-reid/blob/master/LICENSE) and the [README](https://raw.githubusercontent.com/JDAI-CV/fast-reid/master/README.md) (*"Fastreid is released under the Apache 2.0 license"*). 3,989 stars. **Maintenance: code last touched 2024-07-15 (README), previous real change 2023-04-05** — similar staleness to TorchReID. **Model zoo is much heavier than OSNet:** [MODEL_ZOO.md](https://github.com/JDAI-CV/fast-reid/blob/master/MODEL_ZOO.md) is built on **ResNet-50/101-IBN and ResNeSt-50 backbones** (BoT R50 94.4 R1 / 86.1 mAP; AGW R50 95.3/88.2; SBS R50 95.4/88.2 on Market1501, all measured on 1× V100 per the doc). Those are **20–25 M-param** backbones — an order of magnitude heavier than `osnet_x0_25`. FastReID does support **Vision Transformer backbones** (`configs/Market1501/bagtricks_vit.yml`) and has **ONNX/TensorRT converters** (`tools/deploy`, since Aug 2020). Its weights are hosted on GitHub Releases; **the model-zoo doc does not state a separate weights licence**, so treat weights as Apache-2.0 by inheritance — **UNVERIFIED as an explicit grant**. **For CPU-only deployment, FastReID's model zoo is the wrong size class; TorchReID/OSNet is the better fit.**

**2025–2026 lightweight ReID / ONNX.** The most deployment-relevant find is **[STMicroelectronics/stm32ai-modelzoo — re_identification/osnet](https://github.com/STMicroelectronics/stm32ai-modelzoo/blob/main/re_identification/osnet/README.md)**: ST's **official, int8-quantised OSNet** ports (α=0.25 and α=1.0) at 256×128, with published latency and accuracy:

| Model | Device | Engine | Latency | mAP / R1 (DeepSportradar) |
|---|---|---|---|---|
| OSNet α=0.25 int8 (0.197 M) | STM32N6570-DK | NPU | **7.22 ms** | 70.27% / 92.0% |
| OSNet α=1.0 int8 | STM32N6570-DK | NPU | 71.29 ms | 73.84% / 90.0% |
| OSNet α=0.25 int8 | STM32H747I-DISCO | **1 CPU** (Cortex-M7) | **495.13 ms** | 70.27% / 92.0% |
| OSNet α=1.0 int8 | STM32H747I-DISCO | **1 CPU** (Cortex-M7) | 3,894.82 ms | 73.84% / 90.0% |

The training dataset, [DeepSportradar player-reidentification-challenge](https://github.com/DeepSportradar/player-reidentification-challenge), is **Apache-2.0** — making these the **cleanest-licensed trained OSNet weights** I found. (Caveat: sports-player domain, 486 identities — not pedestrian surveillance.) These are MCU figures, not your CPU's; they bound the FLOPs but do not predict desktop latency.

**CLIP-ReID / vision-language ReID.** CLIP-ReID exists in the literature but I did **not** verify a specific paper, repo, licence or benchmark for it in this pass — **UNVERIFIED**. Practically, any CLIP-based ReID is a ViT-L/14-class model (hundreds of millions of params): **categorically unsuitable for CPU-only inference** in this deployment. It does not change the verdict below.

## B4. **[MEASURED]** OSNet CPU latency on your actual CPU

> ⚠️ **證據狀態（2026-09-25 文件稽核補註）：本節數字在倉庫中沒有留存可重現的產物。**
> 沒有 benchmark 腳本、沒有輸出 JSON／log、沒有 OSNet 權重檔（全樹 `find`／`grep`
> 找不到 `osnet*`）。環境本身可查（`.venv-face` 的 torch 2.14.0+cpu、onnxruntime 1.30.0），
> 但表格裡的 min／p05／p50 **無法從已提交的資料重算**。引用時請當成「執行者當時的觀測」，
> 不是可重現的基準；要升級為可引用的數據，需把腳本與輸出一起提交。

The brief asks whether published CPU numbers exist. **They essentially do not.** The OSNet papers publish only params and FLOPs (no latency/FPS). The best community figures are inside the official issue tracker: **~30 ms/image on an NVIDIA M60 GPU** at batch 1 ([issue #324](https://github.com/KaiyangZhou/deep-person-reid/issues/324)) — *slower than ResNet-18 at similar FLOPs because of the multi-stream design* — and a user report of **~50 ms/image on an Intel i5-6400** ([comment](https://github.com/KaiyangZhou/deep-person-reid/issues/324#issuecomment-687179273), not a controlled benchmark). Qualcomm AI Hub's OSNet page exists but its per-device latency fields are JS-rendered and were not retrievable — **UNVERIFIED**. A widely-circulated "x0.25 ≈ 50 ms CPU" figure traces only to AI-generated documentation — **UNVERIFIED**.

**So I measured it.** Environment: **12th Gen Intel Core i5-12500H**, WSL2, **6 vCPUs** (3 cores × 2 threads), AVX2/AVX-VNNI/FMA, no CUDA. Torch **2.14.0+cpu**, ONNX Runtime **1.30.0**. Single 256×128 crop, batch 1, fp32, 20 warm-up + 60–80 timed iterations. `p50` over iterations; `min` = best observed.

**PyTorch (fp32, single 256×128 crop, batch 1):**
| Model | threads | min | p05 | p50 |
|---|---|---|---|---|
| `osnet_x1_0` | 3 | 36.6 ms | 38.1 ms | 40.3 ms |
| `osnet_x1_0` | 1 | 59.8 ms | 64.6 ms | 74.4 ms |
| `osnet_x0_25` | 3 | **17.2 ms** | 18.1 ms | 21.9 ms |
| `osnet_x0_25` | 1 | 16.2 ms | 16.8 ms | 29.9 ms |
| `osnet_ain_x1_0` | 3 | 58.3 ms | 60.3 ms | 89.7 ms |

**ONNX Runtime (fp32, exported from the same TorchReID modules, `ORT_ENABLE_ALL`):**
| Model | threads | min | p05 | **p50** | implied fps |
|---|---|---|---|---|---|
| `osnet_x1_0` | 3 | 13.0 ms | 13.9 ms | **20.5 ms** | ~49 |
| `osnet_x1_0` | 1 | 25.3 ms | 29.8 ms | 66.0 ms | ~15 |
| `osnet_x0_25` | 3 | **2.2 ms** | 2.2 ms | **2.5 ms** | **~400** |
| `osnet_x0_25` | 1 | 3.6 ms | 3.7 ms | 4.0 ms | ~250 |

**Findings:**
1. **ReID is computationally affordable on your CPU.** `osnet_x0_25` under ONNX Runtime is **~2.5 ms** — about **400 crops/second**; even `osnet_x1_0` is **~20 ms** (~49/s). Running ReID on every detected person at 1–5 fps costs a few percent of one core. **Compute is not the obstacle to ReID in this deployment** — the obstacles are semantic (below).
2. **ONNX Runtime is 1.6–9× faster than PyTorch CPU** here (`x0_25`: 2.5 ms vs 21.9 ms p50). If you deploy any of these, **export to ONNX.** TorchReID ships the export tool.
3. **`osnet_ain_x1_0` is markedly slower than `osnet_x1_0` (89.7 ms vs 40.3 ms p50) at identical parameter count** — the instance-norm layers are expensive on CPU. If you want AIN's better cross-domain behaviour, budget ~2× the latency.
4. **Single-thread can beat multi-thread at p50** for the small model (`x0_25`: 16.2 min single-thread vs 17.2, though p50 is noisier) — typical for small convnets where thread-sync overhead dominates. Tune thread count rather than assuming 6 is best.
5. **Caveats:** this is a **WSL2 VM with 3 physical cores** (the full i5-12500H has 4P+8E); a native bare-metal run should be **equal or faster**. This environment is also noisy — an earlier uncontrolled run produced a p90 of 5,407 ms, which is why I report `min`/`p05` alongside `p50`. Treat these as order-of-magnitude deployment estimates, not a certified benchmark.

## B5. The fundamental limitations

### B5.1 ReID matches clothing + body shape + hair, **not** identity
This is not a caveat, it is the dominant failure mode, and the clothing-change (CC-ReID) literature quantifies it precisely.

**Benchmarks.** **PRCC** (33,698 images, 221 IDs; cameras A and B show the same clothes, camera C a different day and different clothes) — from Yang, Wu & Zheng, TPAMI, [DOI 10.1109/TPAMI.2019.2960509](https://doi.org/10.1109/TPAMI.2019.2960509), [project page](https://isee-ai.cn/~yangqize/clothing.html). ⚠️ **The brief's attribution of PRCC to an ICCV 2021 paper is UNVERIFIED** — no such paper could be found; the dataset belongs to the TPAMI contour-sketch paper. ⚠️ Likewise **"Clothing Change Aware Person Re-identification" (CVPR 2020, Wang et al.) is UNVERIFIED** — the CVPR 2020 clothes-changing dataset paper is **COCAS** ([Yu et al.](https://www.openaccess.thecvf.com/content_CVPR_2020/html/Yu_COCAS_A_Large-Scale_Clothes_Changing_Person_Dataset_for_Re-Identification_CVPR_2020_paper.html)); the ICCV 2021 clothes-status paper is [Huang et al.](https://www.openaccess.thecvf.com/content/ICCV2021/html/Huang_Clothing_Status_Awareness_for_Long-Term_Person_Re-Identification_ICCV_2021_paper.html). **LTCC** — 17,138 images, 152 IDs, **478 outfits**, 12 cameras, 24 h of video over two months ([Qian et al., ACCV 2020](https://arxiv.org/abs/2005.12633)); *"On average, there are 5 different clothes for each cloth-changing person, with the number of outfit changes ranging from 2 to 14."* **VC-Clothes** — "**Virtually** Changing-Clothes" (not "Video-based"), 512 IDs, 4 scenes, 19,060 rendered images ([Wan et al., CVPRW 2020](https://arxiv.org/abs/2003.04070)). All three are **multi-camera** benchmarks.

**The drop — same benchmark, same model, clothes changed:**

| Benchmark / protocol | Method | Rank-1 | mAP | Source |
|---|---|---|---|---|
| Market-1501 (in-domain ref) | BoT ResNet50 | 94.5 | 85.9 | [Luo et al.](https://arxiv.org/abs/1903.07071) |
| **LTCC Standard** | OSNet | 67.86 | 32.14 | [LTCC Tbl 1](https://arxiv.org/abs/2005.12633) |
| **LTCC Cloth-changing** | OSNet | **23.92** | **10.76** | [LTCC Tbl 1](https://arxiv.org/abs/2005.12633) |
| **PRCC Same-Clothes** | PCB | 99.8 | 97.0 | [GEFF Tbl 3](https://arxiv.org/abs/2211.13807) |
| **PRCC Clothes-Changing** | PCB | **41.8** | **38.7** | [GEFF Tbl 3](https://arxiv.org/abs/2211.13807) |
| PRCC SC → CC | HACNN | 82.5 → **21.8** | — | [GEFF Tbl 3](https://arxiv.org/abs/2211.13807) |
| PRCC SC → CC | CCFA (CC-specialised) | 99.6 → **61.2** | 98.7 → **58.4** | [GEFF Tbl 3](https://arxiv.org/abs/2211.13807) |
| LTCC Clothes-changing | CAL / CCFA (CC-specialised) | 40.1 / **45.3** | 18.0 / **22.1** | [GEFF Tbl 3](https://arxiv.org/abs/2211.13807) |

**Ordinary OSNet loses ~44 Rank-1 and ~21 mAP points** going from LTCC-standard to LTCC-cloth-changing (67.86→23.92 R1, 32.14→10.76 mAP). Even **purpose-built CC-ReID models lose 35–45 mAP** between the same-clothes and different-clothes halves of the same benchmark.

**The cleanest causal proof that clothing *is* the matching signal** comes from [Li et al., arXiv:2404.12611](https://arxiv.org/abs/2404.12611): relabelling identities **by their clothes** drives PRCC same-clothes mAP **99.1 → 99.9** while the clothes-changing mAP **collapses 45.4 → 27.8 (−17.6)**; adding clothes-changing pairs does the reverse (CC → 61.7, SC → 89.4). The authors conclude the objectives conflict *"because standard ReID places importance on clothing as a distinguishing factor."* Corroborating primary statements: the PRCC project page says models are *"heavily relying on color appearance and thus they are inclined to match a person to another person wearing similar clothes"*; the LTCC abstract says *"A discriminative feature representation learned by existing deep Re-ID models is thus dominated by the visual appearance of clothing."*

> ⚠️ **A controlled "all identities in identical uniforms" ablation: UNVERIFIED — no primary source found.** Nearest primary evidence: LTCC notes people *"will wear the same outfit or at least keep part of the outfit unchanged (e.g., shoes)… The network thus receives a mixed signal regarding what information is discriminative."* Hair/body-shape factor ablations also **UNVERIFIED**; the closest proxy is LTCC's shape-only model, which scores 71.39/34.31 on LTCC *standard* but only **26.15/12.40** on *cloth-changing*.

### B5.2 Single-camera ReID: **the problem barely exists**
ReID is *defined* as **cross-camera**: *"retrieving a person of interest across multiple **non-overlapping** cameras"* ([Ye et al., TPAMI 2021](https://arxiv.org/abs/2001.04193)); *"match people appearing in different non-overlapping camera views"* ([OSNet](https://arxiv.org/abs/1905.00953)). All the CC-ReID benchmarks are multi-camera (PRCC 3, VC-Clothes 4, LTCC 12).

The single-camera analogue is **multi-object tracking**, not ReID — and within one camera, association is dominated by **motion/spatial continuity, not appearance**:
- **ByteTrack** associates *"almost every detection box"* with **no ReID network at all** and achieves **80.3 MOTA / 77.3 IDF1 / 63.1 HOTA on MOT17 test at 30 FPS on one V100** ([Zhang et al.](https://arxiv.org/abs/2110.06864)).
- **DeepSORT** adds appearance *"to improve the performance of SORT"*, cutting ID switches by 45% — as an **enhancement**, not the core mechanism ([Wojke et al.](https://arxiv.org/abs/1703.07402)).

**So for your single fixed camera:** a person's continuity within a track is a *tracking* problem (trivial, temporal). Appearance ReID would only be needed to answer *"is this person, appearing now, the same as someone who appeared in an earlier, disconnected track?"* — i.e. **across a gap where you lost them**. That is exactly the case where clothing change, pose, lighting and viewpoint have all changed, and where §B5.1's collapse applies in full.

> ⚠️ **I found no dedicated single-camera appearance-ReID benchmark — UNVERIFIED that one exists.** This is itself informative: the community has not formalised the problem because tracking subsumes it.

### B5.3 Gallery / domain gap — quantified
Your deployment is a **one-shot verification** scenario ("does this crop match my enrolled person?"), not a Market-1501-style gallery search — but the domain gap still bites hard, because the *features* are trained on surveillance crops.

**Official TorchReID Model Zoo cross-dataset numbers** (no target data used, 256×128):
| Setting | Model | Rank-1 (mAP) |
|---|---|---|
| Market1501 → DukeMTMC-reID | `osnet_ain_x1_0` | 52.4 (30.5) |
| DukeMTMC-reID → Market1501 | `osnet_ain_x1_0` | 61.0 (30.6) |
| **Market1501 → MSMT17** | **`osnet_ain_x1_0`** | **23.5 (8.2)** |
| DukeMTMC → MSMT17 | `osnet_ain_x1_0` | 30.3 (10.2) |
| *in-domain reference* | `osnet_ain_x1_0` | Market **94.2 (84.4)**, Duke 87.9 (74.2) |

From the OSNet paper itself ([arXiv:1910.06827](https://arxiv.org/abs/1910.06827), Tables 17/20): Market→Duke `osnet_x1_0` **44.7 R1 / 25.9 mAP**, OSNet-AIN 52.4/30.5; and **Market1501-trained OSNet-AIN on MSMT17: 23.5 R1 / 8.2 mAP** — versus **94.2 R1 / 84.4 mAP in-domain**. That is a **~4× drop in Rank-1 and a ~10× drop in mAP** purely from changing dataset. Independently, [Bag of Tricks](https://arxiv.org/abs/1903.07071) reports direct Market→Duke transfer of **27.5 R1 / 15.0 mAP** vs 94.5/85.9 in-domain. OSNet's own TPAMI text: *"directly applying a re-ID model trained on a source dataset to an unseen target dataset will typically lead to large performance drops… the learned re-ID features severely overfit the source domain data."*

**Your domain is further out than any of these.** The training sets are **pedestrian-surveillance crops**: full-body, outdoor, upright, walking, 6–15 cameras, consistent framing. You have **one indoor doorbell-style camera, a person at ~2 m, partial body, indoor lighting, unusual viewpoint**. No published number covers that shift — but the Market→MSMT17 transfer (23.5 R1) is a *lower bound* on the difficulty, and MSMT17 is still pedestrian surveillance.

## B6. Verdict: is ReID a viable fallback?

**No — not as an identity check, and not as a watchlist gate. Conditional at best as a weak, advisory similarity signal, and only if you accept it will be wrong a large fraction of the time.**

Justification, in order of decisiveness:

1. **It answers the wrong question.** You want "is this the watched person?" ReID answers "does this look like the same clothing + body shape + hair?" §B5.1 shows that when clothing changes, ordinary OSNet drops to **23.92 R1 / 10.76 mAP** on LTCC cloth-changing, and PRCC collapses **99.8 → 41.8 R1**. For a home watchlist, **people change clothes every day.** The dominant cue is the one that is guaranteed to change.
2. **Single-camera makes it mostly redundant.** §B5.2: within one camera, continuity is tracking (ByteTrack hits 80.3 MOTA with *no* ReID at all). ReID only adds value across lost-track gaps — precisely where appearance has changed most.
3. **The domain gap is unquantified and probably severe.** §B5.3: a Market1501-trained OSNet-AIN gets **23.5 R1 / 8.2 mAP** on MSMT17 — and MSMT17 is *still pedestrian surveillance*. Your indoor, 2 m, partial-body, single-camera domain is further out, and **no published number covers it**. You would be deploying a model at an unknown, unmeasured operating point.
4. **False-match cost is asymmetric and bad.** A watchlist that fires on "someone in similar clothes with similar build" will produce false alerts on family members, delivery drivers in similar jackets, and the same person in a different coat will be missed. Neither error is acceptable for a security watchlist.
5. **Compute is emphatically *not* the reason to say no.** I measured `osnet_x0_25` at **2.5 ms** under ONNX Runtime on your CPU (§B4) — ~400 crops/s. If ReID were semantically sound, it would be free. It is not the cost that kills it.

**What *is* worth doing instead:**
- **Track, don't re-identify.** Use a lightweight tracker (ByteTrack-style, no appearance model, near-zero cost) to keep person identity **within** a visit. That covers the overwhelmingly common case — a person is in frame once, continuously.
- **Use faces where faces are big enough; use nothing where they are not.** At 30–90 px, face recognition is already marginal; ReID does not rescue that, it substitutes a *worse-conditioned* cue.
- **If you want a fallback, make it a body/soft-biometric *advisory* signal with a very high threshold** — e.g. an OSNet-AIN embedding used only to *rank* candidate thumbnails for human review, never to auto-alert. `osnet_ain_x1_0` (better cross-domain behaviour, ~90 ms p50 PyTorch / ~2× the x1_0 ONNX cost) or ST's Apache-2.0 int8 OSNet are the reasonable choices; **`osnet_x0_25` if latency matters more than accuracy**.
- **Do not expect clothing-change robustness from any off-the-shelf model.** CC-ReID models (CAL/CCFA) exist but are research code, and even they only reach ~45 R1 / 22 mAP on LTCC cloth-changing (§B5.1) — better than OSNet's 23.92/10.76, but nowhere near usable as an identity gate.

---

# Comparison tables

## Table A — PAD / liveness options

| Name | Arch | Input size | Params / size | Licence (code) | Licence (weights) | Still-image capable? | Maintenance |
|---|---|---|---|---|---|---|---|
| **Silent-Face / MiniFASNetV1/V2** | MobileFaceNet-derived DW-sep CNN (+SE in V1SE/V2SE), Fourier aux. supervision | **80×80** (crop at scale 1/2.7/4.0) | V1 0.414 M / V2 0.435 M; 0.081 GFLOPs; `.pth` **1.85 MB** | **Apache-2.0** | **Apache-2.0** (committed in-repo; no separate statement — see §A1.4) | ✅ **Yes** — **[MEASURED]** 3/3 on stills, ~4.2 ms end-to-end | ❌ **master HEAD 2020-08-05** (~5.5 yrs); no releases; 48 open issues |
| **deepPixBiS** | DenseNet (first 8 layers) → 14×14 pixel-wise binary map; mean = score | 224×224 | **UNVERIFIED** (not in paper) | ⚠️ **repo deleted** (404); official code on gitlab.idiap.ch — host unreachable, licence **UNVERIFIED** | **UNVERIFIED** | ✅ **Yes, by design** ("frame level", "single forward pass") | ❌ **Dead** — GitHub repo gone |
| **CDCN** | Central Difference Conv + Contrastive Depth Loss | (paper-dependent) | **UNVERIFIED** (no weights in repo) | ⚠️ **Non-commercial** — *"commercial use should be contacted with authors first"* | **UNVERIFIED** / none in repo | ✅ Yes at inference (depth = training supervision) | ⚠️ Last push 2023-03-27 |
| **SAFAS** | DG for FAS (separability + alignment) | — | **UNVERIFIED** | ❌ **No LICENSE file** | ❌ None shipped | ✅ Yes at inference | ⚠️ Last push 2023-04-12 |
| **IADG** | Instance-aware DG, ViT-ish, style transfer | 256 | **UNVERIFIED** | ❌ **No LICENSE file** | ❌ Google Drive/Baidu only; no ONNX | ✅ Yes at inference (depth = training) | ⚠️ Last push 2023-10-19; needs CUDA ≥11.7 |
| **InsightFace liveness addon** | **MiniFASNetV2-family** (my artefact analysis), fused 512→3 head | **80×80** RGB, 5-pt aligned, >30% OOB rejected | 1,484,006 B | **MIT** (insightface code) | ⚠️ **NON-COMMERCIAL** — models *"for non-commercial research purposes only"* | ✅ **Yes** — one image + 5 landmarks | ✅ Active (2.0, changelog 2026-09-10) |
| **MediaPipe Face Landmarker** | BlazeFace + FaceMesh-V2 + Blendshape | 192/256 | — | **Apache-2.0** | **Apache-2.0** (model cards) | ⚠️ Per-frame yes, but **no PAD** — only blink/gaze *coefficients* (52 blendshapes) | ✅ Active (Google) |
| **OpenCV contrib `face`** | Eigen/Fisher/LBPH/MACE/BIF/Facemark | — | — | Apache-2.0 | — | ❌ **No PAD exists at all** | ✅ Active, but irrelevant |
| `vinaybr-0718/Temporal-Face-Liveness-INT8` | MobileNetV3-S + CBAM → **LSTM** (10 steps) | **10×224×224** + 8 sensor channels | 1.58 MB int8 | MIT | MIT (card) | ❌ **No — video + sensors required** | ⚠️ Community model |
| `facenox/face-antispoof-onnx` | MiniFASNetV2-**SE** | **128×128**, 2-class | 1.91 MB fp32 / 0.63 MB int8 | Apache-2.0 | Apache-2.0 | ✅ Yes | ⚠️ New (Dec 2025), 266★ |

## Table B — ReID options

| Name | Arch | Input size | Params / size | Licence (code) | Licence (weights) | Still-image capable? | Maintenance |
|---|---|---|---|---|---|---|---|
| **TorchReID** (toolbox) | — | — | — | **MIT** | n/a | n/a | ⚠️ Code frozen since 2023-02; README touched 2026-01-09; 164 open issues |
| **`osnet_x1_0`** | Omni-scale (T=4 streams + unified agg. gate), factorised convs | **256×128**, 512-D | **2.2 M** / 978.9 M Mult-Adds **[MEASURED 2.17 M ✓]** | MIT | **MIT** ([HF card](https://huggingface.co/kaiyangzhou/osnet)); ⚠️ MSMT17-trained files carry dataset-terms question | ✅ Yes (single crop) | ⚠️ see TorchReID |
| **`osnet_x0_25`** | ditto (β=0.25) | 256×128 | **0.2 M** / 82.3 M Mult-Adds **[MEASURED 0.202 M ✓]** | MIT | MIT | ✅ Yes | ⚠️ see TorchReID |
| **`osnet_ain_x1_0`** | OSNet + **instance norm** (NAS-placed) | 256×128 | 2.2 M | MIT | MIT | ✅ Yes | ⚠️ see TorchReID |
| **FastReID** | BoT/AGW/SBS on **R50/R101-IBN/ResNeSt-50/ViT** | 256×128 | **~20–27 M** (R50 class) | **Apache-2.0** | Apache-2.0 by inheritance (**UNVERIFIED** as explicit grant) | ✅ Yes | ⚠️ Last real change 2023-04-05 |
| **ST OSNet int8** | OSNet α=0.25 / α=1.0, int8 TFLite | 256×128 | 0.197 M / ~1.9 MB int8 | ST model zoo (Apache-2.0) | **Apache-2.0** (DeepSportradar-trained) | ✅ Yes | ✅ Vendor-maintained |
| **CLIP-ReID** | CLIP ViT (vision-language) | 256×128 | **UNVERIFIED** (ViT-L scale) | **UNVERIFIED** | **UNVERIFIED** | ✅ Yes | **UNVERIFIED** — but CPU-infeasible at ViT-L scale |

---

# Consolidated UNVERIFIED list

| Claim | Status |
|---|---|
| MiniFASNet accuracy on SiW / CASIA-FASD / Replay-Attack | ❌ **Not published by the authors.** No independent benchmark found. The vendor's 97.8% TPR @ FPR 1e-5 is on an **unnamed test set**; the 99.7% model is **private** |
| "PAD models collapse to ~50% AUC on unseen data" | ❌ **Could not verify.** Documented reality is **>20% HTER** cross-dataset and **~25% ACER** on unseen-attack protocols. The 50%-AUC claim is likely **overstated** — use the HTER figures |
| deepPixBiS licence | ❌ Official host `gitlab.idiap.ch` **timed out**; repo deleted on GitHub |
| deepPixBiS parameter count | ❌ Not stated in the paper |
| CDCN pretrained weights | ❌ None in repo; availability unverified (and licence is non-commercial regardless) |
| SAFAS / IADG licence + params | ❌ No LICENSE file in either repo |
| IADG / PatchNet / UniAttackData specific accuracy figures | ❌ Not verified this pass |
| InsightFace liveness addon licence (addon-specific) | ⚠️ Addons repo has **no LICENSE**; blanket model statement is non-commercial — safe reading is non-commercial |
| InsightFace liveness underlying paper | ❌ **None exists** (no citation anywhere) |
| MSMT17 dataset terms → OSNet MSMT17 weights | ⚠️ MSMT17_Evaluation has no licence; `pkuvmc.com` unreachable |
| FastReID weights licence (explicit) | ⚠️ Inferred Apache-2.0 from repo; not explicitly granted in MODEL_ZOO.md |
| CLIP-ReID paper/repo/licence/benchmarks | ❌ Not verified this pass; CPU-infeasible regardless |
| Uniform-bias ReID ablation; hair/body-shape factor ablation | ❌ No primary source found |
| Existence of a single-camera appearance-ReID benchmark | ❌ None found |
| "Clothing Change Aware Person Re-identification" (CVPR 2020, Wang et al.) | ❌ **UNVERIFIED** — the CVPR 2020 dataset paper is COCAS (Yu et al.) |
| PRCC attributed to ICCV 2021 | ❌ **UNVERIFIED** — PRCC belongs to the TPAMI contour-sketch paper |
| Published OSNet CPU latency | ❌ **None exists.** Closest: ~50 ms/img on i5-6400 (uncontrolled forum report). **I measured it instead — §B4** |
| Qualcomm AI Hub OSNet per-device latency | ❌ JS-rendered, not retrievable |
| OpenCV `FaceAntiSpoofing` / `ISPASSIVE` | ❌ **Do not exist.** Verified absent at source level; `docs.opencv.org` was HTTP 403 so docs could not be cross-checked (raw source is conclusive) |
| `garciafido/face-anti-spoofing`, HF `minivision-ai`, `dima806`/`prithivMLmods` PAD models | ❌ **Do not exist** (verified via HF API + fake-ID control) |
| garciafido HF card class ordering `[live, print, replay]` | ❌ **Wrong** — live is class **1** (verified 3 ways) |
| Google litert-samples anti-spoofing sample | ⚠️ Verified at pinned commit `ccb4852`; path 404s on current `main` |
