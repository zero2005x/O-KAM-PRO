#ifndef OKAM_CONFIG_H
#define OKAM_CONFIG_H

typedef struct {
    char camera_id[64];
    char wifi_ssid[36];
    char wifi_psk[68];
    int wifi_auth_mode; /* 0=OPEN, 1=WEP, 2=WPA2-PSK, 3=WPA/WPA2-PSK mix (hi_wifi_auth_mode) */

    char hub_host[128];
    int hub_port;
    char hub_token[128];

    char keepalive_host[128];
    int keepalive_port;
    char keepalive_token[128];
    int keepalive_interval_sec;
    int keepalive_lan_mode; /* 1=LAN Pi keepalive sleep, 0=hardware-only sleep */

    int width;
    int height;
    int fps;
    int bitrate_kbps;
    int clip_seconds;
    int warmup_frames;
    char codec[16]; /* "h264" or "hevc" */

    int pir_enable;
    int pir_sensitivity;
    int sleep_enabled;
    int stay_awake_sec;

    char sd_queue_dir[128];
    int sd_max_events;
} okam_config_t;

void okam_config_defaults(okam_config_t *cfg);
int okam_config_load(okam_config_t *cfg, const char *path);
int okam_config_load_default_paths(okam_config_t *cfg, char *loaded_path, int loaded_len);

#endif
