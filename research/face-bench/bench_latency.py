#!/usr/bin/env python3
"""
CPU latency benchmark for open-source local face recognition stacks.

Target host: WSL2, Intel i5-12500H, 6 logical CPUs, AVX2+FMA, NO AVX-512, no CUDA.
Reports per-stage latency: detection / alignment / embedding.

All numbers produced here are MEASURED on the actual deployment target.
"""
import os, sys, time, json, statistics, argparse
import numpy as np
import cv2

os.environ.setdefault("OMP_NUM_THREADS", "6")

HERE = os.path.dirname(os.path.abspath(__file__))
MODELS = os.path.join(HERE, "models")
IMGS = os.path.join(HERE, "imgs")

import onnxruntime as ort

print("=" * 78)
print("ENVIRONMENT")
print("=" * 78)
print(f"onnxruntime      : {ort.__version__}")
print(f"opencv           : {cv2.__version__}")
print(f"numpy            : {np.__version__}")
print(f"providers        : {ort.get_available_providers()}")
try:
    so = ort.SessionOptions()
    print(f"ORT intra-op thr : {so.intra_op_num_threads} (0 = all cores)")
    print(f"ORT graph-opt    : {so.graph_optimization_level}")
except Exception as e:
    print("ORT session opts :", e)
print(f"cpu count        : {os.cpu_count()}")


def timeit(fn, warmup=3, runs=20):
    """Return (median_ms, mean_ms, p95_ms, stdev_ms) for fn()."""
    for _ in range(warmup):
        fn()
    ts = []
    for _ in range(runs):
        t0 = time.perf_counter()
        fn()
        ts.append((time.perf_counter() - t0) * 1000.0)
    ts.sort()
    return (statistics.median(ts), statistics.mean(ts),
            ts[int(0.95 * (len(ts) - 1))], statistics.stdev(ts) if len(ts) > 1 else 0.0)


RESULTS = {}


def record(group, name, stats, note=""):
    med, mean, p95, sd = stats
    RESULTS.setdefault(group, []).append(
        dict(name=name, median_ms=round(med, 2), mean_ms=round(mean, 2),
             p95_ms=round(p95, 2), stdev_ms=round(sd, 2), note=note))
    print(f"  {name:<42} median {med:8.2f} ms   mean {mean:8.2f}   p95 {p95:8.2f}   sd {sd:6.2f}")


# ---------------------------------------------------------------- test imagery
def load_img(p):
    im = cv2.imread(p)
    if im is None:
        raise SystemExit(f"missing image {p}")
    return im


obama = load_img(os.path.join(IMGS, "obama.jpg"))
two_people = load_img(os.path.join(IMGS, "two_people.jpg"))
astronaut = load_img(os.path.join(IMGS, "astronaut.png"))

# Canonical cloud-event frame: 640x360 (the camera's cloud event thumbnail size)
CLOUD_W, CLOUD_H = 640, 360
# Canonical live-stream frame: 2304x1296
LIVE_W, LIVE_H = 2304, 1296


def fit_into(img, W, H, interp=cv2.INTER_AREA):
    """Letterbox-resize img into a WxH canvas (black background)."""
    canvas = np.zeros((H, W, 3), np.uint8)
    ih, iw = img.shape[:2]
    s = min(W / iw, H / ih)
    nw, nh = max(1, int(iw * s)), max(1, int(ih * s))
    r = cv2.resize(img, (nw, nh), interpolation=interp)
    x, y = (W - nw) // 2, (H - nh) // 2
    canvas[y:y + nh, x:x + nw] = r
    return canvas


