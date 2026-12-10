#ifndef OKAM_CAPTURE_H
#define OKAM_CAPTURE_H

#include "config.h"

typedef struct {
    int ok;
    int jpeg_bytes;
    int clip_bytes;
    int clip_frames;
    char imp_version[64];
} okam_capture_result_t;

/* Initializes T31Z ISP (gc2063 @ I2C 0x37), FrameSource ch0, JPEG ch4,
   and H.264/HEVC ch0; captures one JPEG snapshot + clip_seconds of video
   starting on a keyframe; then cleanly shuts down ISP/IMP. */
int okam_capture_event(const okam_config_t *cfg,
                       const char *jpeg_path,
                       const char *clip_path,
                       okam_capture_result_t *res);

#endif
