#include "hichannel.h"

#include <errno.h>
#include <pthread.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <unistd.h>

#ifdef __linux__
#include <linux/netlink.h>
#endif

static const char *g_cmd_names[61] = {
    "cmd_get_mac", "cmd_get_ip", "cmd_set_filter", "cmd_update",
    "cmd_power_on", "cmd_power_off", "cmd_get_hw_state", "cmd_get_wifi_mode",
    "cmd_start_ap", "cmd_stop_ap", "cmd_start_sta", "cmd_stop_sta",
    "cmd_wifi_scan", "cmd_scan_result", "cmd_wifi_connect", "cmd_wifi_disconnect",
    "cmd_get_wifi_connect_state", "cmd_enter_deep_sleep", "cmd_enter_udsleep",
    "cmd_set_pir_mode", "cmd_get_wakeup_reason", "cmd_set_ap_ssid",
    "cmd_system_reset", "cmd_set_dsleep_param", "cmd_get_wifi_version",
    "cmd_resume_register", "cmd_wait_network_sleep", "cmd_set_hb_timeout_time",
    "cmd_set_light_sleep_mode", "cmd_hi3861l_poweroff", "cmd_set_host_type",
    "cmd_get_reset_flag", "cmd_enter_dsleep_nowifi_mode", NULL,
    "cmd_set_sys_time", "cmd_get_sys_time", "cmd_wait_ext_network_sleep",
    "cmd_wifi_sleep_wakeup_test", "cmd_3861l_check_sdio_trans", "cmd_ipv6_support",
    "cmd_set_sysreset_time", NULL, "cmd_close_keepa_conn",
    "cmd_exchange_to_uboot_sdio", "cmd_set_mac", "cmd_set_wifi_get_enhanced_mode",
    "cmd_set_wifi_set_enhanced_mode", "cmd_set_alarm_plan", "cmd_set_sleep_voltage",
    "cmd_set_battery_factor", "cmd_set_device_backup", "cmd_get_device_backup",
    "cmd_get_ip_v6", "cmd_network_check", "cmd_set_wifi_params", "cmd_reset_pir",
    "cmd_iperf_test", "cmd_get_iperf_results", "cmd_set_pir_type",
    "cmd_set_charge_wakeup_time", "cmd_set_reboot"
};

static int g_nl_fd = -1;
static volatile int g_running = 0;
static volatile int g_hb_running = 0;
static int g_hb_interval_sec = 20;
static pthread_t g_rx_thread;
static pthread_t g_hb_thread;
static pthread_mutex_t g_lock = PTHREAD_MUTEX_INITIALIZER;
static pthread_mutex_t g_tx_lock = PTHREAD_MUTEX_INITIALIZER;
static hichannel_state_t g_state;

static void handle_rx_payload(const uint8_t *pkt, size_t len) {
    if (len < 1) return;
    uint8_t rtype = pkt[0];
    pthread_mutex_lock(&g_lock);
    switch (rtype) {
        case HICMD_GET_MAC:
            if (len >= 7) {
                memcpy(g_state.mac, pkt + 1, 6);
                g_state.has_mac = 1;
            }
            break;
        case HICMD_GET_IP:
            if (len >= 13) {
                /* Bit-exact 14-byte binary format from BMW1 Hi3861L cmd_get_ip (0x41c1e6):
                   [1, ip0..3, mask0..3, gw0..3, 0] */
                if (pkt[1] != 0 || pkt[2] != 0 || pkt[3] != 0 || pkt[4] != 0) {
                    snprintf(g_state.ip_str, sizeof(g_state.ip_str), "%u.%u.%u.%u",
                             pkt[1], pkt[2], pkt[3], pkt[4]);
                    snprintf(g_state.mask_str, sizeof(g_state.mask_str), "%u.%u.%u.%u",
                             pkt[5], pkt[6], pkt[7], pkt[8]);
                    snprintf(g_state.gw_str, sizeof(g_state.gw_str), "%u.%u.%u.%u",
                             pkt[9], pkt[10], pkt[11], pkt[12]);
                    g_state.has_ip = 1;
                }
            }
            break;
        case HICMD_UPDATE:
            g_state.ota_ack_seq++;
            g_state.ota_ack_status = (len >= 2) ? pkt[1] : 0;
            break;
        case HICMD_GET_HW_STATE: {
            size_t n = len - 1;
            if (n > sizeof(g_state.hw_state_raw)) n = sizeof(g_state.hw_state_raw);
            memcpy(g_state.hw_state_raw, pkt + 1, n);
            g_state.hw_state_len = (int)n;
            g_state.has_hw_state = 1;
            break;
        }
        case HICMD_GET_WAKEUP_REASON:
            if (len >= 2) {
                g_state.wakeup_reason = pkt[1];
                g_state.has_wakeup = 1;
            }
            break;
        case HICMD_GET_WIFI_VERSION:
            if (len >= 4) {
                g_state.ver_major = pkt[1];
                g_state.ver_minor = pkt[2];
                g_state.ver_patch = pkt[3];
                g_state.has_version = 1;
            }
            break;
        case HICMD_GET_RESET_FLAG:
            if (len >= 2) {
                g_state.reset_flag = pkt[1];
                g_state.has_reset_flag = 1;
            }
            break;
        default:
            break;
    }
    pthread_mutex_unlock(&g_lock);
}

