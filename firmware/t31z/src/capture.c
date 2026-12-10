#include "capture.h"

#include <errno.h>
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>

#ifdef OKAM_USE_IMP
#include <imp/imp_common.h>
#include <imp/imp_encoder.h>
#include <imp/imp_framesource.h>
#include <imp/imp_isp.h>
#include <imp/imp_system.h>

static int write_all(int fd, const void *buf, size_t len) {
    const uint8_t *p = (const uint8_t *)buf;
    size_t left = len;
    while (left > 0) {
        ssize_t n = write(fd, p, left);
        if (n < 0) {
            if (errno == EINTR) continue;
            return -1;
        }
        p += n;
        left -= (size_t)n;
    }
    return 0;
}

static int write_stream_packs(int fd, const IMPEncoderStream *stream, int *written_bytes) {
    uint32_t i;
    for (i = 0; i < stream->packCount; i++) {
        const IMPEncoderPack *pack = &stream->pack[i];
        if (!pack->length) continue;
        uint32_t rem = stream->streamSize - pack->offset;
        if (rem < pack->length) {
            if (write_all(fd, (const void *)(stream->virAddr + pack->offset), rem) < 0)
                return -1;
            if (write_all(fd, (const void *)stream->virAddr, pack->length - rem) < 0)
                return -1;
        } else {
            if (write_all(fd, (const void *)(stream->virAddr + pack->offset), pack->length) < 0)
                return -1;
        }
        if (written_bytes) *written_bytes += (int)pack->length;
    }
    return 0;
}

static int stream_has_keyframe(const IMPEncoderStream *stream, int is_hevc) {
    for (uint32_t i = 0; i < stream->packCount; i++) {
        const IMPEncoderPack *p = &stream->pack[i];
        if (is_hevc) {
            if (p->nalType.h265NalType == IMP_H265_NAL_SLICE_IDR_W_RADL ||
                p->nalType.h265NalType == IMP_H265_NAL_SLICE_IDR_N_LP ||
                p->nalType.h265NalType == IMP_H265_NAL_SPS) {
                return 1;
            }
        } else {
            if (p->nalType.h264NalType == IMP_H264_NAL_SLICE_IDR ||
                p->nalType.h264NalType == IMP_H264_NAL_SPS) {
                return 1;
            }
        }
    }
    return 0;
}

static int parse_cmdline_int(const char *key, int fallback) {
    FILE *fp = fopen("/proc/cmdline", "r");
    if (!fp) return fallback;
    char buf[1024];
    size_t n = fread(buf, 1, sizeof(buf) - 1, fp);
    fclose(fp);
    buf[n] = '\0';
    size_t klen = strlen(key);
    char *p = buf;
    while ((p = strstr(p, key)) != NULL) {
        if (p == buf || p[-1] == ' ' || p[-1] == '\t' || p[-1] == ';') {
            int val = atoi(p + klen);
            if (val > 0) return val;
        }
        p += klen;
    }
    return fallback;
}

