#include "config.h"

#include <ctype.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

void okam_config_defaults(okam_config_t *cfg) {
    memset(cfg, 0, sizeof(*cfg));
    snprintf(cfg->camera_id, sizeof(cfg->camera_id), "bmw1");
    cfg->wifi_auth_mode = 3; /* HI_WIFI_SECURITY_WPAPSK_WPA2PSK_MIX */
    cfg->hub_port = 8080;
    cfg->keepalive_port = 9876;
    cfg->keepalive_interval_sec = 30;
    cfg->keepalive_lan_mode = 1;

    cfg->width = 2304;
    cfg->height = 1296;
    cfg->fps = 15;
    cfg->bitrate_kbps = 1500;
    cfg->clip_seconds = 10;
    cfg->warmup_frames = 10;
    snprintf(cfg->codec, sizeof(cfg->codec), "h264");

    cfg->pir_enable = 1;
    cfg->pir_sensitivity = 2;
    cfg->sleep_enabled = 1;
    cfg->stay_awake_sec = 8;

    snprintf(cfg->sd_queue_dir, sizeof(cfg->sd_queue_dir), "/mnt/sda0/okam_queue");
    cfg->sd_max_events = 200;
}

static char *trim(char *s) {
    while (*s && isspace((unsigned char)*s)) s++;
    size_t n = strlen(s);
    while (n > 0 && isspace((unsigned char)s[n - 1])) s[--n] = '\0';
    if (n >= 2 && ((s[0] == '"' && s[n - 1] == '"') || (s[0] == '\'' && s[n - 1] == '\''))) {
        s[n - 1] = '\0';
        s++;
    }
    return s;
}

int okam_config_load(okam_config_t *cfg, const char *path) {
    FILE *fp = fopen(path, "r");
    if (!fp) return -1;
    char line[512];
    while (fgets(line, sizeof(line), fp)) {
        char *p = trim(line);
        if (!*p || *p == '#' || *p == ';' || *p == '[') continue;
        char *eq = strchr(p, '=');
        if (!eq) continue;
        *eq = '\0';
        char *k = trim(p);
        char *v = trim(eq + 1);

        if (strcmp(k, "camera_id") == 0) snprintf(cfg->camera_id, sizeof(cfg->camera_id), "%s", v);
        else if (strcmp(k, "wifi_ssid") == 0) snprintf(cfg->wifi_ssid, sizeof(cfg->wifi_ssid), "%s", v);
        else if (strcmp(k, "wifi_psk") == 0) snprintf(cfg->wifi_psk, sizeof(cfg->wifi_psk), "%s", v);
        else if (strcmp(k, "wifi_auth_mode") == 0) cfg->wifi_auth_mode = atoi(v);
        else if (strcmp(k, "hub_host") == 0) snprintf(cfg->hub_host, sizeof(cfg->hub_host), "%s", v);
        else if (strcmp(k, "hub_port") == 0) cfg->hub_port = atoi(v);
        else if (strcmp(k, "hub_token") == 0) snprintf(cfg->hub_token, sizeof(cfg->hub_token), "%s", v);
        else if (strcmp(k, "keepalive_host") == 0) snprintf(cfg->keepalive_host, sizeof(cfg->keepalive_host), "%s", v);
        else if (strcmp(k, "keepalive_port") == 0) cfg->keepalive_port = atoi(v);
        else if (strcmp(k, "keepalive_token") == 0) snprintf(cfg->keepalive_token, sizeof(cfg->keepalive_token), "%s", v);
        else if (strcmp(k, "keepalive_interval_sec") == 0) cfg->keepalive_interval_sec = atoi(v);
        else if (strcmp(k, "keepalive_lan_mode") == 0) cfg->keepalive_lan_mode = atoi(v);
        else if (strcmp(k, "width") == 0) cfg->width = atoi(v);
        else if (strcmp(k, "height") == 0) cfg->height = atoi(v);
        else if (strcmp(k, "fps") == 0) cfg->fps = atoi(v);
        else if (strcmp(k, "bitrate_kbps") == 0) cfg->bitrate_kbps = atoi(v);
        else if (strcmp(k, "clip_seconds") == 0) cfg->clip_seconds = atoi(v);
        else if (strcmp(k, "warmup_frames") == 0) cfg->warmup_frames = atoi(v);
        else if (strcmp(k, "codec") == 0) snprintf(cfg->codec, sizeof(cfg->codec), "%s", v);
        else if (strcmp(k, "pir_enable") == 0) cfg->pir_enable = atoi(v);
        else if (strcmp(k, "pir_sensitivity") == 0) cfg->pir_sensitivity = atoi(v);
        else if (strcmp(k, "sleep_enabled") == 0) cfg->sleep_enabled = atoi(v);
        else if (strcmp(k, "stay_awake_sec") == 0) cfg->stay_awake_sec = atoi(v);
        else if (strcmp(k, "sd_queue_dir") == 0) snprintf(cfg->sd_queue_dir, sizeof(cfg->sd_queue_dir), "%s", v);
        else if (strcmp(k, "sd_max_events") == 0) cfg->sd_max_events = atoi(v);
    }
    fclose(fp);

    if (!cfg->keepalive_host[0] && cfg->hub_host[0]) {
        snprintf(cfg->keepalive_host, sizeof(cfg->keepalive_host), "%s", cfg->hub_host);
    }
    if (!cfg->keepalive_token[0] && cfg->hub_token[0]) {
        snprintf(cfg->keepalive_token, sizeof(cfg->keepalive_token), "%s", cfg->hub_token);
    }
    return 0;
}

int okam_config_load_default_paths(okam_config_t *cfg, char *loaded_path, int loaded_len) {
    static const char *paths[] = {
        "/mnt/sda0/doorbell.conf",
        "/config/doorbell.conf",
        "/etc/doorbell.conf",
        NULL
    };
    for (int i = 0; paths[i]; i++) {
        if (okam_config_load(cfg, paths[i]) == 0) {
            if (loaded_path && loaded_len > 0) {
                snprintf(loaded_path, (size_t)loaded_len, "%s", paths[i]);
            }
            return 0;
        }
    }
    return -1;
}
