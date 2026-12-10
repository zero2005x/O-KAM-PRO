#include "uploader.h"
#include "sha256.h"

#include <arpa/inet.h>
#include <dirent.h>
#include <errno.h>
#include <netdb.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <unistd.h>

static int send_all(int fd, const void *buf, size_t len) {
    const uint8_t *p = (const uint8_t *)buf;
    size_t left = len;
    while (left > 0) {
        ssize_t n = send(fd, p, left, 0);
        if (n < 0) {
            if (errno == EINTR) continue;
            return -1;
        }
        p += n;
        left -= (size_t)n;
    }
    return 0;
}

static int send_file_stream(int fd, const char *path) {
    FILE *fp = fopen(path, "rb");
    if (!fp) return -1;
    uint8_t buf[8192];
    size_t n;
    int rc = 0;
    while ((n = fread(buf, 1, sizeof(buf), fp)) > 0) {
        if (send_all(fd, buf, n) < 0) {
            rc = -1;
            break;
        }
    }
    if (ferror(fp)) rc = -1;
    fclose(fp);
    return rc;
}

static long file_size(const char *path) {
    struct stat st;
    if (!path || !path[0]) return -1;
    if (stat(path, &st) != 0 || !S_ISREG(st.st_mode)) return -1;
    return (long)st.st_size;
}

static int tcp_connect_timeout(const char *host, int port, int timeout_sec) {
    struct addrinfo hints, *res = NULL, *rp;
    memset(&hints, 0, sizeof(hints));
    hints.ai_family = AF_INET;
    hints.ai_socktype = SOCK_STREAM;
    char port_str[16];
    snprintf(port_str, sizeof(port_str), "%d", port);

    if (getaddrinfo(host, port_str, &hints, &res) != 0 || !res) {
        return -1;
    }
    int fd = -1;
    for (rp = res; rp; rp = rp->ai_next) {
        fd = socket(rp->ai_family, rp->ai_socktype, rp->ai_protocol);
        if (fd < 0) continue;
        struct timeval tv;
        tv.tv_sec = timeout_sec;
        tv.tv_usec = 0;
        setsockopt(fd, SOL_SOCKET, SO_RCVTIMEO, &tv, sizeof(tv));
        setsockopt(fd, SOL_SOCKET, SO_SNDTIMEO, &tv, sizeof(tv));
        if (connect(fd, rp->ai_addr, rp->ai_addrlen) == 0) {
            break;
        }
        close(fd);
        fd = -1;
    }
    freeaddrinfo(res);
    return fd;
}