static void *rx_thread_fn(void *arg) {
    (void)arg;
    uint8_t buf[1536];
    while (g_running && g_nl_fd >= 0) {
        ssize_t n = recvfrom(g_nl_fd, buf, sizeof(buf), 0, NULL, NULL);
        if (n < 0) {
            if (errno == EINTR || errno == EAGAIN) continue;
            break;
        }
        if (n > 0x10) {
            handle_rx_payload(buf + 0x10, (size_t)(n - 0x10));
        }
    }
    return NULL;
}

int hichannel_open(void) {
#ifdef __linux__
    if (g_nl_fd >= 0) return 0;
    int fd = socket(AF_NETLINK, SOCK_RAW, HICHANNEL_NETLINK_PROTO);
    if (fd < 0) {
        fprintf(stderr, "[hichannel] socket(AF_NETLINK, proto=28) failed: %s\n", strerror(errno));
        return -1;
    }
    struct timeval tv;
    tv.tv_sec = 0;
    tv.tv_usec = 300000;
    setsockopt(fd, SOL_SOCKET, SO_RCVTIMEO, &tv, sizeof(tv));

    struct sockaddr_nl src;
    memset(&src, 0, sizeof(src));
    src.nl_family = AF_NETLINK;
    src.nl_pid = HICHANNEL_NETLINK_PID;
    src.nl_groups = 0;
    if (bind(fd, (struct sockaddr *)&src, sizeof(src)) < 0) {
        fprintf(stderr, "[hichannel] bind(pid=0x%x) failed: %s\n",
                HICHANNEL_NETLINK_PID, strerror(errno));
        close(fd);
        return -1;
    }
    memset(&g_state, 0, sizeof(g_state));
    g_nl_fd = fd;
    g_running = 1;
    if (pthread_create(&g_rx_thread, NULL, rx_thread_fn, NULL) != 0) {
        g_running = 0;
        close(fd);
        g_nl_fd = -1;
        return -1;
    }
    return 0;
#else
    return -1;
#endif
}

static void *hb_thread_fn(void *arg) {
    (void)arg;
    while (g_hb_running && g_running && g_nl_fd >= 0) {
        for (int i = 0; i < g_hb_interval_sec && g_hb_running && g_running; i++) {
            sleep(1);
        }
        if (!g_hb_running || !g_running || g_nl_fd < 0) break;
        uint8_t hw_arg = 0;
        hichannel_send_cmd(HICMD_GET_HW_STATE, &hw_arg, 1);
    }
    return NULL;
}

void hichannel_start_heartbeat(int interval_sec) {
    if (g_nl_fd < 0 || g_hb_running) return;
    g_hb_interval_sec = (interval_sec > 0) ? interval_sec : 20;
    g_hb_running = 1;
    if (pthread_create(&g_hb_thread, NULL, hb_thread_fn, NULL) != 0) {
        g_hb_running = 0;
    }
}

