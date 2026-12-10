# Open-weight face PAD / liveness models & ONNX exports (2024–2026)

Citation-backed research. Every model ID was resolved via the HuggingFace API or an HTTP fetch.
Every ONNX claim was verified by **downloading and parsing the artifact** (`onnx` 1.22.0 + `onnxruntime`).
**UNVERIFIED** = could not be confirmed from a primary source.

Verification artifacts downloaded during this research:

> ⚠️ **這些檔案沒有留在倉庫裡（2026-09-25 文件稽核確認）。** 表格記錄的是下載當時的大小與
> sha256；`research/face-bench/models/` 目前只有九個辨識／偵測權重，**上述三個 PAD 檔並不存在**。
> 因此這些雜湊是**當時的紀錄，不是現在可重新核對的證據**。要讓它們可稽核，需把檔案
> （或至少一份下載腳本與輸出）一併保留。

| File | Bytes | sha256 |
|---|---|---|
| `minifasnet_v2.onnx` (garciafido, HF) | 1,744,116 | `d7b3cd9ba8a7ceb13baa8c4720902e27ca3112eff52f926c08804af6b6eecc7b` |
| `best_model.onnx` (facenox release v1.0.0) | 1,912,594 | `af2381b88f38769222ed93379e12444e2a50814575de1c46170de570c55a42b6` |
| `liveness.onnx` (InsightFace addons release) | 1,484,006 | `87a9ac1dbb16a61eec212957e5095e62a8769c1e188af9b0198f253302c4afdb` |

---

## 0. Headline corrections to the research premises

1. **`FaceAntiSpoofing` does NOT exist in OpenCV.** Not in `opencv_contrib/modules/face` (4.x or 5.x),
   not in `opencv/modules/objdetect`. `ISPASSIVE` does not exist either. The name comes from
   *third-party* repos. See §5.
2. **InsightFace's liveness API has no "silent"/"non-silent" mode.** The real API is
   `addons=["liveness"]` + `liveness_mode` ∈ {`"normal"`, `"observe"`}. "Silent" belongs to
   *InspireFace* (a separate C++ SDK in the same monorepo) and to minivision's original project. See §3.
3. **MiniFASNet mirrors on HF are community uploads, not `minivision-ai`.** No HF author
   `minivision-ai` exists. The org is GitHub-only.
4. **`dima806` and `prithivMLmods` publish NO PAD/liveness models** — only deepfake/AI-image
   detection, which is a different threat model.

---

## 1. HuggingFace open-weight PAD / liveness models

### 1a. VERIFIED — genuine PAD (presentation attack) models, single still image