int okam_upload_event(const okam_config_t *cfg, const okam_upload_req_t *req, int *http_status_out) {
    if (http_status_out) *http_status_out = 0;
    if (!cfg || !cfg->hub_host[0] || cfg->hub_port <= 0) {
        fprintf(stderr, "[uploader] hub_host/hub_port not configured\n");
        return -1;
    }

    long snap_sz = file_size(req->snapshot_path);
    long clip_sz = file_size(req->clip_path);
    char snap_sha[65] = "";
    char clip_sha[65] = "";
    if (snap_sz > 0 && okam_sha256_file_hex(req->snapshot_path, snap_sha) != 0) {
        snap_sz = -1;
    }
    if (clip_sz > 0 && okam_sha256_file_hex(req->clip_path, clip_sha) != 0) {
        clip_sz = -1;
    }

    static const char *B = "----OkamDoorbellBoundary7f3a9c";
    char fields[2048];
    int flen = snprintf(
        fields, sizeof(fields),
        "--%s\r\nContent-Disposition: form-data; name=\"camera_id\"\r\n\r\n%s\r\n"
        "--%s\r\nContent-Disposition: form-data; name=\"event_id\"\r\n\r\n%s\r\n"
        "--%s\r\nContent-Disposition: form-data; name=\"kind\"\r\n\r\n%s\r\n"
        "--%s\r\nContent-Disposition: form-data; name=\"battery_pct\"\r\n\r\n%d\r\n"
        "--%s\r\nContent-Disposition: form-data; name=\"charging\"\r\n\r\n%d\r\n"
        "--%s\r\nContent-Disposition: form-data; name=\"wakeup_reason\"\r\n\r\n%d\r\n"
        "--%s\r\nContent-Disposition: form-data; name=\"clip_codec\"\r\n\r\n%s\r\n"
        "--%s\r\nContent-Disposition: form-data; name=\"snapshot_sha256\"\r\n\r\n%s\r\n"
        "--%s\r\nContent-Disposition: form-data; name=\"clip_sha256\"\r\n\r\n%s\r\n",
        B, cfg->camera_id,
        B, req->event_id,
        B, req->kind[0] ? req->kind : "doorbell",
        B, req->battery_pct,
        B, req->charging,
        B, req->wakeup_reason,
        B, req->clip_codec[0] ? req->clip_codec : "h264",
        B, snap_sha,
        B, clip_sha
    );
    if (flen <= 0 || (size_t)flen >= sizeof(fields)) return -1;

    char snap_hdr[256] = "";
    int snap_hdr_len = 0;
    if (snap_sz > 0) {
        snap_hdr_len = snprintf(
            snap_hdr, sizeof(snap_hdr),
            "--%s\r\nContent-Disposition: form-data; name=\"snapshot\"; filename=\"snap.jpg\"\r\n"
            "Content-Type: image/jpeg\r\n\r\n",
            B);
    }

    char clip_hdr[256] = "";
    int clip_hdr_len = 0;
    if (clip_sz > 0) {
        clip_hdr_len = snprintf(
            clip_hdr, sizeof(clip_hdr),
            "--%s\r\nContent-Disposition: form-data; name=\"clip\"; filename=\"clip.%s\"\r\n"
            "Content-Type: application/octet-stream\r\n\r\n",
            B, req->clip_codec[0] ? req->clip_codec : "h264");
    }

    char trailer[64];
    int trailer_len = snprintf(trailer, sizeof(trailer), "--%s--\r\n", B);

    long long body_len = flen + trailer_len;
    if (snap_sz > 0) body_len += snap_hdr_len + snap_sz + 2;
    if (clip_sz > 0) body_len += clip_hdr_len + clip_sz + 2;

    char http_hdr[1024];
    int hlen;
    if (cfg->hub_token[0]) {
        hlen = snprintf(
            http_hdr, sizeof(http_hdr),
            "POST /ingest/events HTTP/1.1\r\n"
            "Host: %s:%d\r\n"
            "Authorization: Bearer %s\r\n"
            "Content-Type: multipart/form-data; boundary=%s\r\n"
            "Content-Length: %lld\r\n"
            "Connection: close\r\n\r\n",
            cfg->hub_host, cfg->hub_port, cfg->hub_token, B, body_len);
    } else {
        hlen = snprintf(
            http_hdr, sizeof(http_hdr),
            "POST /ingest/events HTTP/1.1\r\n"
            "Host: %s:%d\r\n"
            "Content-Type: multipart/form-data; boundary=%s\r\n"
            "Content-Length: %lld\r\n"
            "Connection: close\r\n\r\n",
            cfg->hub_host, cfg->hub_port, B, body_len);
    }
    if (hlen <= 0 || (size_t)hlen >= sizeof(http_hdr)) return -1;

    int fd = tcp_connect_timeout(cfg->hub_host, cfg->hub_port, 10);
    if (fd < 0) {
        fprintf(stderr, "[uploader] connect %s:%d failed: %s\n",
                cfg->hub_host, cfg->hub_port, strerror(errno));
        return -1;
    }

    int rc = -1;
    if (send_all(fd, http_hdr, (size_t)hlen) < 0) goto out;
    if (send_all(fd, fields, (size_t)flen) < 0) goto out;
    if (snap_sz > 0) {
        if (send_all(fd, snap_hdr, (size_t)snap_hdr_len) < 0) goto out;
        if (send_file_stream(fd, req->snapshot_path) < 0) goto out;
        if (send_all(fd, "\r\n", 2) < 0) goto out;
    }
    if (clip_sz > 0) {
        if (send_all(fd, clip_hdr, (size_t)clip_hdr_len) < 0) goto out;
        if (send_file_stream(fd, req->clip_path) < 0) goto out;
        if (send_all(fd, "\r\n", 2) < 0) goto out;
    }
    if (send_all(fd, trailer, (size_t)trailer_len) < 0) goto out;

    char resp[512];
    ssize_t rn = recv(fd, resp, sizeof(resp) - 1, 0);
    if (rn > 0) {
        resp[rn] = '\0';
        int status = 0;
        if (sscanf(resp, "HTTP/%*d.%*d %d", &status) == 1) {
            if (http_status_out) *http_status_out = status;
            if (status == 200 || status == 201) {
                rc = 0;
            } else {
                fprintf(stderr, "[uploader] hub returned HTTP %d for %s\n", status, req->event_id);
            }
        }
    }

out:
    close(fd);
    return rc;
}