int okam_capture_event(const okam_config_t *cfg,
                       const char *jpeg_path,
                       const char *clip_path,
                       okam_capture_result_t *res) {
    memset(res, 0, sizeof(*res));

    IMPVersion ver;
    memset(&ver, 0, sizeof(ver));
    if (IMP_System_GetVersion(&ver) == 0) {
        snprintf(res->imp_version, sizeof(res->imp_version), "%s", ver.aVersion);
    }

    int is_hevc = (strcmp(cfg->codec, "hevc") == 0 || strcmp(cfg->codec, "h265") == 0);
    int cmd_w = parse_cmdline_int("init_vw=", 0);
    int cmd_h = parse_cmdline_int("init_vh=", 0);
    int cmd_nrvbs = parse_cmdline_int("nrvbs=", 0);

    int w = cfg->width > 0 ? cfg->width : 2304;
    int h = cfg->height > 0 ? cfg->height : 1296;
    int nr_vbs = 1;
    if (cmd_w > 0 && cmd_h > 0) {
        /* Zeratul fastboot libimp requires FS ch0 to match /proc/cmdline init_vw/init_vh/nrvbs */
        w = cmd_w;
        h = cmd_h;
    }
    if (cmd_nrvbs > 0) {
        nr_vbs = cmd_nrvbs;
    }
    int fps = cfg->fps > 0 ? cfg->fps : 15;
    int bitrate = cfg->bitrate_kbps > 0 ? cfg->bitrate_kbps : 1500;
    int clip_sec = cfg->clip_seconds > 0 ? cfg->clip_seconds : 10;
    int warmup = cfg->warmup_frames >= 0 ? cfg->warmup_frames : 10;

    int isp_opened = 0, sensor_added = 0, sensor_enabled = 0;
    int sys_inited = 0, tuning_enabled = 0;
    int fs_created = 0, grp_created = 0, vid_chn_ok = 0, jpg_chn_ok = 0;
    int bound = 0, stream_on = 0;
    int rc = -1;

    IMPSensorInfo sinfo;
    memset(&sinfo, 0, sizeof(sinfo));
    sinfo.cbus_type = TX_SENSOR_CONTROL_INTERFACE_I2C;
    sinfo.i2c.addr = 0x37;

    if (IMP_ISP_Open() < 0) {
        fprintf(stderr, "[capture] IMP_ISP_Open failed\n");
        goto cleanup;
    }
    isp_opened = 1;

    /* Probe live-verified BMW1 sensor gc2083 @ 0x37, fallback to gc2063 @ 0x37 */
    int native_w = w, native_h = h;
    const char *sensor_used = "gc2083";
    snprintf(sinfo.name, sizeof(sinfo.name), "gc2083");
    snprintf(sinfo.i2c.type, sizeof(sinfo.i2c.type), "gc2083");
    if (IMP_ISP_AddSensor(&sinfo) < 0) {
        fprintf(stderr, "[capture] gc2083 @ 0x37 failed, trying gc2063 @ 0x37...\n");
        sensor_used = "gc2063";
        snprintf(sinfo.name, sizeof(sinfo.name), "gc2063");
        snprintf(sinfo.i2c.type, sizeof(sinfo.i2c.type), "gc2063");
        if (IMP_ISP_AddSensor(&sinfo) < 0) {
            fprintf(stderr, "[capture] IMP_ISP_AddSensor(gc2083/gc2063 @ 0x37) failed\n");
            goto cleanup;
        }
    }
    sensor_added = 1;
    fprintf(stderr, "[capture] sensor=%s added @ 0x37 (cmdline=%dx%d nrvbs=%d, using %dx%d nrVBs=%d @ %dfps)\n",
            sensor_used, cmd_w, cmd_h, cmd_nrvbs, w, h, nr_vbs, fps);

    if (IMP_ISP_EnableSensor() < 0) {
        fprintf(stderr, "[capture] IMP_ISP_EnableSensor failed\n");
        goto cleanup;
    }
    sensor_enabled = 1;

    if (IMP_System_Init() < 0) {
        fprintf(stderr, "[capture] IMP_System_Init failed\n");
        goto cleanup;
    }
    sys_inited = 1;

    if (IMP_ISP_EnableTuning() == 0) {
        tuning_enabled = 1;
        IMP_ISP_Tuning_SetContrast(128);
        IMP_ISP_Tuning_SetSharpness(128);
        IMP_ISP_Tuning_SetSaturation(128);
        IMP_ISP_Tuning_SetBrightness(128);
        IMP_ISP_Tuning_SetISPRunningMode(IMPISP_RUNNING_MODE_DAY);
        IMP_ISP_Tuning_SetSensorFPS((uint32_t)fps, 1);
    }

    IMPFSChnAttr fs_attr;
    memset(&fs_attr, 0, sizeof(fs_attr));
    fs_attr.pixFmt = PIX_FMT_NV12;
    fs_attr.outFrmRateNum = fps;
    fs_attr.outFrmRateDen = 1;
    fs_attr.nrVBs = nr_vbs;
    fs_attr.type = FS_PHY_CHANNEL;
    fs_attr.crop.enable = 0;
    fs_attr.crop.top = 0;
    fs_attr.crop.left = 0;
    fs_attr.crop.width = native_w;
    fs_attr.crop.height = native_h;
    fs_attr.scaler.enable = 0;
    fs_attr.picWidth = w;
    fs_attr.picHeight = h;
    if (w != native_w || h != native_h) {
        fs_attr.scaler.enable = 1;
        fs_attr.scaler.outwidth = w;
        fs_attr.scaler.outheight = h;
    }
    fprintf(stderr, "[capture] FS ch0: %dx%d scaler=%d nrVBs=%d\n",
            w, h, fs_attr.scaler.enable, fs_attr.nrVBs);

    if (IMP_FrameSource_CreateChn(0, &fs_attr) < 0 ||
        IMP_FrameSource_SetChnAttr(0, &fs_attr) < 0) {
        fprintf(stderr, "[capture] FrameSource ch0 init failed (%dx%d)\n", w, h);
        goto cleanup;
    }
    fs_created = 1;

    if (IMP_Encoder_CreateGroup(0) < 0) {
        fprintf(stderr, "[capture] IMP_Encoder_CreateGroup(0) failed\n");
        goto cleanup;
    }
    grp_created = 1;

    /* Video encoder channel 0 (H.264 Main or HEVC Main) */
    IMPEncoderChnAttr vid_attr;
    memset(&vid_attr, 0, sizeof(vid_attr));
    IMPEncoderProfile profile = is_hevc ? IMP_ENC_PROFILE_HEVC_MAIN : IMP_ENC_PROFILE_AVC_MAIN;
    if (IMP_Encoder_SetDefaultParam(&vid_attr, profile, IMP_ENC_RC_MODE_CAPPED_QUALITY,
                                    (uint16_t)w, (uint16_t)h,
                                    (uint32_t)fps, 1, (uint32_t)(fps * 2), 2, -1,
                                    (uint32_t)bitrate) < 0) {
        fprintf(stderr, "[capture] IMP_Encoder_SetDefaultParam(video) failed\n");
        goto cleanup;
    }
    if (IMP_Encoder_CreateChn(0, &vid_attr) < 0 ||
        IMP_Encoder_RegisterChn(0, 0) < 0) {
        fprintf(stderr, "[capture] Video encoder ch0 create/register failed\n");
        goto cleanup;
    }
    vid_chn_ok = 1;

    /* Share video ch0 rmem buffer with JPEG ch4 to fit comfortably in 24MB T31Z rmem at 2304x1296 */
    int bsrc = IMP_Encoder_SetbufshareChn(4, 0);
    if (bsrc < 0) {
        fprintf(stderr, "[capture] note: IMP_Encoder_SetbufshareChn(4, 0) rc=%d (continuing)\n", bsrc);
    }

    /* JPEG snapshot channel 4 registered to group 0 */
    IMPEncoderChnAttr jpg_attr;
    memset(&jpg_attr, 0, sizeof(jpg_attr));
    if (IMP_Encoder_SetDefaultParam(&jpg_attr, IMP_ENC_PROFILE_JPEG, IMP_ENC_RC_MODE_FIXQP,
                                    (uint16_t)w, (uint16_t)h,
                                    (uint32_t)fps, 1, 0, 0, 25, 0) < 0) {
        fprintf(stderr, "[capture] IMP_Encoder_SetDefaultParam(jpeg) failed\n");
        goto cleanup;
    }
    if (IMP_Encoder_CreateChn(4, &jpg_attr) < 0 ||
        IMP_Encoder_RegisterChn(0, 4) < 0) {
        fprintf(stderr, "[capture] JPEG encoder ch4 create/register failed\n");
        goto cleanup;
    }
    jpg_chn_ok = 1;

    IMPCell fs_cell = { DEV_ID_FS, 0, 0 };
    IMPCell enc_cell = { DEV_ID_ENC, 0, 0 };
    if (IMP_System_Bind(&fs_cell, &enc_cell) < 0) {
        fprintf(stderr, "[capture] IMP_System_Bind(FS0->ENC0) failed\n");
        goto cleanup;
    }
    bound = 1;

    if (IMP_FrameSource_EnableChn(0) < 0) {
        fprintf(stderr, "[capture] IMP_FrameSource_EnableChn(0) failed\n");
        goto cleanup;
    }
    stream_on = 1;

    /* Allow ISP AE/AWB to settle before snapping */
    if (warmup > 0) {
        usleep((useconds_t)(warmup * (1000000 / fps)));
    }

    /* 1. Capture JPEG snapshot */
    if (jpeg_path && jpeg_path[0]) {
        int jrc = IMP_Encoder_StartRecvPic(4);
        if (jrc == 0) {
            int prc = IMP_Encoder_PollingStream(4, 3000);
            if (prc == 0) {
                IMPEncoderStream jstream;
                memset(&jstream, 0, sizeof(jstream));
                int grc = IMP_Encoder_GetStream(4, &jstream, 1);
                if (grc == 0) {
                    int jfd = open(jpeg_path, O_WRONLY | O_CREAT | O_TRUNC, 0644);
                    if (jfd >= 0) {
                        write_stream_packs(jfd, &jstream, &res->jpeg_bytes);
                        close(jfd);
                    }
                    IMP_Encoder_ReleaseStream(4, &jstream);
                } else {
                    fprintf(stderr, "[capture] JPEG GetStream failed rc=%d\n", grc);
                }
            } else {
                fprintf(stderr, "[capture] JPEG PollingStream timeout/err rc=%d\n", prc);
            }
            IMP_Encoder_StopRecvPic(4);
        } else {
            fprintf(stderr, "[capture] JPEG StartRecvPic(4) failed rc=%d\n", jrc);
        }
    }

    /* 2. Capture H.264 / HEVC video clip starting on IDR keyframe */
    if (clip_path && clip_path[0] && clip_sec > 0) {
        int total_frames = fps * clip_sec;
        int cfd = open(clip_path, O_WRONLY | O_CREAT | O_TRUNC, 0644);
        if (cfd >= 0) {
            int vrc = IMP_Encoder_StartRecvPic(0);
            if (vrc == 0) {
                IMP_Encoder_RequestIDR(0);
                int got_idr = 0;
                int saved = 0;
                int consec_timeouts = 0;
                int max_polls = total_frames + fps * 3;
                for (int p = 0; p < max_polls && saved < total_frames; p++) {
                    if (IMP_Encoder_PollingStream(0, 1000) < 0) {
                        consec_timeouts++;
                        fprintf(stderr, "[capture] video PollingStream(0) timeout #%d\n", consec_timeouts);
                        if (consec_timeouts >= 5) {
                            fprintf(stderr, "[capture] aborting video loop after %d consecutive timeouts\n",
                                    consec_timeouts);
                            break;
                        }
                        continue;
                    }
                    consec_timeouts = 0;
                    IMPEncoderStream vstream;
                    memset(&vstream, 0, sizeof(vstream));
                    if (IMP_Encoder_GetStream(0, &vstream, 1) < 0) continue;
                    if (!got_idr && stream_has_keyframe(&vstream, is_hevc)) {
                        got_idr = 1;
                    }
                    if (got_idr) {
                        if (write_stream_packs(cfd, &vstream, &res->clip_bytes) == 0) {
                            saved++;
                        }
                    }
                    IMP_Encoder_ReleaseStream(0, &vstream);
                }
                res->clip_frames = saved;
                IMP_Encoder_StopRecvPic(0);
            } else {
                fprintf(stderr, "[capture] video StartRecvPic(0) failed rc=%d\n", vrc);
            }
            close(cfd);
            if (res->clip_bytes == 0) {
                unlink(clip_path);
            }
        }
    }
    fprintf(stderr, "[capture] done: jpeg=%dB clip=%dB frames=%d\n",
            res->jpeg_bytes, res->clip_bytes, res->clip_frames);

    if (res->jpeg_bytes > 0 || res->clip_bytes > 0) {
        res->ok = 1;
        rc = 0;
    }

cleanup:
    if (stream_on) IMP_FrameSource_DisableChn(0);
    if (bound) {
        IMPCell fs_cell = { DEV_ID_FS, 0, 0 };
        IMPCell enc_cell = { DEV_ID_ENC, 0, 0 };
        IMP_System_UnBind(&fs_cell, &enc_cell);
    }
    if (jpg_chn_ok) {
        IMP_Encoder_UnRegisterChn(4);
        IMP_Encoder_DestroyChn(4);
    }
    if (vid_chn_ok) {
        IMP_Encoder_UnRegisterChn(0);
        IMP_Encoder_DestroyChn(0);
    }
    if (grp_created) IMP_Encoder_DestroyGroup(0);
    if (fs_created) IMP_FrameSource_DestroyChn(0);
    if (sys_inited) IMP_System_Exit();
    if (sensor_enabled) IMP_ISP_DisableSensor();
    if (sensor_added) IMP_ISP_DelSensor(&sinfo);
    if (tuning_enabled) IMP_ISP_DisableTuning();
    if (isp_opened) IMP_ISP_Close();
    return rc;
}