def make_frame_with_face(img, face_w, W=CLOUD_W, H=CLOUD_H):
    """Paste a face at approximately `face_w` px wide into a WxH frame.

    Uses a frontal face crop from obama.jpg/astronaut.png as the source so the
    'face' occupies a known pixel width in the resulting frame.
    """
    # tight frontal face crops (hand-verified against the detectors below)
    if img is obama:
        crop = img[200:560, 300:640]      # obama frontal
    elif img is astronaut:
        crop = img[60:400, 130:430]       # Eileen Collins frontal
    else:
        crop = img
    ch, cw = crop.shape[:2]
    s = face_w / cw
    nw, nh = max(1, int(cw * s)), max(1, int(ch * s))
    small = cv2.resize(crop, (nw, nh), interpolation=cv2.INTER_AREA)
    # JPEG round-trip at the thumbnail-ish quality to be realistic
    ok, enc = cv2.imencode(".jpg", small, [cv2.IMWRITE_JPEG_QUALITY, 80])
    if ok:
        small = cv2.imdecode(enc, cv2.IMREAD_COLOR)
    frame = np.full((H, W, 3), 40, np.uint8)
    y0 = max(0, (H - nh) // 2)
    x0 = max(0, (W - nw) // 2)
    frame[y0:y0 + min(nh, H - y0), x0:x0 + min(nw, W - x0)] = \
        small[:min(nh, H - y0), :min(nw, W - x0)]
    return frame


# ============================================================ 1. DETECTORS
print()
print("=" * 78)
print("1. FACE DETECTION")
print("=" * 78)

def yunet_detect(detector, img):
    """OpenCV 4 returns (retval, faces); OpenCV 5 returns faces only."""
    out = detector.detect(img)
    if isinstance(out, tuple):
        return out[1]
    return out


cloud_frame = fit_into(obama, CLOUD_W, CLOUD_H)
live_frame_y = fit_into(obama, LIVE_W, LIVE_H)

# ---- 1a. OpenCV YuNet (opencv_zoo, MIT license) ----
yunet_path = os.path.join(MODELS, "yunet_2023mar.onnx")
if os.path.exists(yunet_path):
    det = cv2.FaceDetectorYN.create(yunet_path, "", (CLOUD_W, CLOUD_H),
                                    score_threshold=0.6, nms_threshold=0.3, top_k=5000)

    def yunet_cloud():
        det.setInputSize((CLOUD_W, CLOUD_H))
        return yunet_detect(det, cloud_frame)

    f = yunet_cloud()
    print(f"  [YuNet 640x360] faces found in cloud frame: {0 if f is None else len(f)}")
    record("detection", "YuNet 640x360 (1 face)", timeit(yunet_cloud),
           "opencv_zoo, MIT, 232 KB")

    def yunet_live():
        det.setInputSize((LIVE_W, LIVE_H))
        return yunet_detect(det, live_frame_y)

    record("detection", "YuNet 2304x1296 (live stream)", timeit(yunet_live, runs=10),
           "8.1x the pixels of 640x360")

    # multi-face
    tf = fit_into(two_people, CLOUD_W, CLOUD_H)
    def yunet_multi():
        det.setInputSize((CLOUD_W, CLOUD_H))
        return yunet_detect(det, tf)
    fm = yunet_multi()
    print(f"  [YuNet 640x360] faces found in two_people frame: {0 if fm is None else len(fm)}")
    record("detection", "YuNet 640x360 (2 faces)", timeit(yunet_multi),
           "cost is ~flat in #faces (single shot)")

# ---- 1b. InsightFace SCRFD det_500m (buffalo_sc) ----
sys.path.insert(0, HERE)
from insightface.model_zoo import get_model

scrfd500 = os.path.join(MODELS, "buffalo_sc", "det_500m.onnx")
if os.path.exists(scrfd500):
    m = get_model(scrfd500)
    m.prepare(ctx_id=-1, input_size=(640, 640), det_thresh=0.5)
    rec = m.detect(cloud_frame)
    print(f"  [SCRFD-500M] faces found in cloud frame: {len(rec[0]) if rec[0] is not None else 0}")
    record("detection", "SCRFD-500M (buffalo_sc) 640x640", timeit(lambda: m.detect(cloud_frame)),
           "2.5 MB, non-commercial weights")
    # NOTE: the shipped SCRFD ONNX has a STATIC 640x640 input. Feeding 2304x1296
    # raises a broadcast error inside insightface's decoder, i.e. you cannot
    # simply hand it the live frame. Two workarounds, both measured here:
    #   (a) downscale the whole live frame to 640x640
    #   (b) tile the live frame into 640x640 windows
    ds = cv2.resize(live_frame_y, (640, 640), interpolation=cv2.INTER_AREA)
    record("detection", "SCRFD-500M, live frame downscaled->640",
           timeit(lambda: m.detect(ds), runs=10),
           "whole 2304x1296 squeezed to 640x640 (small faces shrink 3.6x)")

    def scrfd_tiled():
        out = []
        step = 512
        for ty in range(0, LIVE_H - 128, step):
            for tx in range(0, LIVE_W - 128, step):
                tile = live_frame_y[ty:ty + 640, tx:tx + 640]
                if tile.shape[0] < 640 or tile.shape[1] < 640:
                    tile = cv2.copyMakeBorder(tile, 0, 640 - tile.shape[0],
                                              0, 640 - tile.shape[1],
                                              cv2.BORDER_CONSTANT, value=(0, 0, 0))
                r = m.detect(tile)
                if r[0] is not None:
                    out.append(len(r[0]))
        return out

    ntile = len(range(0, LIVE_H - 128, 512)) * len(range(0, LIVE_W - 128, 512))
    record("detection", f"SCRFD-500M, live tiled ({ntile} tiles)",
           timeit(scrfd_tiled, warmup=1, runs=5),
           f"{ntile} forward passes - the honest cost of full-res detection")

scrfd10g = os.path.join(MODELS, "buffalo_l", "det_10g.onnx")
if os.path.exists(scrfd10g):
    m10 = get_model(scrfd10g)
    m10.prepare(ctx_id=-1, input_size=(640, 640), det_thresh=0.5)
    r10 = m10.detect(cloud_frame)
    print(f"  [SCRFD-10G] faces found in cloud frame: {len(r10[0]) if r10[0] is not None else 0}")
    record("detection", "SCRFD-10G (buffalo_l) 640x640", timeit(lambda: m10.detect(cloud_frame)),
           "16.9 MB, non-commercial weights")

# ---- 1c. dlib HOG (no dlib installed; report availability only) ----
print("  [dlib HOG / CNN] skipped - dlib not installed in this venv")

# ============================================================ 2. EMBEDDERS
print()
print("=" * 78)
print("2. FACE EMBEDDING (112x112 aligned crop)")
print("=" * 78)

face112 = cv2.resize(obama[200:560, 300:640], (112, 112), interpolation=cv2.INTER_AREA)

# ---- 2a. OpenCV SFace ----
sface_path = os.path.join(MODELS, "sface_2021dec.onnx")
if os.path.exists(sface_path):
    sess = ort.InferenceSession(sface_path, providers=["CPUExecutionProvider"])
    inp = sess.get_inputs()[0]
    print(f"  [SFace] input {inp.name} {inp.shape} {inp.type}")

    def sface_run():
        blob = cv2.dnn.blobFromImage(face112, 1.0 / 255, (112, 112), (0, 0, 0), swapRB=True)
        return sess.run(None, {inp.name: blob})

    record("embedding", "SFace / MobileFaceNet (ONNX)", timeit(sface_run),
           "opencv_zoo, Apache-2.0, 37 MB")

# ---- 2b. InsightFace w600k_mbf (buffalo_sc recognition) ----
mbf_path = os.path.join(MODELS, "buffalo_sc", "w600k_mbf.onnx")
if os.path.exists(mbf_path):
    rec_mbf = get_model(mbf_path)
    rec_mbf.prepare(ctx_id=-1)
    print(f"  [w600k_mbf] input {rec_mbf.input_shape}")
    e = rec_mbf.get_feat(face112)
    print(f"  [w600k_mbf] embedding shape {e.shape}")
    record("embedding", "ArcFace w600k_mbf (MobileFaceNet)", timeit(lambda: rec_mbf.get_feat(face112)),
           "buffalo_sc, non-commercial weights, 13.6 MB")

r50_path = os.path.join(MODELS, "buffalo_l", "w600k_r50.onnx")
if os.path.exists(r50_path):
    rec_r50 = get_model(r50_path)
    rec_r50.prepare(ctx_id=-1)
    print(f"  [w600k_r50] input {rec_r50.input_shape}")
    e = rec_r50.get_feat(face112)
    print(f"  [w600k_r50] embedding shape {e.shape}")
    record("embedding", "ArcFace w600k_r50 (ResNet-50)", timeit(lambda: rec_r50.get_feat(face112), runs=10),
           "buffalo_l, non-commercial weights, 166 MB")

# ============================================================ 3. END-TO-END
print()
print("=" * 78)
print("3. END-TO-END (detect -> align -> embed), single face")
print("=" * 78)

if os.path.exists(scrfd500) and os.path.exists(mbf_path):
    from insightface.app import FaceAnalysis
    app = FaceAnalysis(name="buffalo_sc", root=os.path.join(MODELS, ".."),
                       providers=["CPUExecutionProvider"])
    app.prepare(ctx_id=-1, det_size=(640, 640), det_thresh=0.5)
    got = app.get(cloud_frame)
    print(f"  [buffalo_sc full pipeline] faces: {len(got)}")
    record("end2end", "buffalo_sc: detect+align+embed", timeit(lambda: app.get(cloud_frame)),
           "SC? 640x360 cloud thumbnail, 1 face")

    live_small = fit_into(obama, LIVE_W, LIVE_H)
    record("end2end", "buffalo_sc on 2304x1296", timeit(lambda: app.get(live_small), runs=10),
           "live P2P frame")

if os.path.exists(scrfd10g) and os.path.exists(r50_path):
    from insightface.app import FaceAnalysis
    appl = FaceAnalysis(name="buffalo_l", root=os.path.join(MODELS, ".."),
                        providers=["CPUExecutionProvider"])
    appl.prepare(ctx_id=-1, det_size=(640, 640), det_thresh=0.5)
    gotl = appl.get(cloud_frame)
    print(f"  [buffalo_l full pipeline] faces: {len(gotl)}")
    record("end2end", "buffalo_l: detect+align+embed", timeit(lambda: appl.get(cloud_frame), runs=10),
           "heaviest realistic stack")

# ============================================================ 4. GALLERY MATCH
print()
print("=" * 78)
print("4. GALLERY MATCHING (pure numpy, no model)")
print("=" * 78)

for dim, ngal in [(512, 100), (512, 1000), (128, 100)]:
    G = np.random.randn(ngal, dim).astype(np.float32)
    G /= np.linalg.norm(G, axis=1, keepdims=True)
    q = np.random.randn(dim).astype(np.float32)
    q /= np.linalg.norm(q)
    record("matching", f"cosine vs {ngal} x {dim}-d gallery",
           timeit(lambda: G @ q, warmup=10, runs=200), "negligible vs inference")

# ============================================================ 5. SMALL FACES
print()
print("=" * 78)
print("5. SMALL-FACE DETECTION (the decisive experiment)")
print("=" * 78)
print("  Pasting a real frontal face at controlled pixel widths into a 640x360")
print("  JPEG-80 frame (mimicking cloud event thumbnails), then asking each")
print("  detector whether it finds the face.")
print()

widths = [20, 24, 30, 36, 45, 60, 75, 90, 120, 160]
smallface = {}

detectors = {}
if os.path.exists(yunet_path):
    def mk_yunet():
        d = cv2.FaceDetectorYN.create(yunet_path, "", (CLOUD_W, CLOUD_H),
                                      score_threshold=0.5, nms_threshold=0.3, top_k=5000)
        return lambda img: (d.setInputSize((img.shape[1], img.shape[0])), yunet_detect(d, img))[1]
    detectors["YuNet"] = mk_yunet()

if os.path.exists(scrfd500):
    m500 = get_model(scrfd500)
    m500.prepare(ctx_id=-1, input_size=(640, 640), det_thresh=0.5)
    detectors["SCRFD-500M"] = lambda img: m500.detect(img)[0]

if os.path.exists(scrfd10g):
    m10g = get_model(scrfd10g)
    m10g.prepare(ctx_id=-1, input_size=(640, 640), det_thresh=0.5)
    detectors["SCRFD-10G"] = lambda img: m10g.detect(img)[0]

hdr = f"  {'face_w':>7} | " + " | ".join(f"{k:>12}" for k in detectors) + " |  det_ms(YuNet)"
print(hdr)
print("  " + "-" * (len(hdr) + 4))

smallface_rows = []
for w in widths:
    frame = make_frame_with_face(obama, w)
    row = {"face_w": w}
    cells = []
    for name, fn in detectors.items():
        try:
            r = fn(frame)
            n = 0 if r is None else len(r)
        except Exception as ex:
            n = f"ERR"
        row[name] = n
        cells.append(f"{n:>12}")
    # timing at this size
    if "YuNet" in detectors:
        tm = timeit(lambda: detectors["YuNet"](frame), warmup=2, runs=8)[0]
        row["yunet_ms"] = round(tm, 2)
        tcell = f"  {tm:8.2f}"
    else:
        tcell = ""
    smallface_rows.append(row)
    print(f"  {w:>7} | " + " | ".join(cells) + f" |{tcell}")

RESULTS["small_face_detection"] = smallface_rows

# ============================================================ 6. QUALITY METRICS
print()
print("=" * 78)
print("6. QUALITY-GATING METRIC COST (Laplacian variance / blur)")
print("=" * 78)
gray = cv2.cvtColor(cloud_frame, cv2.COLOR_BGR2GRAY)
record("quality", "Laplacian variance on 640x360 gray",
       timeit(lambda: cv2.Laplacian(gray, cv2.CV_64F).var(), warmup=10, runs=100), "blur gate")
small_gray = cv2.cvtColor(cv2.resize(obama[200:560, 300:640], (112, 112)), cv2.COLOR_BGR2GRAY)
record("quality", "Laplacian variance on 112x112 face crop",
       timeit(lambda: cv2.Laplacian(small_gray, cv2.CV_64F).var(), warmup=10, runs=200), "blur gate per face")

# ============================================================ SAVE
out = os.path.join(HERE, "results_latency.json")
with open(out, "w") as f:
    json.dump(RESULTS, f, indent=2)
print()
print(f"wrote {out}")