void hichannel_stop_heartbeat(void) {
    if (!g_hb_running) return;
    g_hb_running = 0;
    pthread_join(g_hb_thread, NULL);
}

void hichannel_close(void) {
    hichannel_stop_heartbeat();
    if (g_nl_fd < 0) return;
    g_running = 0;
    int fd = g_nl_fd;
    g_nl_fd = -1;
    shutdown(fd, SHUT_RDWR);
    close(fd);
    pthread_join(g_rx_thread, NULL);
}

int hichannel_send_raw_name(const char *name, const void *payload, size_t payload_len) {
#ifdef __linux__
    if (g_nl_fd < 0 || !name) return -1;
    size_t nlen = strlen(name);
    size_t total_payload = nlen + payload_len;
    if (total_payload == 0 || total_payload >= 0x5dd) {
        return -1;
    }
    uint8_t msg[0x10 + 0x5e0];
    memset(msg, 0, 0x10);
    uint32_t nl_len = (uint32_t)(total_payload + 0x10);
    uint32_t nl_pid = HICHANNEL_NETLINK_PID;
    memcpy(msg + 0x0, &nl_len, 4);
    memcpy(msg + 0xc, &nl_pid, 4);
    memcpy(msg + 0x10, name, nlen);
    if (payload && payload_len > 0) {
        memcpy(msg + 0x10 + nlen, payload, payload_len);
    }

    struct sockaddr_nl dst;
    memset(&dst, 0, sizeof(dst));
    dst.nl_family = AF_NETLINK;
    dst.nl_pid = 0; /* kernel */
    dst.nl_groups = 0;

    pthread_mutex_lock(&g_tx_lock);
    ssize_t sent = sendto(g_nl_fd, msg, nl_len, 0, (struct sockaddr *)&dst, sizeof(dst));
    pthread_mutex_unlock(&g_tx_lock);
    return (sent == (ssize_t)nl_len) ? 0 : -1;
#else
    (void)name; (void)payload; (void)payload_len;
    return -1;
#endif
}

int hichannel_send_cmd(int cmd_id, const void *payload, size_t payload_len) {
    if (cmd_id < 0 || cmd_id >= 61 || !g_cmd_names[cmd_id]) return -1;
    return hichannel_send_raw_name(g_cmd_names[cmd_id], payload, payload_len);
}

void hichannel_get_state(hichannel_state_t *out) {
    pthread_mutex_lock(&g_lock);
    *out = g_state;
    pthread_mutex_unlock(&g_lock);
}

int hichannel_query_basic_info(hichannel_state_t *out, int timeout_ms) {
    uint8_t host_type = 0;
    uint8_t hw_arg = 0;
    uint8_t hb_sec = 240;
    /* CRITICAL: cmd_set_filter switches Hi3861L vlwip routing to Linux wlan0! */
    hichannel_send_cmd(HICMD_SET_FILTER, NULL, 0);
    hichannel_send_cmd(HICMD_SET_HOST_TYPE, &host_type, 1);
    /* Extend stock Hi3861L cmd watchdog from default 180s to 240s */
    hichannel_send_cmd(HICMD_SET_HB_TIMEOUT_TIME, &hb_sec, 1);
    hichannel_send_cmd(HICMD_GET_WIFI_VERSION, NULL, 0);
    hichannel_send_cmd(HICMD_GET_MAC, NULL, 0);
    hichannel_send_cmd(HICMD_GET_IP, NULL, 0);
    hichannel_send_cmd(HICMD_GET_HW_STATE, &hw_arg, 1);
    hichannel_send_cmd(HICMD_GET_WAKEUP_REASON, NULL, 0);
    hichannel_send_cmd(HICMD_GET_RESET_FLAG, NULL, 0);

    int waited = 0;
    while (waited < timeout_ms) {
        hichannel_get_state(out);
        if (out->has_version && out->has_mac && (out->has_ip || waited >= 1000)) break;
        usleep(50000);
        waited += 50;
    }
    hichannel_get_state(out);
    return (out->has_version || out->has_wakeup || out->has_mac) ? 0 : -1;
}

