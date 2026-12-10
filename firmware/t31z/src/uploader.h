#ifndef OKAM_UPLOADER_H
#define OKAM_UPLOADER_H

#include "config.h"

typedef struct {
    char event_id[64];
    char kind[32];
    int battery_pct;
    int charging;
    int wakeup_reason;
    char snapshot_path[384];
    char clip_path[384];
    char clip_codec[16];
} okam_upload_req_t;

/* Uploads a single event (paired JPEG + clip with SHA-256) to okam-hub
   POST /ingest/events via streaming HTTP/1.1 multipart/form-data.
   Returns 0 on HTTP 200 or 201 (confirmed persisted on Pi), -1 otherwise. */
int okam_upload_event(const okam_config_t *cfg, const okam_upload_req_t *req, int *http_status_out);

/* Persists a queued event manifest into cfg->sd_queue_dir/<event_id>/meta.ini
   and drains all pending events from cfg->sd_queue_dir to okam-hub. */
int okam_queue_save_manifest(const char *event_dir, const okam_upload_req_t *req);
int okam_queue_drain(const okam_config_t *cfg);

#endif
