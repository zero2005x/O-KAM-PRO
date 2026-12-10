/*
 * LAN-Only Raspberry Pi (okam-hub) TCP Keepalive & Deep-Sleep Wakeup Manager
 *
 * ZERO external cloud / Eye4 / Aliyun connections.
 * Protocol matches tools/okam-hub/hub/keepalive.py:
 *   Device -> Pi: "HI <camera_id> <battery_mv> <charging> <token>\n"
 *   Pi -> Device: "OK <unix_ts>\n"
 *   Device -> Pi: "PING <battery_mv> <charging>\n"
 *   Pi -> Device: "PONG\n"
 *   Pi -> Device: "WAKE <reason>\n"  --> immediately powers ON T31Z (GPIO 2 = HIGH)
 */

#include "okam_doorbell.h"

#include <hi_lowpower.h>
#include <hi_sdio_slave.h>
#include <hi_sem.h>
#include <hi_task.h>
#include <hi_time.h>
#include <hi_wifi_api.h>
#include <lwip/netif.h>
#include <lwip/netifapi.h>
#include <lwip/sockets.h>
#include <stdio.h>
#include <string.h>

static okam_pi_keepalive_cfg_t g_ka_cfg;
static volatile hi_u8 g_ka_cfg_valid = 0;
static volatile hi_u8 g_sleep_requested = 0;
static volatile hi_u8 g_sleep_lan_mode = 1;
static volatile hi_u8 g_hw_wake_flag = 0;
static hi_u32 g_sleep_sem = 0;

hi_void okam_keepalive_set_cfg(const okam_pi_keepalive_cfg_t *cfg)
{
    if (cfg == HI_NULL) {
        return;
    }
    g_ka_cfg = *cfg;
    g_ka_cfg_valid = (cfg->enabled && cfg->host[0] != '\0' && cfg->port > 0) ? 1 : 0;
    printf("[okam-ka] configured LAN Pi %s:%u (interval=%us, enabled=%u)\r\n",
           g_ka_cfg.host, (unsigned)g_ka_cfg.port,
           (unsigned)g_ka_cfg.interval_sec, (unsigned)g_ka_cfg_valid);
}

hi_void okam_keepalive_enter_sleep(hi_u8 lan_keepalive_mode)
{
    g_sleep_lan_mode = lan_keepalive_mode ? 1 : 0;
    g_hw_wake_flag = 0;
    g_sleep_requested = 1;
    (hi_void)hi_sem_signal(g_sleep_sem);
}

hi_void okam_keepalive_signal_hw_wake(hi_u8 reason)
{
    hi_unref_param(reason);
    g_hw_wake_flag = 1;
    if (!okam_hw_is_soc_powered()) {
        okam_hw_soc_power_on();
    }
}

static hi_s32 connect_lan_pi(const okam_pi_keepalive_cfg_t *cfg)
{
    struct sockaddr_in sin;
    (hi_void)memset(&sin, 0, sizeof(sin));
    sin.sin_family = AF_INET;
    sin.sin_port = htons(cfg->port);
    if (inet_aton(cfg->host, &sin.sin_addr) == 0) {
        return -1;
    }

    hi_s32 fd = lwip_socket(AF_INET, SOCK_STREAM, 0);
    if (fd < 0) {
        return -1;
    }

    struct timeval tv;
    tv.tv_sec = 5;
    tv.tv_usec = 0;
    (hi_void)lwip_setsockopt(fd, SOL_SOCKET, SO_RCVTIMEO, &tv, sizeof(tv));
    (hi_void)lwip_setsockopt(fd, SOL_SOCKET, SO_SNDTIMEO, &tv, sizeof(tv));

    if (lwip_connect(fd, (struct sockaddr *)&sin, sizeof(sin)) != 0) {
        (hi_void)lwip_close(fd);
        return -1;
    }

    hi_char line[192];
    hi_s32 n = snprintf(line, sizeof(line), "HI %s %u %u %s\n",
                        cfg->camera_id[0] ? cfg->camera_id : "bmw1",
                        (unsigned)okam_hw_read_battery_mv(),
                        (unsigned)okam_hw_is_charging(),
                        cfg->token);
    if (n <= 0 || lwip_send(fd, line, (size_t)n, 0) != n) {
        (hi_void)lwip_close(fd);
        return -1;
    }

    hi_char resp[64];
    hi_s32 rn = lwip_recv(fd, resp, sizeof(resp) - 1, 0);
    if (rn <= 0) {
        (hi_void)lwip_close(fd);
        return -1;
    }
    resp[rn] = '\0';
    if (strncmp(resp, "OK", 2) != 0) {
        (hi_void)lwip_close(fd);
        return -1;
    }
    return fd;
}

static hi_void ensure_local_lwip_dhcp(hi_void)
{
    struct netif *nif = netifapi_netif_find("wlan0");
    if (nif == HI_NULL) {
        return;
    }
    ip4_addr_t ip = {0}, mask = {0}, gw = {0};
    if (netifapi_netif_get_addr(nif, &ip, &mask, &gw) == ERR_OK && ip.addr != 0) {
        return;
    }
    (hi_void)netifapi_dhcp_start(nif);
    for (hi_u32 i = 0; i < 40 && !g_hw_wake_flag; i++) {
        hi_sleep(200);
        if (netifapi_netif_get_addr(nif, &ip, &mask, &gw) == ERR_OK && ip.addr != 0) {
            break;
        }
    }
}

