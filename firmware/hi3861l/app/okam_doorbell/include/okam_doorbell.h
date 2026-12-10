#ifndef OKAM_DOORBELL_H
#define OKAM_DOORBELL_H

#include <hi_types_base.h>
#include <hi_wifi_api.h>

/* Custom open-firmware version reported via cmd_get_wifi_version (cmd 24) */
#define OKAM_HI3861L_VER_MAJOR  20
#define OKAM_HI3861L_VER_MINOR  0
#define OKAM_HI3861L_VER_PATCH  1

/* BMW1 verified GPIO assignments (L2 from BMW1 app_hardware_init 0x4194ca / 0x41d0e8) */
#define BMW1_GPIO_SOC_POWER     HI_GPIO_IDX_2   /* OUT: 1 = T31Z ON, 0 = T31Z OFF */
#define BMW1_GPIO_PIR           HI_GPIO_IDX_5   /* IN:  PIR motion wakeup */
#define BMW1_GPIO_PIR_CTRL      HI_GPIO_IDX_6   /* OUT: PIR enable/control (host_type=0) */
#define BMW1_GPIO_KEY           HI_GPIO_IDX_7   /* IN:  Doorbell button / 10s reset */
#define BMW1_GPIO_BAT_ADC       HI_GPIO_IDX_9   /* IN:  ADC channel 4 battery sense */
#define BMW1_GPIO_POWER_LATCH   HI_GPIO_IDX_10  /* OUT: System power hold latch */
#define BMW1_GPIO_CHARGE        HI_GPIO_IDX_14  /* IN:  USB charge sense (func 4 = GPIO14) */

/* Wakeup reason codes shared with firmware/t31z/src/hichannel.c */
#define OKAM_WAKE_BOOT          0
#define OKAM_WAKE_PIR           1
#define OKAM_WAKE_DOORBELL      2
#define OKAM_WAKE_REMOTE        3
#define OKAM_WAKE_TAMPER        4
#define OKAM_WAKE_BUTTON        5

/* Netlink/HCC command IDs matching BMW1 encoder / okam-fw table */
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

/* LAN-only Pi keepalive config received from T31Z via cmd_set_dsleep_param ("OKA1") */
typedef struct __attribute__((packed)) {
    hi_u32 magic;            /* 0x4F4B4131 = "OKA1" */
    hi_u8  enabled;          /* 1 = LAN Pi keepalive sleep, 0 = HW-only sleep */
    hi_u8  pir_enable;       /* 1 = PIR wakeup enabled */
    hi_u16 port;             /* Home Pi okam-hub keepalive TCP port */
    hi_u16 interval_sec;     /* Heartbeat interval in seconds */
    hi_u16 reserved;
    hi_char host[64];        /* Home Pi LAN IPv4 address */
    hi_char camera_id[32];   /* Doorbell camera_id */
    hi_char token[80];       /* Shared LAN keepalive token (fits 64-char hex + NUL) */
} okam_pi_keepalive_cfg_t;

/* Hardware layer (okam_hw.c) */
hi_void okam_hw_init(hi_void);
hi_void okam_hw_soc_power_on(hi_void);
hi_void okam_hw_soc_power_off(hi_void);
hi_void okam_hw_board_power_off(hi_void);
hi_void okam_hw_set_pir(hi_u8 enable, hi_u8 sensitivity);
hi_u16  okam_hw_read_battery_mv(hi_void);
hi_u8   okam_hw_is_charging(hi_void);
hi_u8   okam_hw_get_wakeup_reason(hi_void);
hi_void okam_hw_set_wakeup_reason(hi_u8 reason);
hi_u8   okam_hw_get_reset_flag(hi_void);
hi_u8   okam_hw_is_soc_powered(hi_void);
hi_void okam_hw_request_wake_soc(hi_u8 reason);

/* SDIO / HCC bridge (okam_hcc_sdio.c) */
hi_u32  okam_hcc_sdio_init(hi_void);
hi_void okam_hcc_sdio_reinit(hi_void);
hi_s32  okam_hcc_send_cmd_reply(const hi_u8 *data, hi_u16 len);
hi_s32  okam_hcc_send_wlan_frame(const hi_u8 *eth_frame, hi_u16 len);
hi_void okam_hcc_set_sta_ifname(const hi_char *ifname);
hi_void okam_hcc_set_filter_mode(hi_u8 to_host);

/* Command dispatcher (okam_cmd.c) */
hi_void okam_cmd_init(hi_void);
hi_void okam_cmd_handle(const hi_u8 *payload, hi_u16 len);
hi_u8   okam_cmd_get_wifi_connected(hi_void);
hi_void okam_cmd_get_sta_ip(hi_char *buf, hi_u32 buflen);

/* LAN Pi keepalive & sleep manager (okam_keepalive.c) */
hi_void okam_keepalive_init(hi_void);
hi_void okam_keepalive_set_cfg(const okam_pi_keepalive_cfg_t *cfg);
hi_void okam_keepalive_enter_sleep(hi_u8 lan_keepalive_mode);
hi_void okam_keepalive_signal_hw_wake(hi_u8 reason);

/* SDK vlwip symbols provided by build/libs/no_mesh/libwifi_flash.a */
struct netif;
struct pbuf;
hi_u32 hi_vlwip_netif_init(const hi_char *ifname);
hi_u32 hi_vlwip_set_default_filter(hi_u8 type);
hi_u32 hwal_lwip_send(struct netif *netif, struct pbuf *p);

#endif /* OKAM_DOORBELL_H */
