/*
 * BMW1 Netlink 28 / HCC Command Dispatcher + Bit-Exact SDIO OTA Receiver
 *
 * Compatible with firmware/t31z (okam-fw) and stock BMW1 hichannel command table.
 * Zero Eye4 / Aliyun / external cloud logic.
 */

#include "okam_doorbell.h"

#include <hi_reset.h>
#include <hi_task.h>
#include <hi_upg_api.h>
#include <hi_wifi_api.h>
#include <lwip/ip4_addr.h>
#include <lwip/netif.h>
#include <lwip/netifapi.h>
#include <stdio.h>
#include <string.h>

static volatile hi_u8 g_sta_started = 0;
static volatile hi_u8 g_wifi_connected = 0;
static hi_char g_sta_ifname[16] = "wlan0";
static volatile hi_u8 g_lan_sleep_requested = 0;

/* SDIO OTA state (exact BMW1 0x41c434 state machine) */
static hi_u32 g_ota_offset = 0;
static hi_u8  g_ota_active = 0;

typedef struct __attribute__((packed)) {
    hi_u8  state;      /* 1=START, 2=DATA, 3=LAST, 4=FINISH */
    hi_u8  magic0;     /* 0x5a */
    hi_u8  magic1;     /* 0x6b */
    hi_u8  checksum;   /* ~xor(payload[0..(len & 0xff)-1]) */
    hi_u32 data_len;
} hi_ota_hdr_t;

static hi_u8 ota_checksum(const hi_u8 *buf, hi_u32 len)
{
    hi_u8 n = (hi_u8)(len & 0xffU);
    hi_u8 x = 0;
    for (hi_u8 i = 0; i < n; i++) {
        x ^= buf[i];
    }
    return (hi_u8)(~x);
}

static hi_void wifi_event_cb(const hi_wifi_event *event)
{
    if (event == HI_NULL) {
        return;
    }
    if (event->event == HI_WIFI_EVT_CONNECTED) {
        g_wifi_connected = 1;
        /* Route DHCP offer/ACK to local lwIP so Hi3861L gets a valid LAN IPv4
           (required both for T31Z IP mirroring and for LAN Pi Keepalive sleep) */
        okam_hcc_set_filter_mode(0);
        struct netif *nif = netifapi_netif_find(g_sta_ifname);
        if (nif != HI_NULL) {
            (hi_void)netifapi_dhcp_start(nif);
        }
        printf("[okam-wifi] STA connected, dhcp started\r\n");
    } else if (event->event == HI_WIFI_EVT_DISCONNECTED) {
        g_wifi_connected = 0;
        struct netif *nif = netifapi_netif_find(g_sta_ifname);
        if (nif != HI_NULL) {
            (hi_void)netifapi_dhcp_stop(nif);
        }
        printf("[okam-wifi] STA disconnected\r\n");
    }
}

hi_void okam_cmd_init(hi_void)
{
    (hi_void)hi_wifi_register_event_callback(wifi_event_cb);
}

hi_u8 okam_cmd_get_wifi_connected(hi_void)
{
    return g_wifi_connected;
}

hi_void okam_cmd_get_sta_ip(hi_char *buf, hi_u32 buflen)
{
    if (buf == HI_NULL || buflen == 0) {
        return;
    }
    buf[0] = '\0';
    struct netif *nif = netifapi_netif_find(g_sta_ifname);
    if (nif == HI_NULL) {
        return;
    }
    ip4_addr_t ip = {0};
    ip4_addr_t mask = {0};
    ip4_addr_t gw = {0};
    if (netifapi_netif_get_addr(nif, &ip, &mask, &gw) == ERR_OK && ip.addr != 0) {
        (hi_void)snprintf(buf, buflen, "%u.%u.%u.%u",
                          (unsigned)(ip.addr & 0xff),
                          (unsigned)((ip.addr >> 8) & 0xff),
                          (unsigned)((ip.addr >> 16) & 0xff),
                          (unsigned)((ip.addr >> 24) & 0xff));
    }
}