#else
/* Host simulation build without libimp */
int okam_capture_event(const okam_config_t *cfg,
                       const char *jpeg_path,
                       const char *clip_path,
                       okam_capture_result_t *res) {
    (void)cfg;
    memset(res, 0, sizeof(*res));
    snprintf(res->imp_version, sizeof(res->imp_version), "host-stub");
    if (jpeg_path && jpeg_path[0]) {
        static const uint8_t stub_jpg[] = { 0xff, 0xd8, 0xff, 0xe0, 'O', 'K', 'A', 'M', 0xff, 0xd9 };
        FILE *fp = fopen(jpeg_path, "wb");
        if (fp) {
            fwrite(stub_jpg, 1, sizeof(stub_jpg), fp);
            fclose(fp);
            res->jpeg_bytes = (int)sizeof(stub_jpg);
        }
    }
    if (clip_path && clip_path[0]) {
        static const uint8_t stub_mp4[] = { 0,0,0,0x18,'f','t','y','p','i','s','o','m',0,0,0,0,'i','s','o','m','m','p','4','1' };
        FILE *fp = fopen(clip_path, "wb");
        if (fp) {
            fwrite(stub_mp4, 1, sizeof(stub_mp4), fp);
            fclose(fp);
            res->clip_bytes = (int)sizeof(stub_mp4);
            res->clip_frames = 1;
        }
    }
    res->ok = 1;
    return 0;
}
#endif