static hi_void run_lan_keepalive_sleep(hi_void)
{
    /* 1. Power off T31Z and take ownership of Wi-Fi IP traffic on local lwIP */
    okam_hw_soc_power_off();
    hi_sdio_set_powerdown_when_deep_sleep(HI_TRUE);
    okam_hcc_set_filter_mode(0); /* Local lwIP owns incoming packets while T31Z is off */

    if (g_sleep_lan_mode && g_ka_cfg_valid && okam_cmd_get_wifi_connected()) {
        ensure_local_lwip_dhcp();
        (hi_void)hi_wifi_set_pm_switch(HI_TRUE, 0);
        (hi_void)hi_lpc_set_type(HI_DEEP_SLEEP);

        hi_u32 interval_s = (g_ka_cfg.interval_sec >= 5 && g_ka_cfg.interval_sec <= 120)
                                ? g_ka_cfg.interval_sec : 30;
        hi_u32 backoff_ms = 2000;

        while (!g_hw_wake_flag) {
            hi_s32 fd = connect_lan_pi(&g_ka_cfg);
            if (fd < 0) {
                for (hi_u32 w = 0; w < backoff_ms && !g_hw_wake_flag; w += 200) {
                    hi_sleep(200);
                }
                if (backoff_ms < 30000) {
                    backoff_ms *= 2;
                }
                continue;
            }
            backoff_ms = 2000;

            while (!g_hw_wake_flag) {
                fd_set rfds;
                FD_ZERO(&rfds);
                FD_SET(fd, &rfds);
                struct timeval tv;
                tv.tv_sec = (long)interval_s;
                tv.tv_usec = 0;

                hi_s32 r = lwip_select(fd + 1, &rfds, HI_NULL, HI_NULL, &tv);
                if (g_hw_wake_flag) {
                    break;
                }
                if (r > 0 && FD_ISSET(fd, &rfds)) {
                    hi_char buf[64];
                    hi_s32 rn = lwip_recv(fd, buf, sizeof(buf) - 1, 0);
                    if (rn <= 0) {
                        break; /* Reconnect */
                    }
                    buf[rn] = '\0';
                    if (strncmp(buf, "WAKE", 4) == 0) {
                        okam_hw_set_wakeup_reason(OKAM_WAKE_REMOTE);
                        g_hw_wake_flag = 1;
                        break;
                    }
                } else if (r == 0) {
                    hi_char ping[48];
                    hi_s32 pn = snprintf(ping, sizeof(ping), "PING %u %u\n",
                                         (unsigned)okam_hw_read_battery_mv(),
                                         (unsigned)okam_hw_is_charging());
                    if (pn <= 0 || lwip_send(fd, ping, (size_t)pn, 0) != pn) {
                        break;
                    }
                } else {
                    break;
                }
            }
            (hi_void)lwip_close(fd);
        }
    } else {
        /* Hardware-only deep sleep (PIR / Doorbell Key wake only, Wi-Fi off) */
        (hi_void)hi_wifi_sta_disconnect();
        (hi_void)hi_wifi_set_pm_switch(HI_TRUE, 0);
        (hi_void)hi_lpc_set_type(HI_DEEP_SLEEP);
        while (!g_hw_wake_flag) {
            hi_sleep(500);
        }
    }

    /* 2. Wakeup path: restore full performance, hand Ethernet back to T31Z, power ON T31Z */
    (hi_void)hi_lpc_set_type(HI_NO_SLEEP);
    (hi_void)hi_wifi_set_pm_switch(HI_FALSE, 0);
    hi_sdio_set_powerdown_when_deep_sleep(HI_FALSE);
    okam_hcc_set_filter_mode(1);
    okam_hw_soc_power_on();
    okam_hcc_sdio_reinit();
}

static hi_void *keepalive_task(hi_void *arg)
{
    hi_unref_param(arg);
    for (;;) {
        (hi_void)hi_sem_wait(g_sleep_sem, HI_SYS_WAIT_FOREVER);
        if (!g_sleep_requested) {
            continue;
        }
        g_sleep_requested = 0;
        /* Brief grace delay so T31Z can sync filesystem before power cut */
        hi_sleep(500);
        run_lan_keepalive_sleep();
    }
    return HI_NULL;
}

hi_void okam_keepalive_init(hi_void)
{
    (hi_void)memset(&g_ka_cfg, 0, sizeof(g_ka_cfg));
    (hi_void)hi_sem_bcreate(&g_sleep_sem, 0);

    hi_u32 tid = 0;
    hi_task_attr attr = {0};
    attr.stack_size = 4096;
    attr.task_prio = 26;
    attr.task_name = (hi_char *)"okam_ka";
    (hi_void)hi_task_create(&tid, &attr, keepalive_task, HI_NULL);
}