static hi_void handle_cmd_update(const hi_u8 *args, hi_u16 arg_len)
{
    hi_u8 reply[2] = { HICMD_UPDATE, 3 }; /* default error = 3 */
    if (args == HI_NULL || arg_len < sizeof(hi_ota_hdr_t)) {
        (hi_void)okam_hcc_send_cmd_reply(reply, sizeof(reply));
        return;
    }
    hi_ota_hdr_t hdr;
    (hi_void)memcpy(&hdr, args, sizeof(hdr));
    if (hdr.magic0 != 0x5a || hdr.magic1 != 0x6b) {
        (hi_void)hi_upg_stop();
        g_ota_active = 0;
        (hi_void)okam_hcc_send_cmd_reply(reply, sizeof(reply));
        return;
    }

    if (hdr.state == 1) {
        hi_u32 max_len = 0;
        if (hi_upg_get_max_file_len(HI_UPG_FILE_KERNEL, &max_len) != HI_ERR_SUCCESS ||
            hdr.data_len == 0 || hdr.data_len > max_len) {
            (hi_void)hi_upg_stop();
            g_ota_active = 0;
            (hi_void)okam_hcc_send_cmd_reply(reply, sizeof(reply));
            return;
        }
        (hi_void)hi_upg_stop();
        g_ota_offset = 0;
        g_ota_active = 1;
        reply[1] = 1;
        (hi_void)okam_hcc_send_cmd_reply(reply, sizeof(reply));
        return;
    }

    if (hdr.state == 2 || hdr.state == 3) {
        hi_u32 body_len = (hi_u32)arg_len - (hi_u32)sizeof(hi_ota_hdr_t);
        if (!g_ota_active || body_len != hdr.data_len) {
            (hi_void)hi_upg_stop();
            g_ota_active = 0;
            (hi_void)okam_hcc_send_cmd_reply(reply, sizeof(reply));
            return;
        }
        const hi_u8 *body = args + sizeof(hi_ota_hdr_t);
        if (hdr.data_len > 0) {
            if (ota_checksum(body, hdr.data_len) != hdr.checksum) {
                (hi_void)hi_upg_stop();
                g_ota_active = 0;
                (hi_void)okam_hcc_send_cmd_reply(reply, sizeof(reply));
                return;
            }
            if (hi_upg_transmit(g_ota_offset, (hi_u8 *)body, hdr.data_len) != HI_ERR_SUCCESS) {
                (hi_void)hi_upg_stop();
                g_ota_active = 0;
                (hi_void)okam_hcc_send_cmd_reply(reply, sizeof(reply));
                return;
            }
            g_ota_offset += hdr.data_len;
        }
        reply[1] = (hdr.state == 3) ? 4 : 1;
        (hi_void)okam_hcc_send_cmd_reply(reply, sizeof(reply));
        return;
    }

    if (hdr.state == 4) {
        if (!g_ota_active || hi_upg_transmit_finish() != HI_ERR_SUCCESS) {
            (hi_void)hi_upg_stop();
            g_ota_active = 0;
            (hi_void)okam_hcc_send_cmd_reply(reply, sizeof(reply));
            return;
        }
        g_ota_active = 0;
        reply[1] = 4;
        (hi_void)okam_hcc_send_cmd_reply(reply, sizeof(reply));
        hi_sleep(300);
        hi_upg_finish(); /* Commits and reboots Hi3861L */
        return;
    }

    (hi_void)okam_hcc_send_cmd_reply(reply, sizeof(reply));
}

static hi_void ensure_sta_started(hi_void)
{
    if (g_sta_started) {
        return;
    }
    hi_s32 len = (hi_s32)sizeof(g_sta_ifname);
    if (hi_wifi_sta_start(g_sta_ifname, &len) == HISI_OK) {
        g_sta_started = 1;
        okam_hcc_set_sta_ifname(g_sta_ifname);
        (hi_void)hi_vlwip_netif_init(g_sta_ifname);
        okam_hcc_set_filter_mode(1); /* Route Ethernet to T31Z wlan0 while awake */
        (hi_void)hi_wifi_sta_set_reconnect_policy(1, 3, 100, 0);
        printf("[okam-wifi] STA started on %s\r\n", g_sta_ifname);
    }
}

static hi_bool match_cmd(const hi_u8 *payload, hi_u16 len, const hi_char *name,
                         const hi_u8 **args_out, hi_u16 *arg_len_out)
{
    hi_u16 nlen = (hi_u16)strlen(name);
    if (len < nlen) {
        return HI_FALSE;
    }
    if (memcmp(payload, name, nlen) != 0) {
        return HI_FALSE;
    }
    if (args_out) {
        *args_out = payload + nlen;
    }
    if (arg_len_out) {
        *arg_len_out = (hi_u16)(len - nlen);
    }
    return HI_TRUE;
}

