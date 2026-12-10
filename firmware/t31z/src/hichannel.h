#ifndef OKAM_HICHANNEL_H
#define OKAM_HICHANNEL_H

#include <stddef.h>
#include <stdint.h>

/* Verified Netlink protocol & PID from hichannel.ko (L2) */
#define HICHANNEL_NETLINK_PROTO  28
#define HICHANNEL_NETLINK_PID    0x44c

/* Command indices matching BMW1 encoder / Hi3861L descriptor table (0..60) */
enum {
    HICMD_GET_MAC                = 0,
    HICMD_GET_IP                 = 1,
    HICMD_SET_FILTER             = 2,
    HICMD_UPDATE                 = 3,
    HICMD_POWER_ON               = 4,
    HICMD_POWER_OFF              = 5,
    HICMD_GET_HW_STATE           = 6,
    HICMD_GET_WIFI_MODE          = 7,
    HICMD_START_AP               = 8,
    HICMD_STOP_AP                = 9,
    HICMD_START_STA              = 10,
    HICMD_STOP_STA               = 11,
    HICMD_WIFI_SCAN              = 12,
    HICMD_SCAN_RESULT            = 13,
    HICMD_WIFI_CONNECT           = 14,
    HICMD_WIFI_DISCONNECT        = 15,
    HICMD_GET_WIFI_CONNECT_STATE = 16,
    HICMD_ENTER_DEEP_SLEEP       = 17,
    HICMD_ENTER_UDSLEEP          = 18,
    HICMD_SET_PIR_MODE           = 19,
    HICMD_GET_WAKEUP_REASON      = 20,
    HICMD_SET_AP_SSID            = 21,
    HICMD_SYSTEM_RESET           = 22,
    HICMD_SET_DSLEEP_PARAM       = 23,
    HICMD_GET_WIFI_VERSION       = 24,
    HICMD_WAIT_NETWORK_SLEEP     = 26,
    HICMD_SET_HB_TIMEOUT_TIME    = 27,
    HICMD_HI3861L_POWEROFF       = 29,
    HICMD_SET_HOST_TYPE          = 30,
    HICMD_GET_RESET_FLAG         = 31,
    HICMD_ENTER_DSLEEP_NOWIFI    = 32,
    HICMD_SET_SYS_TIME           = 34,
    HICMD_GET_SYS_TIME           = 35,
    HICMD_SET_PIR_TYPE           = 58,
    HICMD_SET_REBOOT             = 60,
};

/* Matches Hi3861 hi_wifi_assoc_request (0x74 = 116 bytes) */
typedef struct __attribute__((packed)) {
    char ssid[33];
    uint8_t pad0[3];
    uint32_t auth;
    char key[65];
    uint8_t bssid[6];
    uint8_t pad1[1];
    uint32_t pairwise;
} hi_wifi_connect_req_t;

/* Custom LAN Pi keepalive payload sent to rewritten Hi3861L firmware */
typedef struct __attribute__((packed)) {
    uint32_t magic;            /* 0x4F4B4131 = "OKA1" */
    uint8_t  enabled;          /* 1 = LAN Pi keepalive sleep, 0 = HW-only sleep */
    uint8_t  pir_enable;       /* 1 = PIR wakeup enabled */
    uint16_t port;             /* Pi keepalive TCP port (e.g. 9876) */
    uint16_t interval_sec;     /* Heartbeat interval in seconds (e.g. 30) */
    uint16_t reserved;
    char     host[64];         /* Pi LAN IPv4 address */
    char     camera_id[32];    /* Device camera_id */
    char     token[80];        /* Shared LAN keepalive token (fits 64-char hex + NUL) */
} hi_pi_keepalive_cfg_t;

typedef struct {
    int has_version;
    uint8_t ver_major, ver_minor, ver_patch;

    int has_mac;
    uint8_t mac[6];

    int has_ip;
    char ip_str[32];
    char mask_str[32];
    char gw_str[32];

    int has_wakeup;
    uint8_t wakeup_reason;

    int has_reset_flag;
    uint8_t reset_flag;

    int has_hw_state;
    uint8_t hw_state_raw[32];
    int hw_state_len;

    int ota_ack_seq;
    uint8_t ota_ack_status;
} hichannel_state_t;

int hichannel_open(void);
void hichannel_close(void);
void hichannel_start_heartbeat(int interval_sec);
void hichannel_stop_heartbeat(void);
int hichannel_send_cmd(int cmd_id, const void *payload, size_t payload_len);
int hichannel_send_raw_name(const char *name, const void *payload, size_t payload_len);
void hichannel_get_state(hichannel_state_t *out);

int hichannel_query_basic_info(hichannel_state_t *out, int timeout_ms);
int hichannel_connect_wifi(const char *ssid, const char *psk, int auth_mode);
int hichannel_set_pir(int enable, int sensitivity);
int hichannel_set_pi_keepalive(const hi_pi_keepalive_cfg_t *cfg);
int hichannel_enter_sleep(int lan_keepalive_mode);

/* Stream a verified type=99 Hi3861L OTA container over SDIO cmd_update (cmd 3) */
int hichannel_ota_flash_file(const char *ota_path);

const char *hichannel_wakeup_reason_kind(uint8_t reason);

#endif