int hichannel_connect_wifi(const char *ssid, const char *psk, int auth_mode) {
    if (!ssid || !ssid[0]) return -1;
    if (auth_mode == 4) {
        /* Hi3861 STA rejects HI_WIFI_SECURITY_WPAPSK (4); use WPA/WPA2-PSK MIX (3). */
        fprintf(stderr, "[hichannel] wifi_auth_mode=4 is unsupported by Hi3861 STA; using 3 (WPA/WPA2-PSK MIX)\n");
        auth_mode = 3;
    }
    hichannel_send_cmd(HICMD_START_STA, NULL, 0);
    usleep(600000);

    hi_wifi_connect_req_t req;
    memset(&req, 0, sizeof(req));
    snprintf(req.ssid, sizeof(req.ssid), "%s", ssid);
    req.auth = (uint32_t)auth_mode;
    if (psk && psk[0]) {
        snprintf(req.key, sizeof(req.key), "%s", psk);
    }
    return hichannel_send_cmd(HICMD_WIFI_CONNECT, &req, sizeof(req));
}

int hichannel_set_pir(int enable, int sensitivity) {
    uint8_t pir_type = 1;
    hichannel_send_cmd(HICMD_SET_PIR_TYPE, &pir_type, 1);
    uint8_t payload[3];
    payload[0] = (uint8_t)(enable ? 1 : 0);
    payload[1] = (uint8_t)(sensitivity & 0xff);
    payload[2] = 0;
    return hichannel_send_cmd(HICMD_SET_PIR_MODE, payload, sizeof(payload));
}

int hichannel_set_pi_keepalive(const hi_pi_keepalive_cfg_t *cfg) {
    if (!cfg) return -1;
    /* Uses cmd_set_dsleep_param (cmd 23) with "OKA1" magic so both stock
       and rewritten Hi3861L accept the command safely (rewritten Hi3861L
       parses OKA1 -> LAN Pi keepalive; stock Hi3861L ignores unknown magic). */
    return hichannel_send_cmd(HICMD_SET_DSLEEP_PARAM, cfg, sizeof(*cfg));
}

int hichannel_enter_sleep(int lan_keepalive_mode) {
    if (lan_keepalive_mode) {
        hichannel_send_cmd(HICMD_WAIT_NETWORK_SLEEP, NULL, 0);
    } else {
        hichannel_send_cmd(HICMD_ENTER_DSLEEP_NOWIFI, NULL, 0);
    }
    usleep(150000);
    return hichannel_send_cmd(HICMD_ENTER_DEEP_SLEEP, NULL, 0);
}

static uint8_t xor_complement_checksum(const uint8_t *buf, size_t len) {
    /* Exact match for BMW1 Hi3861L cmd_update (0x41c41a / 0x41c5fc):
       takes (len & 0xff) bytes, XORs them, and returns (~x) & 0xff. */
    uint8_t n = (uint8_t)(len & 0xffu);
    uint8_t x = 0;
    for (uint8_t i = 0; i < n; i++) x ^= buf[i];
    return (uint8_t)(~x);
}

static int wait_ota_ack(int prev_seq, int timeout_ms, uint8_t *status_out) {
    hichannel_state_t st;
    int waited = 0;
    while (waited < timeout_ms) {
        hichannel_get_state(&st);
        if (st.ota_ack_seq != prev_seq) {
            if (status_out) *status_out = st.ota_ack_status;
            return st.ota_ack_seq;
        }
        usleep(10000);
        waited += 10;
    }
    return -1;
}