int okam_queue_save_manifest(const char *event_dir, const okam_upload_req_t *req) {
    char mpath[320];
    snprintf(mpath, sizeof(mpath), "%s/meta.ini", event_dir);
    FILE *fp = fopen(mpath, "w");
    if (!fp) return -1;
    fprintf(fp,
            "event_id=%s\nkind=%s\nbattery_pct=%d\ncharging=%d\nwakeup_reason=%d\n"
            "snapshot_path=%s\nclip_path=%s\nclip_codec=%s\n",
            req->event_id, req->kind, req->battery_pct, req->charging,
            req->wakeup_reason, req->snapshot_path, req->clip_path, req->clip_codec);
    fflush(fp);
    fsync(fileno(fp));
    fclose(fp);
    return 0;
}

static int load_manifest(const char *mpath, okam_upload_req_t *req) {
    FILE *fp = fopen(mpath, "r");
    if (!fp) return -1;
    memset(req, 0, sizeof(*req));
    char line[384];
    while (fgets(line, sizeof(line), fp)) {
        char *nl = strpbrk(line, "\r\n");
        if (nl) *nl = '\0';
        char *eq = strchr(line, '=');
        if (!eq) continue;
        *eq = '\0';
        const char *k = line;
        const char *v = eq + 1;
        if (strcmp(k, "event_id") == 0) snprintf(req->event_id, sizeof(req->event_id), "%s", v);
        else if (strcmp(k, "kind") == 0) snprintf(req->kind, sizeof(req->kind), "%s", v);
        else if (strcmp(k, "battery_pct") == 0) req->battery_pct = atoi(v);
        else if (strcmp(k, "charging") == 0) req->charging = atoi(v);
        else if (strcmp(k, "wakeup_reason") == 0) req->wakeup_reason = atoi(v);
        else if (strcmp(k, "snapshot_path") == 0) snprintf(req->snapshot_path, sizeof(req->snapshot_path), "%s", v);
        else if (strcmp(k, "clip_path") == 0) snprintf(req->clip_path, sizeof(req->clip_path), "%s", v);
        else if (strcmp(k, "clip_codec") == 0) snprintf(req->clip_codec, sizeof(req->clip_codec), "%s", v);
    }
    fclose(fp);
    return req->event_id[0] ? 0 : -1;
}

static void remove_event_dir(const char *dir, const okam_upload_req_t *req) {
    if (req->snapshot_path[0]) unlink(req->snapshot_path);
    if (req->clip_path[0]) unlink(req->clip_path);
    char mpath[448];
    snprintf(mpath, sizeof(mpath), "%s/meta.ini", dir);
    unlink(mpath);
    rmdir(dir);
}

int okam_queue_drain(const okam_config_t *cfg) {
    DIR *dp = opendir(cfg->sd_queue_dir);
    if (!dp) return 0;
    int uploaded = 0;
    struct dirent *de;
    while ((de = readdir(dp)) != NULL) {
        if (de->d_name[0] == '.') continue;
        char edir[400], mpath[448];
        int en = snprintf(edir, sizeof(edir), "%s/%s", cfg->sd_queue_dir, de->d_name);
        if (en <= 0 || (size_t)en >= sizeof(edir)) continue;
        int mn = snprintf(mpath, sizeof(mpath), "%s/meta.ini", edir);
        if (mn <= 0 || (size_t)mn >= sizeof(mpath)) continue;
        okam_upload_req_t req;
        if (load_manifest(mpath, &req) != 0) continue;

        int status = 0;
        if (okam_upload_event(cfg, &req, &status) == 0) {
            printf("[queue] uploaded %s (HTTP %d), removing local queue entry\n",
                   req.event_id, status);
            remove_event_dir(edir, &req);
            uploaded++;
        } else {
            fprintf(stderr, "[queue] failed to upload %s (HTTP %d); keeping on SD\n",
                    req.event_id, status);
            /* Stop draining on first transport error so battery isn't wasted */
            if (status == 0) break;
        }
    }
    closedir(dp);
    return uploaded;
}