| Exact model ID | License | Arch | Input | Output | Params / size | Verified |
|---|---|---|---|---|---|---|
| [`litert-community/Silent-Face-Anti-Spoofing-LiteRT`](https://huggingface.co/litert-community/Silent-Face-Anti-Spoofing-LiteRT) | `apache-2.0` | MiniFASNetV2 (depthwise-separable CNN) | `[1,3,80,80]` NCHW **BGR**, `x/255`; ~2.7× face-box crop | `[1,3]` softmax; **live = index 1** | 1,850,744 B `silentface.tflite` | HF API + card; file listing confirmed |
| [`garciafido/minifasnet-v2-anti-spoofing-onnx`](https://huggingface.co/garciafido/minifasnet-v2-anti-spoofing-onnx) | `apache-2.0` | MiniFASNetV2 (2.7_80x80) → ONNX opset 11 | `(batch,3,80,80)` float32 **BGR**, `[0,1]` | `(batch,3)` logits | 1,744,116 B | downloaded; sha256 matches card; ONNX parse confirms shapes |
| [`vinaybr-0718/Temporal-Face-Liveness-Detection-INT8`](https://huggingface.co/vinaybr-0718/Temporal-Face-Liveness-Detection-INT8) | `mit` | MobileNetV3-Small + CBAM → projection → **LSTMCell** (10 steps) | **VIDEO**: `[1,10,3,224,224]` int8 + `[1,10,8]` sensor features | 1 liveness logit | ~1.58 MB / 1,655,200 B TFLite | HF API + card |
| [`nguyenkhoa/vit_Liveness_detection_v1.0`](https://huggingface.co/nguyenkhoa/vit_Liveness_detection_v1.0) | `apache-2.0` | ViT-base-patch16-224 fine-tune | 224×224 image | binary | UNVERIFIED | HF API + card |
| [`nguyenkhoa/dinov2_Liveness_detection_v2.2.3`](https://huggingface.co/nguyenkhoa/dinov2_Liveness_detection_v2.2.3) | not declared in `cardData` → UNVERIFIED | DINOv2 | image | binary | UNVERIFIED | HF API |
| [`jdp8/dinov2_Liveness_detection_v2.2.3`](https://huggingface.co/jdp8/dinov2_Liveness_detection_v2.2.3), [`jdp8/vit_Liveness_detection_v1.0`](https://huggingface.co/jdp8/vit_Liveness_detection_v1.0) | UNVERIFIED (no license in card) | ONNX re-exports of the above for Transformers.js | image | binary | UNVERIFIED | cards state "…with ONNX weights to be compatible with Transformers.js" |
| [`Molkaatb/Liveness_Vit`](https://huggingface.co/Molkaatb/Liveness_Vit) | UNVERIFIED | ViT | image | binary | UNVERIFIED | HF API (2 likes, 51 dl) |

**Top of HF by likes for `liveness`:** `Molkaatb/Liveness_Vit` (2), `jdp8/dinov2_Liveness_detection_v2.2.3` (2),
`nguyenkhoa/vit_Liveness_detection_v1.0` (1) — the whole category is tiny; max 2 likes.
**Top for `spoof`:** `garciafido/minifasnet-v2-anti-spoofing-onnx` (3 likes),
`litert-community/Silent-Face-Anti-Spoofing-LiteRT` (2 likes, 194 downloads — the most-downloaded
genuine PAD model found).

### 1b. VERIFIED ABSENT / stubs (do not cite as usable)

- **`minivision-ai/*` on HF** — `https://huggingface.co/api/models?author=minivision-ai` → `[]`.
  **No such author.** Upstream weights are GitHub-only (§2).
- **`garciafido/face-anti-spoofing`** — **does not exist**. HTTP 401, identical to a deliberately fake
  control ID (`nonexistent-xyz/definitely-not-real-123`); the real repo
  (`garciafido/minifasnet-v2-anti-spoofing-onnx`) returns 200.
- **`dima806/*` anti-spoofing/liveness** — `author=dima806&search=spoof` → `[]`; `&search=liveness` → `[]`.
  Closest is [`dima806/deepfake_vs_real_image_detection`](https://huggingface.co/dima806/deepfake_vs_real_image_detection)
  (11,961 dl) — **deepfake detection, not PAD**.
- **`prithivMLmods/*` PAD** — searches for `spoof`, `liveness`, `presentation`, `antispoof` all return `[]`.
  Their detectors are deepfake/AI-image:
  [`prithivMLmods/Deep-Fake-Detector-v2-Model`](https://huggingface.co/prithivMLmods/Deep-Fake-Detector-v2-Model)
  (ViT-base-patch16-224-in21k, apache-2.0, Realism/Deepfake),
  [`prithivMLmods/AI-vs-Deepfake-vs-Real-Siglip2`](https://huggingface.co/prithivMLmods/AI-vs-Deepfake-vs-Real-Siglip2).
  **Not PAD.**
- **`Qualcomm/*` liveness** — `author=qualcomm&search=liveness` → `[]`; `&search=spoof` → `[]`.
  Only [`qualcomm/MediaPipe-Face-Detection`](https://huggingface.co/qualcomm/MediaPipe-Face-Detection),
  `qualcomm/Lightweight-Face-Detection`, `qualcomm/YoloV5-Face` — **all detectors, no liveness**.
- **`google/*` liveness** — none. Google's edge face models ship via MediaPipe (§4), not HF.
- **`deepinsight` on HF** — `[]`. InsightFace models are **not** on HF.
- **`kurob1993/MiniFASNetV2`** — `apache-2.0`, but contains **only `.gitattributes` + a 31-byte README.
  No weights.**
- **`rikurunico/minifasnet-onnx`** — **only `.gitattributes`. Completely empty.**
- **`kby-ai/face-liveness-detection`** — README only, **no weights**; documents a Docker image gated by a
  **commercial license key** (`contact@kby-ai.com`). Not open-weight.
- **`LWWZH/Mini-Vision-V1/V2/V3`** — **FALSE POSITIVE**: EMNIST handwritten-character CNNs
  (`dataset:emnist`, 47 classes), unrelated to minivision-ai. `AMT72/minivision-models` and
  `SamerMawlawi/minivision-models` are unlicensed `.pt` files with no card.
- `presentation-attack` search and full-text `presentation attack detection` on HF → **zero results**.

---

## 2. ONNX exports — exact URLs, sizes, licenses

**Upstream `minivision-ai/Silent-Face-Anti-Spoofing` ships NO ONNX.** Full repo tree enumerated
(49 entries): only `2.7_80x80_MiniFASNetV2.pth` (1,849,453 B),
`4_0_0_80x80_MiniFASNetV1SE.pth` (1,856,130 B), and a Caffe RetinaFace detector.
**License: Apache-2.0** ([LICENSE](https://github.com/minivision-ai/Silent-Face-Anti-Spoofing/blob/master/LICENSE),
GitHub API `spdx_id: Apache-2.0`, 1,813 stars). Canonical conversion discussion:
[issue #13 "ONNX model !!"](https://github.com/minivision-ai/Silent-Face-Anti-Spoofing/issues/13)
(2020-07-28, closed) — documents the **V1SE SE-module export bug** and a working
`torch.onnx.export` snippet from user `fangfap` (2024-03-23). All ONNX is **community-converted**.

**ONNX Model Zoo has NO PAD/liveness model.** Full 7,197-entry `onnx/models` tree walked;
face content is only `arcface` (recognition) and `ultraface` (detection).

| Source | Exact download URL | Size | License |
|---|---|---|---|
| facenox v1.0.0 (FP32) | `https://github.com/facenox/face-antispoof-onnx/releases/download/v1.0.0/best_model.onnx` | 1,912,594 B | Apache-2.0 |
| facenox v1.0.0 (INT8) | `…/v1.0.0/best_model_quantized.onnx` | 626,197 B | Apache-2.0 |
| facenox v1.0.0 (PyTorch) | `…/v1.0.0/best_model.pth` | 2,965,272 B | Apache-2.0 |
| facenox in-repo INT8 | `https://raw.githubusercontent.com/facenox/face-antispoof-onnx/main/models/best_model_quantized.onnx` | 626,197 B | Apache-2.0 |
| facenox bundled detector | `…/main/models/detector.onnx` | 232,589 B | Apache-2.0 |
| yakhyo `weights` release | `https://github.com/yakhyo/face-anti-spoofing/releases/download/weights/MiniFASNetV2.onnx` | 1,743,581 B | Apache-2.0 (upstream) |
| yakhyo `weights` release | `…/weights/MiniFASNetV1SE.onnx` | 1,742,335 B | Apache-2.0 (upstream) |
| HF garciafido | `https://huggingface.co/garciafido/minifasnet-v2-anti-spoofing-onnx/resolve/main/minifasnet_v2.onnx` | 1,744,116 B | apache-2.0 |
| InsightFace addon | `https://github.com/deepinsight/insightface-model-addons/releases/download/addons/liveness.onnx` | 1,484,006 B | see §3 (non-commercial) |

**`facenox/face-antispoof-onnx`** (266★, Apache-2.0, created 2025-12-07, last push 2026-08-26):
"Optimized MiniFASNetV2-SE implementation". **Parsed the released ONNX**: input
`(batch_size, 3, **128**, 128)` float32 → output `(batch_size, **2**)` — a **128×128, 2-class** model,
*not* the 80×80 3-class upstream. Its
[ARCHITECTURE.md](https://github.com/facenox/face-antispoof-onnx/blob/main/docs/ARCHITECTURE.md)
documents depthwise-separable convs + SE blocks + "a Fourier Transform branch during training".
Its accuracy table (98.20% on "CelebA Spoof, 70k+ samples") is a **self-reported README claim — UNVERIFIED**.

Other community repos (all derived from minivision, none primary):
`QingHeYang/Silent-Face-Anti-Spoofing-onnx` (15★, Apache-2.0, ONNX committed in-repo),
`HeronKyaw/antispoof-onnx-models` (MIT, pre-converted), `AI-DaBingGe/SilentFAS`,
`Ecstaticsweet/face-anti-spoof` (Apache-2.0). **`axisj/...` → 0 search results; no such project found.**

---

## 3. InsightFace 2.0 liveness addon — exact facts

Sources: [docs/liveness.md](https://github.com/deepinsight/insightface/blob/master/python-package/docs/liveness.md),
[python-package/README.md](https://github.com/deepinsight/insightface/blob/master/python-package/README.md),
[CHANGELOG.md](https://github.com/deepinsight/insightface/blob/master/python-package/CHANGELOG.md),
[root README](https://github.com/deepinsight/insightface/blob/master/README.md),
[model_zoo.md](https://github.com/deepinsight/insightface/blob/master/python-package/docs/model_zoo.md),
[server user-guide](https://github.com/deepinsight/insightface/blob/master/server/docs/user-guide.md),
[vendor guide](https://www.insightface.ai/guides/rgb-liveness).

**What it is:** opt-in **RGB liveness** run before recognition. InsightFace 2.0, changelog date
**2026-09-10**. Adapter docstring: *"80x80 RGB liveness adapter with a fixed aligned-mask input gate."*

**How to enable (corrected):** liveness is **NOT** an `allowed_modules` entry — it is a separate
`addons` keyword:

```python
app = FaceAnalysis(name="buffalo_l",
                   allowed_modules=["detection", "recognition"],
                   addons=["liveness"],
                   liveness_mode="normal",      # or "observe"
                   liveness_threshold=0.8)
```

- `liveness_mode`: `"normal"` (default) = recognize only faces whose liveness is `True`;
  `"observe"` = run liveness but recognize regardless.
- `liveness_threshold`: float in `[0,1]`, default `0.8`, equality passes.
- Omitting `addons` disables download, loading, and inference entirely.

**"Silent" vs "non-silent":** the word `silent` **never appears** in `docs/liveness.md`,
`python-package/README.md`, `addons/liveness.py`, or `face_analysis.py` (all grepped). Repo-wide,
`silent` appears only under **InspireFace** (`cpp-package/inspireface/…/ActionLivenessActivity.java`,
`ic_home_silent_liveness.xml`, `rgb_anti_spoofing_adapt.cpp`, `blink_predict_adapt.cpp`), whose feature
matrix lists **"Silent Liveness"** and **"Cooperative Liveness"** as two distinct rows. In InspireFace,
`RBGAntiSpoofingAdapt(int input_size = 112, bool use_softmax = false)` returns `outputs[0][1]` — a
**112×112 single-image** model, authored by Jingyu Yan, dated 2024-10-01. So **"silent liveness" is a
minivision/InspireFace term, not an InsightFace Python API mode.**

**Input requirement:** a **single still image** (`cv2.imread` of a JPEG) plus the detector's
**five-point landmarks**. One alignment per detected face. No multiple frames or video required.
Verbatim from the adapter:

- dedicated fixed **80×80** alignment template, destination landmarks
  `[[32.03,38.06],[47.89,37.98],[40.01,47.08],[33.50,56.36],[46.63,56.29]]`
- rejects crops with **>30%** out-of-bounds (`MAX_OOB_RATIO = 0.30`), fills borders by replication
- **RGB float32 NCHW ÷ 255**
- *"The ONNX output is already a live probability and must not be passed through another softmax."*
- load-time validation: input must be float32 `[N,3,80,80]`, output float32 `[N]`

**Result shape:** `status` ∈ {`"ok"`, `"input_rejected"`}, `is_live` (True/False/None),
`live_score` (float/None), optional `reason`.

**Downloadability — VERIFIED, and NOT in buffalo_l/antelopev2:**

- Separate **"addons" release**, not a model pack. Repo:
  [`deepinsight/insightface-model-addons`](https://github.com/deepinsight/insightface-model-addons)
  (0★, created 2026-09-05, **no license field**). Entire content is a 25-byte README:
  *"InsightFace Model Addons"*.
- Release tag **`addons`** ("Model Addons", published 2026-09-05), single asset **`liveness.onnx`**,
  1,484,006 B, 66 downloads. HTTP 200 confirmed and downloaded.
- Catalog in [`addons/catalog.py`](https://github.com/deepinsight/insightface/blob/master/python-package/insightface/addons/catalog.py):
  `sha256="87a9ac1dbb16a61eec212957e5095e62a8769c1e188af9b0198f253302c4afdb"`,
  `size_bytes=1484006`. **Download sha256 matches exactly.** Installed to
  `~/.insightface/addons/liveness.onnx`.
- **`buffalo_l`, `buffalo_m`, `buffalo_s`, `buffalo_sc`, `antelopev2`** are unchanged legacy packs
  (326/313/159/16/407 MB) with **no liveness component**. 2.0 adds **`raccoon_s` / `raccoon_l`**
  manifest packs — also **no liveness**. Docs: *"Liveness is a separate optional addon and must be
  enabled explicitly."* Server install:
  `docker compose … run --rm models install buffalo_l --accept-license --enable-liveness`,
  file lands at `server/.models/addons/liveness.onnx`.

**License — exact wording VERIFIED:**

- Code: *"The code of InsightFace is released under the MIT License. There is no limitation for both
  academic and commercial usage."* / *"The library code is released under the MIT License, for academic
  and commercial use."*
- Models: *"The training data containing the annotation (and the models trained with these data) are
  available for non-commercial research purposes only."* and *"Both manual-downloading models from our
  github repo and auto-downloading models with our python-library follow the above license policy
  (which is for non-commercial research purposes only)."*
- Model zoo page: *"The pretrained models provided with this library are available for non-commercial
  research purposes only, including both automatically and manually downloaded models."*
- The root README's **2025-11-24 licensing update** routes commercial licensing of recognition models
  (e.g. buffalo_l) to `recognition-oss-pack@insightface.ai`. The liveness addon's own terms are
  **not separately stated anywhere**; the addons repo has no LICENSE file.
  **UNVERIFIED whether the addon inherits the "non-commercial research only" model policy verbatim** —
  the Python README's blanket model statement is the strongest available evidence.

**Underlying paper — UNVERIFIED / none found.** No paper, arXiv ID, or citation appears in
`liveness.md`, the model zoo, the CHANGELOG, the server docs, or the addons repo. Vendor blog posts
describe usage only, no architecture or citation.

**Architecture — determined empirically from the artifact** (the ONNX graph is itself a primary source).
Parsed `liveness.onnx`: `ir_version 7`, opset `ai.onnx 13`, `producer: pytorch 2.14.0`, 99 nodes.
Input `input: float32 [batch,3,80,80]`; output `live_score: float32 [batch]`. Initializer metadata:

```
liveness_output            = "live probability"
liveness_live_class_index  = "1"
liveness_output_formula    = "softmax(source_logits, axis=1)[:,1]"
```

Graph tail: `Flatten → MatMul(liveness.fused_classifier.weight, shape (512,3)) → Softmax →
Gather(idx=1) → live_score`; bias `[-2.777, +2.151, +0.624]`.
Top-level PyTorch module paths: `conv1, conv2_dw, conv_23, conv_3, conv_34, conv_4, conv_45, conv_5,
conv_6_dw, conv_6_flatten, conv_6_sep, fused_classifier`.

**This is the minivision MiniFASNet architecture.** Evidence:

1. Those module names are verbatim the `MiniFASNet.__init__` attribute names in
   [`src/model_lib/MiniFASNet.py`](https://github.com/minivision-ai/Silent-Face-Anti-Spoofing/blob/master/src/model_lib/MiniFASNet.py).
2. All **49 ordered Conv weight shapes are identical** to the known-MiniFASNetV2 export
   (`garciafido/…onnx`) — `[(32,3,3,3), (32,1,3,3), (103,32,1,1), … (512,128,1,1), (512,1,5,5)]`,
   including the `conv6_kernel=(5,5)`.
3. Identical Conv param count **360,384** and PRelu params **2,944**.

**Difference:** InsightFace replaced MiniFASNetV2's `linear`(512→128) + `bn` + `prob` head with a single
**fused** `512→3` classifier (+4,484 params; total 364,868 vs 429,760), and pinned the live class to
index 1. So it is a **re-headed / re-trained MiniFASNetV2-family model** using minivision's 3-class
(print/live/replay) convention — **not a byte-copy** of the published checkpoint.
*(The vendor never states this; treat the minivision lineage as an artifact-level finding, not a
documented claim.)*

**Important class-order caveat:** the live class is **index 1**. Confirmed three ways:
InsightFace's `liveness_live_class_index=1` + highest bias; the LiteRT card ("class 1 = live/real");
and upstream [test.py](https://github.com/minivision-ai/Silent-Face-Anti-Spoofing/blob/master/test.py)
`if label == 1: "Real Face"`. **The garciafido HF card's ordering line
`[live, print-attack, replay-attack]` is wrong/misleading** — its own preprocessing section
(`1 - (p[print] + p[replay])`) is consistent with live=1 instead. Flag this if citing that card.

---

## 4. Google MediaPipe — what exists and what does NOT

**What does NOT exist:** there is **no MediaPipe liveness, anti-spoofing, or "attention" task.**
Both [`face_detector`](https://ai.google.dev/edge/mediapipe/solutions/vision/face_detector) and
[`face_landmarker`](https://ai.google.dev/edge/mediapipe/solutions/vision/face_landmarker) contain
**zero** occurrences of "liveness", "attention", "anti-spoof"/"antispoof", or "presentation attack".
Full documented vision-task list: face_detector, face_landmarker, gesture_recognizer, hand_landmarker,
holistic_landmarker, image_classifier, image_embedder, image_generator, image_segmenter,
interactive_segmenter, object_detector, pose_landmarker — **no liveness/attention task**.
A recursive walk of the **5,476-entry** `google-ai-edge/mediapipe` tree matched
`liveness|antispoof|anti_spoof` on **zero** paths (only `blendshape` files matched).
GitHub repo search for "mediapipe liveness" surfaces only **third-party** projects.

**Face Detector:** models are **BlazeFace (short-range)**, **BlazeFace (full-range)**,
**BlazeFace Sparse (full-range)** — all **128×128, float16**, SSD-like (short) / CenterNet-like (full).
Outputs: bounding boxes + **6 keypoints** (left eye, right eye, nose tip, mouth, left/right eye tragion)
+ confidence. Input may be a **still image, decoded video frames, or live feed**
(`running_mode` ∈ IMAGE/VIDEO/LIVE_STREAM), but there is **no temporal or liveness logic** — every frame
is independent.

- `https://storage.googleapis.com/mediapipe-models/face_detector/blaze_face_short_range/float16/latest/blaze_face_short_range.tflite`
- `https://storage.googleapis.com/mediapipe-models/face_detector/blaze_face_full_range/float16/latest/blaze_face_full_range.tflite`
- `…/blaze_face_full_range_sparse.tflite`

**Face Landmarker — blendshapes VERIFIED (eye blink specifically):** bundle = BlazeFace short-range
(192×192) + FaceMesh-V2 (256×256) + Blendshape (1×146×2), float16; bundle URL
`https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/latest/face_landmarker.task`.
Outputs **478 3-D landmarks** and, with `output_face_blendshapes=True`, **52 blendshape scores**.
Category list read directly from source —
[`face_blendshapes_graph.cc`](https://github.com/google-ai-edge/mediapipe/blob/master/mediapipe/tasks/cc/vision/face_landmarker/face_blendshapes_graph.cc)
declares `kBlendshapeNames` with **`"eyeBlinkLeft"` (index 9)** and **`"eyeBlinkRight"` (index 10)**,
plus `eyeSquint*`, `eyeWide*`, and eight `eyeLook{Up,Down,In,Out}{Left,Right}` gaze-ish channels.
**Blink and gaze signals exist as raw coefficients — but Google does not market them as liveness or
attention**, and no blink-thresholding / challenge-response logic ships. MediaPipe gives the *signal*,
not a PAD decision.

**Licenses — VERIFIED:** MediaPipe **code is Apache-2.0**
([LICENSE](https://github.com/google-ai-edge/mediapipe/blob/master/LICENSE):
*"Apache License / Version 2.0, January 2004"*). **Model cards are Apache-2.0 too** — PDFs downloaded
and text-extracted:

- BlazeFace Short Range card: *"LICENSED UNDER Apache License, Version 2.0"*
- Blendshape V2 card: *"LICENSED UNDER Apache License, Version 2.0"* (52 coefficients, MLP-Mixer, 146 landmarks in)
- FaceMesh V2 card: *"LICENSED UNDER Apache License, Version 2.0"* (MobileNetV2-like, 256×256, 478 landmarks)

Card URLs: `https://storage.googleapis.com/mediapipe-assets/MediaPipe%20BlazeFace%20Model%20Card%20(Short%20Range).pdf`,
`…/Model%20Card%20Blendshape%20V2.pdf`, `…/Model%20Card%20MediaPipe%20Face%20Mesh%20V2.pdf`.
There is **no separate "MediaPipe Models" license file** — each card carries the grant. The BlazeFace
card's out-of-scope list explicitly states *"Any form of surveillance or identity recognition is
explicitly out of scope and not enabled by this technology"* — worth quoting if the report leans on
MediaPipe for biometrics.

---

## 5. OpenCV — `FaceAntiSpoofing` does NOT exist

**Direct answer: no PAD / anti-spoofing / liveness anywhere in OpenCV.** Verified at source level:

- `modules/face/include/opencv2/face/` on **4.x** = `bif.hpp, face_alignment.hpp, facemark.hpp,
  facemarkAAM.hpp, facemarkLBF.hpp, facemark_train.hpp, facerec.hpp, mace.hpp, predict_collector.hpp`.
  On **5.x** = the same nine. **No `antispoofing.hpp`.**
- `modules/face/src/` on 4.x = `bif, eigen_faces, face_alignment, face_alignmentimpl, face_basic,
  face_utils, facemark, facemarkAAM, facemarkLBF, facerec, fisher_faces, getlandmarks, lbph_faces,
  mace, precomp, predict_collector, regtree, trainFacemark`. **No anti-spoofing source.**
- Walked the **entire opencv_contrib 4.x tree (3,957 entries)** for paths matching
  `spoof|liveness|antispoof` → **NONE**.
- `opencv/opencv` `modules/objdetect/include/opencv2/objdetect/` is `aruco_board, aruco_detector,
  aruco_dictionary, barcode, charuco_detector, detection_based_tracker, face, graphical_code_detector,
  objdetect` (4.x) — **`face.hpp` contains only `FaceDetectorYN`**, the YuNet DNN detector
  (bbox + 5 landmarks + score, ONNX,
  `https://github.com/opencv/opencv_zoo/tree/master/models/face_detection_yunet`).
  **No liveness in objdetect.**
- GitHub search: `repo:opencv/opencv_contrib FaceAntiSpoofing` → **`total_count: 0`**;
  `repo:opencv/opencv_contrib antispoofing` → **0**; `repo:opencv/opencv antispoofing` → 1 unrelated
  result (2021 `VideoCapture` issue); `repo:opencv/opencv liveness in:title` → **0**.

**Where the belief comes from:** a GitHub-wide search for `FaceAntiSpoofing` returns 38 results,
**all third-party** — e.g. `syaringan357/Android-MobileFaceNet-MTCNN-FaceAntiSpoofing`,
`pi-null-mezon/FaceAntiSpoofing`, `ngtrphuong/facerecognition`,
`manhdoan291/zaloAI_challenge_FaceAntispoofing`, and a 2026 `TickLabVN/biopass` PR
*"feat(antispoof): add MiniFASv2 model"*. **`FaceAntiSpoofing` is a third-party class/model name
(notably the TFLite `FaceAntiSpoofing.tflite`), not an OpenCV API.** Likewise
`FaceAntiSpoofing::ISPASSIVE` — **UNVERIFIED and almost certainly non-existent**; no OpenCV,
OpenCV-Zoo, or docs source contains it.

**What the `face` module actually contains** (public API): `BasicFaceRecognizer`,
`LBPHFaceRecognizer` (`create()`), `EigenFaceRecognizer`, `FisherFaceRecognizer`, `FaceRecognizerSF`
(DNN feature-extraction wrapper), `MACE`, `BIF`, `Facemark` / `FacemarkAAM` / `FacemarkLBF` /
`FacemarkKazemi` (via `facemark_train.hpp`), `FacemarkTrain`, plus `face_alignment.hpp` and
`predict_collector.hpp`. Its own
[README](https://github.com/opencv/opencv_contrib/blob/4.x/modules/face/README.md) is only:
*"Face recognition techniques — Collection of face recognition techniques: 1. Eigen Faces
2. Fisher Faces 3. Local Binary Pattern Histograms"*. **No pretrained PAD weights ship with OpenCV** —
and since no PAD class exists, there is no model parameter to supply.

**License:** Apache-2.0 (header boilerplate: *"It is subject to the license terms in the LICENSE file
found in the top-level directory"*; `opencv-contrib-python` PyPI metadata `license: Apache 2.0`).
Distribution: the `face` module requires **`opencv-contrib-python`**, not `opencv-python` (PyPI
description: *"Option 2 - Full package (contains both main modules and contrib/extra modules):
`pip install opencv-contrib-python`"*); current version **5.0.0.93**.

*Caveat: `docs.opencv.org` returned **HTTP 403** to every request from this environment (bot
blocking), so the published doxygen pages could not be independently checked for the absence of
`FaceAntiSpoofing` — the raw-source and git-tree evidence above is conclusive regardless.*

---

## 6. Practical bottom line

- **The only mature, genuinely open-weight PAD lineage in this space is MiniFASNet** (minivision,
  Apache-2.0, 80×80, 3-class, single still image). Everything usable traces back to it — via HF
  (`litert-community`, `garciafido`), ONNX (`facenox`, `yakhyo`, `QingHeYang`), or embedded in
  InsightFace's `liveness.onnx` addon (whose weights are **non-commercial research only** despite the
  Apache-2.0-friendly ancestry).
- **Apache-2.0 vs non-commercial is the key fork:** minivision-derived community ports are Apache-2.0
  (commercially usable); the InsightFace addon is not.
- **The one true video/temporal open model found** is
  `vinaybr-0718/Temporal-Face-Liveness-Detection-INT8` (MIT, 10 frames + 8 sensor channels, TFLite INT8)
  — but it requires **hardware sensor inputs** most webcam deployments lack.
- **MediaPipe and OpenCV contribute zero PAD capability.** MediaPipe supplies blink/gaze *coefficients*
  you would have to turn into a liveness decision yourself; OpenCV supplies only
  detection/alignment/recognition.
- **Underlying papers:** MiniFASNet has **no peer-reviewed paper** — only the repo README describing
  Fourier-spectrum auxiliary supervision with the FLOPs/params table (MobileFaceNet 0.224G/0.991M →
  MiniFASNetV1 0.081G/0.414M → MiniFASNetV2 0.081G/0.435M) and self-reported APK metrics
  (FPR 1e-5, TPR 97.8%). **InsightFace's liveness model has no paper at all (UNVERIFIED/none).**
  Treat all accuracy figures in this space as vendor/author self-reported unless independently benchmarked.