int hichannel_ota_flash_file(const char *ota_path) {
    hichannel_stop_heartbeat();
    FILE *fp = fopen(ota_path, "rb");
    if (!fp) {
        fprintf(stderr, "[ota-3861l] cannot open %s: %s\n", ota_path, strerror(errno));
        return -1;
    }
    fseek(fp, 0, SEEK_END);
    long fsize = ftell(fp);
    fseek(fp, 0, SEEK_SET);
    if (fsize <= 0x3c0 || fsize > 1024 * 1024) {
        fprintf(stderr, "[ota-3861l] invalid OTA size: %ld\n", fsize);
        fclose(fp);
        return -1;
    }

    /* Bit-exact wire format verified by disassembling BMW1 Hi3861L cmd_update (0x41c434):
       8-byte header: [state, 0x5a, 0x6b, checksum, data_len_le32] + payload[data_len]
         state=1: START (data_len = total OTA image bytes, no payload) -> expects ack [3, 1]
         state=2: DATA  (data_len = chunk bytes, payload = chunk)      -> expects ack [3, 1]
         state=3: LAST  (data_len = final chunk bytes)                 -> expects ack [3, 4]
         state=4: FINISH (data_len = 0; verifies & reboots Hi3861L)    -> expects ack [3, 4]
       Error reply is [3, 3]. */
    uint8_t pkt[8 + 1024];
    hichannel_state_t st;
    hichannel_get_state(&st);
    int ack_seq = st.ota_ack_seq;
    uint8_t ack_status = 0;

    uint32_t sz32 = (uint32_t)fsize;
    pkt[0] = 1; /* START */
    pkt[1] = 0x5a;
    pkt[2] = 0x6b;
    pkt[3] = 0xff;
    memcpy(pkt + 4, &sz32, 4);
    if (hichannel_send_cmd(HICMD_UPDATE, pkt, 8) != 0) {
        fclose(fp);
        return -1;
    }
    ack_seq = wait_ota_ack(ack_seq, 5000, &ack_status);
    if (ack_seq < 0 || ack_status != 1) {
        fprintf(stderr, "[ota-3861l] START rejected (ack_seq=%d status=%u)\n", ack_seq, ack_status);
        fclose(fp);
        return -1;
    }

    size_t sent_total = 0;
    /* Use 1000-byte chunks (well within netlink/HCC 0x5dd limit, non-zero mod 256 so checksum is active) */
    uint8_t chunk[1000];
    while (sent_total < (size_t)fsize) {
        size_t n = fread(chunk, 1, sizeof(chunk), fp);
        if (n == 0) break;
        sent_total += n;
        int is_last = (sent_total >= (size_t)fsize);
        uint32_t n32 = (uint32_t)n;
        pkt[0] = is_last ? 3 : 2;
        pkt[1] = 0x5a;
        pkt[2] = 0x6b;
        pkt[3] = xor_complement_checksum(chunk, n);
        memcpy(pkt + 4, &n32, 4);
        memcpy(pkt + 8, chunk, n);
        if (hichannel_send_cmd(HICMD_UPDATE, pkt, 8 + n) != 0) {
            fclose(fp);
            return -1;
        }
        ack_seq = wait_ota_ack(ack_seq, 10000, &ack_status);
        uint8_t expected = is_last ? 4 : 1;
        if (ack_seq < 0 || ack_status != expected) {
            fprintf(stderr, "[ota-3861l] chunk failed at %zu/%ld (ack_seq=%d status=%u want=%u)\n",
                    sent_total, fsize, ack_seq, ack_status, expected);
            fclose(fp);
            return -1;
        }
    }
    fclose(fp);

    uint32_t zero = 0;
    pkt[0] = 4; /* FINISH */
    pkt[1] = 0x5a;
    pkt[2] = 0x6b;
    pkt[3] = 0xff;
    memcpy(pkt + 4, &zero, 4);
    if (hichannel_send_cmd(HICMD_UPDATE, pkt, 8) != 0) {
        return -1;
    }
    ack_seq = wait_ota_ack(ack_seq, 15000, &ack_status);
    if (ack_seq < 0 || ack_status != 4) {
        fprintf(stderr, "[ota-3861l] FINISH failed (ack_seq=%d status=%u)\n", ack_seq, ack_status);
        return -1;
    }
    printf("[ota-3861l] Hi3861L OTA verified and committed (%ld bytes)\n", fsize);
    return 0;
}

const char *hichannel_wakeup_reason_kind(uint8_t reason) {
    /* Mapping aligned with Hi3861L app_gpio_isr_func / wakeup_type */
    switch (reason) {
        case 1: return "pir";
        case 2: return "doorbell";
        case 3: return "remote_wake";
        case 4: return "tamper";
        case 5: return "button";
        default: return "boot";
    }
}