hi_void okam_cmd_handle(const hi_u8 *payload, hi_u16 len)
{
    const hi_u8 *args = HI_NULL;
    hi_u16 arg_len = 0;

    if (payload == HI_NULL || len == 0) {
        return;
    }

    if (match_cmd(payload, len, "cmd_get_wifi_version", &args, &arg_len)) {
        hi_u8 rep[4] = {
            HICMD_GET_WIFI_VERSION,
            OKAM_HI3861L_VER_MAJOR,
            OKAM_HI3861L_VER_MINOR,
            OKAM_HI3861L_VER_PATCH
        };
        (hi_void)okam_hcc_send_cmd_reply(rep, sizeof(rep));
        return;
    }

    if (match_cmd(payload, len, "cmd_get_mac", &args, &arg_len)) {
        hi_u8 rep[7] = { HICMD_GET_MAC, 0, 0, 0, 0, 0, 0 };
        (hi_void)hi_wifi_get_macaddr((hi_char *)(rep + 1), 6);
        (hi_void)okam_hcc_send_cmd_reply(rep, sizeof(rep));
        return;
    }

    if (match_cmd(payload, len, "cmd_get_ip", &args, &arg_len)) {
        /* Exact 14-byte binary format matching BMW1 cmd_get_ip (0x41c1e6):
           [HICMD_GET_IP, ip[4], mask[4], gw[4], 0] */
        hi_u8 rep[14] = {0};
        rep[0] = HICMD_GET_IP;
        struct netif *nif = netifapi_netif_find(g_sta_ifname);
        if (nif != HI_NULL) {
            ip4_addr_t ip = {0}, mask = {0}, gw = {0};
            if (netifapi_netif_get_addr(nif, &ip, &mask, &gw) == ERR_OK && ip.addr != 0) {
                (hi_void)memcpy(rep + 1, &ip.addr, 4);
                (hi_void)memcpy(rep + 5, &mask.addr, 4);
                (hi_void)memcpy(rep + 9, &gw.addr, 4);
                /* Once Hi3861L lwIP holds a lease, hand data path to host T31Z wlan0 */
                okam_hcc_set_filter_mode(1);
            }
        }
        (hi_void)okam_hcc_send_cmd_reply(rep, sizeof(rep));
        return;
    }

    if (match_cmd(payload, len, "cmd_set_filter", &args, &arg_len)) {
        /* Switch vlwip default route to host Linux wlan0 once IP is ready or already connected */
        struct netif *nif = netifapi_netif_find(g_sta_ifname);
        ip4_addr_t ip = {0}, mask = {0}, gw = {0};
        if (!g_wifi_connected || (nif != HI_NULL && netifapi_netif_get_addr(nif, &ip, &mask, &gw) == ERR_OK && ip.addr != 0)) {
            okam_hcc_set_filter_mode(1);
        }
        return;
    }

    if (match_cmd(payload, len, "cmd_set_hb_timeout_time", &args, &arg_len)) {
        /* Accepted for compatibility with stock T31Z / okam-fw heartbeat setup */
        return;
    }

    if (match_cmd(payload, len, "cmd_get_hw_state", &args, &arg_len)) {
        hi_u16 mv = okam_hw_read_battery_mv();
        hi_u8 chg = okam_hw_is_charging();
        hi_u8 rep[6];
        rep[0] = HICMD_GET_HW_STATE;
        rep[1] = (hi_u8)(mv & 0xff);
        rep[2] = (hi_u8)((mv >> 8) & 0xff);
        rep[3] = chg;
        rep[4] = okam_hw_get_wakeup_reason();
        rep[5] = g_wifi_connected;
        (hi_void)okam_hcc_send_cmd_reply(rep, sizeof(rep));
        return;
    }

    if (match_cmd(payload, len, "cmd_get_wakeup_reason", &args, &arg_len)) {
        hi_u8 rep[2] = { HICMD_GET_WAKEUP_REASON, okam_hw_get_wakeup_reason() };
        (hi_void)okam_hcc_send_cmd_reply(rep, sizeof(rep));
        return;
    }

    if (match_cmd(payload, len, "cmd_get_reset_flag", &args, &arg_len)) {
        hi_u8 rep[2] = { HICMD_GET_RESET_FLAG, okam_hw_get_reset_flag() };
        (hi_void)okam_hcc_send_cmd_reply(rep, sizeof(rep));
        return;
    }

    if (match_cmd(payload, len, "cmd_set_host_type", &args, &arg_len)) {
        /* BMW1 uses host_type=0 (GPIO6=PIR_CTRL OUT, GPIO10=POWER_LATCH OUT) */
        return;
    }

    if (match_cmd(payload, len, "cmd_start_sta", &args, &arg_len)) {
        ensure_sta_started();
        return;
    }

    if (match_cmd(payload, len, "cmd_stop_sta", &args, &arg_len)) {
        if (g_sta_started) {
            (hi_void)hi_wifi_sta_stop();
            g_sta_started = 0;
            g_wifi_connected = 0;
        }
        return;
    }

    if (match_cmd(payload, len, "cmd_wifi_connect", &args, &arg_len)) {
        ensure_sta_started();
        okam_hcc_set_filter_mode(0);
        if (arg_len >= sizeof(hi_wifi_assoc_request)) {
            hi_wifi_assoc_request req;
            (hi_void)memcpy(&req, args, sizeof(req));
            req.ssid[sizeof(req.ssid) - 1] = '\0';
            req.key[sizeof(req.key) - 1] = '\0';
            if (req.auth == HI_WIFI_SECURITY_WPAPSK) {
                req.auth = HI_WIFI_SECURITY_WPAPSK_WPA2PSK_MIX;
            }
            (hi_void)hi_wifi_sta_connect(&req);
        }
        return;
    }

    if (match_cmd(payload, len, "cmd_wifi_disconnect", &args, &arg_len)) {
        (hi_void)hi_wifi_sta_disconnect();
        return;
    }

    if (match_cmd(payload, len, "cmd_get_wifi_connect_state", &args, &arg_len)) {
        hi_u8 rep[2] = { HICMD_GET_WIFI_CONNECT_STATE, g_wifi_connected };
        (hi_void)okam_hcc_send_cmd_reply(rep, sizeof(rep));
        return;
    }

    if (match_cmd(payload, len, "cmd_set_pir_mode", &args, &arg_len)) {
        if (arg_len >= 2) {
            okam_hw_set_pir(args[0], args[1]);
        }
        return;
    }

    if (match_cmd(payload, len, "cmd_set_pir_type", &args, &arg_len)) {
        return;
    }

    if (match_cmd(payload, len, "cmd_set_dsleep_param", &args, &arg_len)) {
        if (arg_len >= sizeof(okam_pi_keepalive_cfg_t)) {
            okam_pi_keepalive_cfg_t ka;
            (hi_void)memcpy(&ka, args, sizeof(ka));
            if (ka.magic == 0x4F4B4131U) { /* "OKA1" */
                ka.host[sizeof(ka.host) - 1] = '\0';
                ka.camera_id[sizeof(ka.camera_id) - 1] = '\0';
                ka.token[sizeof(ka.token) - 1] = '\0';
                okam_keepalive_set_cfg(&ka);
            }
        }
        return;
    }

    if (match_cmd(payload, len, "cmd_wait_network_sleep", &args, &arg_len)) {
        g_lan_sleep_requested = 1;
        return;
    }

    if (match_cmd(payload, len, "cmd_enter_dsleep_nowifi_mode", &args, &arg_len)) {
        g_lan_sleep_requested = 0;
        return;
    }

    if (match_cmd(payload, len, "cmd_enter_deep_sleep", &args, &arg_len) ||
        match_cmd(payload, len, "cmd_hi3861l_poweroff", &args, &arg_len)) {
        okam_keepalive_enter_sleep(g_lan_sleep_requested);
        return;
    }

    if (match_cmd(payload, len, "cmd_update", &args, &arg_len)) {
        handle_cmd_update(args, arg_len);
        return;
    }

    if (match_cmd(payload, len, "cmd_set_reboot", &args, &arg_len) ||
        match_cmd(payload, len, "cmd_system_reset", &args, &arg_len)) {
        hi_soft_reboot(HI_SYS_REBOOT_CAUSE_CMD);
        return;
    }
}
