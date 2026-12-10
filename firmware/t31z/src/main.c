#include "capture.h"
#include "config.h"
#include "hichannel.h"
#include "sha256.h"
#include "uploader.h"

#include <arpa/inet.h>
#include <errno.h>
#include <fcntl.h>
#include <ifaddrs.h>
#include <net/if.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <time.h>
#include <unistd.h>

static volatile int g_stop = 0;

static void on_sig(int sig) {
    (void)sig;
    g_stop = 1;
}

static void mkdir_p(const char *path) {
    char tmp[320];
    snprintf(tmp, sizeof(tmp), "%s", path);
    for (char *p = tmp + 1; *p; p++) {
        if (*p == '/') {
            *p = '\0';
            mkdir(tmp, 0755);
            *p = '/';
        }
    }
    mkdir(tmp, 0755);
}

static int file_exists(const char *path) {
    struct stat st;
    return stat(path, &st) == 0;
}

static void generate_event_id(const char *camera_id, char out[64]) {
    unsigned int rnd = 0;
    int fd = open("/dev/urandom", O_RDONLY);
    if (fd >= 0) {
        if (read(fd, &rnd, sizeof(rnd)) != (ssize_t)sizeof(rnd)) {
            rnd = (unsigned int)time(NULL) ^ (unsigned int)getpid();
        }
        close(fd);
    } else {
        rnd = (unsigned int)time(NULL) ^ (unsigned int)getpid();
    }
    snprintf(out, 64, "evt_%s_%lu_%08x",
             camera_id, (unsigned long)time(NULL), rnd);
}

static int wlan_has_ipv4(char ip_out[32]) {
    struct ifaddrs *ifaddr = NULL;
    if (getifaddrs(&ifaddr) != 0) return 0;
    int found = 0;
    for (struct ifaddrs *ifa = ifaddr; ifa != NULL; ifa = ifa->ifa_next) {
        if (!ifa->ifa_addr || ifa->ifa_addr->sa_family != AF_INET) continue;
        if (strcmp(ifa->ifa_name, "lo") == 0) continue;
        struct sockaddr_in *sin = (struct sockaddr_in *)ifa->ifa_addr;
        char buf[32];
        if (inet_ntop(AF_INET, &sin->sin_addr, buf, sizeof(buf))) {
            if (strncmp(buf, "127.", 4) != 0 && strncmp(buf, "169.254.", 8) != 0) {
                snprintf(ip_out, 32, "%s", buf);
                found = 1;
                break;
            }
        }
    }
    freeifaddrs(ifaddr);
    return found;
}

static void ensure_wifi_online(const okam_config_t *cfg, int hichannel_ready, const hichannel_state_t *st) {
    char ip[32] = "";
    if (hichannel_ready) {
        /* Ensure Hi3861L vlwip forwards packets to T31Z Linux wlan0 */
        hichannel_send_cmd(HICMD_SET_FILTER, NULL, 0);
        if (st && st->has_mac) {
            char cmd[128];
            snprintf(cmd, sizeof(cmd),
                     "ifconfig wlan0 down 2>/dev/null; "
                     "ifconfig wlan0 hw ether %02x:%02x:%02x:%02x:%02x:%02x 2>/dev/null; "
                     "ifconfig wlan0 up 2>/dev/null",
                     st->mac[0], st->mac[1], st->mac[2],
                     st->mac[3], st->mac[4], st->mac[5]);
            (void)system(cmd);
        } else {
            (void)system("ifconfig wlan0 up 2>/dev/null");
        }
        /* Fast-path: mirror IP/netmask/gw already leased by Hi3861L (exact stock encoder behavior) */
        if (st && st->has_ip && st->ip_str[0] && strcmp(st->ip_str, "0.0.0.0") != 0) {
            char cmd[256];
            snprintf(cmd, sizeof(cmd),
                     "ifconfig wlan0 %s netmask %s up 2>/dev/null; "
                     "route del default 2>/dev/null; "
                     "route add default gw %s 2>/dev/null",
                     st->ip_str,
                     st->mask_str[0] ? st->mask_str : "255.255.255.0",
                     st->gw_str[0] ? st->gw_str : st->ip_str);
            (void)system(cmd);
            printf("[net] mirrored Hi3861L IPv4 on wlan0: %s (gw %s)\n", st->ip_str, st->gw_str);
            return;
        }
    }

    if (wlan_has_ipv4(ip)) {
        printf("[net] already online: %s\n", ip);
        return;
    }

    if (hichannel_ready && cfg->wifi_ssid[0]) {
        printf("[net] connecting Wi-Fi via hichannel STA (auth=%d)...\n", cfg->wifi_auth_mode);
        hichannel_connect_wifi(cfg->wifi_ssid, cfg->wifi_psk, cfg->wifi_auth_mode);
        for (int i = 0; i < 20 && !g_stop; i++) {
            usleep(500000);
            hichannel_send_cmd(HICMD_GET_IP, NULL, 0);
            hichannel_state_t cur;
            hichannel_get_state(&cur);
            if (cur.has_ip && cur.ip_str[0] && strcmp(cur.ip_str, "0.0.0.0") != 0) {
                char cmd[256];
                snprintf(cmd, sizeof(cmd),
                         "ifconfig wlan0 %s netmask %s up 2>/dev/null; "
                         "route del default 2>/dev/null; "
                         "route add default gw %s 2>/dev/null",
                         cur.ip_str,
                         cur.mask_str[0] ? cur.mask_str : "255.255.255.0",
                         cur.gw_str[0] ? cur.gw_str : cur.ip_str);
                (void)system(cmd);
                printf("[net] online via Hi3861L IP: %s\n", cur.ip_str);
                return;
            }
            if (wlan_has_ipv4(ip)) {
                printf("[net] online after hichannel connect: %s\n", ip);
                return;
            }
            if (i == 6 || i == 14) {
                hichannel_send_cmd(HICMD_SET_FILTER, NULL, 0);
                (void)system("ifconfig wlan0 up 2>/dev/null; udhcpc -i wlan0 -q -n -t 4 2>/dev/null");
            }
        }
    } else {
        (void)system("ifconfig wlan0 up 2>/dev/null; udhcpc -i wlan0 -q -n -t 4 2>/dev/null");
        if (wlan_has_ipv4(ip)) {
            printf("[net] online after DHCP: %s\n", ip);
        }
    }
}

static int run_hichannel_probe(void) {
    if (hichannel_open() != 0) {
        fprintf(stderr, "[probe] failed to open netlink 28 (is hichannel.ko loaded?)\n");
        return 1;
    }
    hichannel_state_t st;
    int rc = hichannel_query_basic_info(&st, 3000);
    printf("[probe] query rc=%d\n", rc);
    if (st.has_version)
        printf("[probe] hi3861l version = %u.%u.%u\n", st.ver_major, st.ver_minor, st.ver_patch);
    if (st.has_mac)
        printf("[probe] hi3861l mac     = %02x:%02x:%02x:%02x:%02x:%02x\n",
               st.mac[0], st.mac[1], st.mac[2], st.mac[3], st.mac[4], st.mac[5]);
    if (st.has_ip)
        printf("[probe] hi3861l ip      = %s\n", st.ip_str);
    if (st.has_wakeup)
        printf("[probe] wakeup_reason   = %u (%s)\n",
               st.wakeup_reason, hichannel_wakeup_reason_kind(st.wakeup_reason));
    if (st.has_reset_flag)
        printf("[probe] reset_flag      = %u\n", st.reset_flag);
    if (st.has_hw_state) {
        printf("[probe] hw_state (%dB) =", st.hw_state_len);
        for (int i = 0; i < st.hw_state_len; i++) printf(" %02x", st.hw_state_raw[i]);
        printf("\n");
    }
    hichannel_close();
    return 0;
}

static int run_test_capture(const okam_config_t *cfg, const char *outdir) {
    mkdir_p(outdir);
    char jpg[320], clip[320];
    snprintf(jpg, sizeof(jpg), "%s/test_snap.jpg", outdir);
    snprintf(clip, sizeof(clip), "%s/test_clip.%s", outdir,
             (strcmp(cfg->codec, "hevc") == 0) ? "hevc" : "h264");

    okam_capture_result_t res;
    printf("[test-capture] starting %dx%d @ %dfps (%ds %s) -> %s\n",
           cfg->width, cfg->height, cfg->fps, cfg->clip_seconds, cfg->codec, outdir);
    int rc = okam_capture_event(cfg, jpg, clip, &res);
    printf("[test-capture] rc=%d ok=%d imp=%s jpeg=%dB clip=%dB frames=%d\n",
           rc, res.ok, res.imp_version, res.jpeg_bytes, res.clip_bytes, res.clip_frames);
    if (res.jpeg_bytes > 0) {
        char sha[65];
        if (okam_sha256_file_hex(jpg, sha) == 0) printf("[test-capture] jpeg sha256=%s\n", sha);
    }
    if (res.clip_bytes > 0) {
        char sha[65];
        if (okam_sha256_file_hex(clip, sha) == 0) printf("[test-capture] clip sha256=%s\n", sha);
    }
    return rc == 0 ? 0 : 1;
}

static void print_usage(const char *argv0) {
    printf("okam-fw (BMW1 T31Z open firmware)\n"
           "Usage:\n"
           "  %s [--config PATH]                        normal doorbell wakeup/capture/upload/sleep loop\n"
           "  %s --test-capture OUTDIR [--seconds N]    capture JPEG + clip once without sleeping\n"
           "  %s --hichannel-probe                      query Hi3861L over netlink 28\n"
           "  %s --upload-test CFG SNAP CLIP            test multipart upload to okam-hub\n"
           "  %s --ota-3861l PATH                       flash Hi3861L OTA bin over SDIO\n",
           argv0, argv0, argv0, argv0, argv0);
}

int main(int argc, char **argv) {
    setvbuf(stdout, NULL, _IOLBF, 0);
    setvbuf(stderr, NULL, _IONBF, 0);
    signal(SIGINT, on_sig);
    signal(SIGTERM, on_sig);
    signal(SIGPIPE, SIG_IGN);

    okam_config_t cfg;
    okam_config_defaults(&cfg);

    const char *cfg_arg = NULL;
    const char *test_cap_dir = NULL;
    const char *ota_3861_path = NULL;
    int probe_only = 0;
    int upload_test = 0;
    const char *up_snap = NULL;
    const char *up_clip = NULL;
    int override_seconds = -1;

    for (int i = 1; i < argc; i++) {
        if (strcmp(argv[i], "--help") == 0 || strcmp(argv[i], "-h") == 0) {
            print_usage(argv[0]);
            return 0;
        } else if (strcmp(argv[i], "--config") == 0 && i + 1 < argc) {
            cfg_arg = argv[++i];
        } else if (strcmp(argv[i], "--test-capture") == 0 && i + 1 < argc) {
            test_cap_dir = argv[++i];
        } else if (strcmp(argv[i], "--seconds") == 0 && i + 1 < argc) {
            override_seconds = atoi(argv[++i]);
        } else if (strcmp(argv[i], "--hichannel-probe") == 0) {
            probe_only = 1;
        } else if (strcmp(argv[i], "--ota-3861l") == 0 && i + 1 < argc) {
            ota_3861_path = argv[++i];
        } else if (strcmp(argv[i], "--upload-test") == 0 && i + 3 < argc) {
            upload_test = 1;
            cfg_arg = argv[++i];
            up_snap = argv[++i];
            up_clip = argv[++i];
        }
    }

    char loaded[128] = "";
    if (cfg_arg) {
        if (okam_config_load(&cfg, cfg_arg) != 0) {
            fprintf(stderr, "[okam-fw] failed to load config: %s\n", cfg_arg);
            return 2;
        }
        snprintf(loaded, sizeof(loaded), "%s", cfg_arg);
    } else if (okam_config_load_default_paths(&cfg, loaded, sizeof(loaded)) == 0) {
        printf("[okam-fw] loaded config: %s\n", loaded);
    } else {
        printf("[okam-fw] no doorbell.conf found; keeping device awake for LAN telnet setup\n");
        cfg.sleep_enabled = 0;
    }
    if (!cfg.hub_host[0]) {
        cfg.sleep_enabled = 0;
    }
    if (override_seconds >= 0) cfg.clip_seconds = override_seconds;

    if (probe_only) {
        return run_hichannel_probe();
    }
    if (test_cap_dir) {
        return run_test_capture(&cfg, test_cap_dir);
    }
    if (ota_3861_path) {
        if (hichannel_open() != 0) return 1;
        int rc = hichannel_ota_flash_file(ota_3861_path);
        hichannel_close();
        return rc == 0 ? 0 : 1;
    }
    if (upload_test) {
        okam_upload_req_t req;
        memset(&req, 0, sizeof(req));
        generate_event_id(cfg.camera_id, req.event_id);
        snprintf(req.kind, sizeof(req.kind), "test");
        req.battery_pct = 100;
        req.charging = 1;
        req.wakeup_reason = 0;
        snprintf(req.snapshot_path, sizeof(req.snapshot_path), "%s", up_snap);
        snprintf(req.clip_path, sizeof(req.clip_path), "%s", up_clip);
        snprintf(req.clip_codec, sizeof(req.clip_codec), "%s", cfg.codec);
        int status = 0;
        int rc = okam_upload_event(&cfg, &req, &status);
        printf("[upload-test] event=%s rc=%d http=%d\n", req.event_id, rc, status);
        return rc == 0 ? 0 : 1;
    }

    /* Normal BMW1 battery-doorbell boot lifecycle:
       1. Open hichannel (netlink 28) and query wakeup reason + HW state
       2. Capture paired JPEG + short H.264/HEVC clip immediately to local SD queue
       3. Bring up Wi-Fi and drain all queued events to home Pi (okam-hub)
       4. Configure Hi3861L PIR + LAN Pi keepalive ("OKA1")
       5. Enter deep sleep unless stay_awake / debug lock is present */
    printf("[okam-fw] boot camera_id=%s hub=%s:%d keepalive_lan=%d\n",
           cfg.camera_id, cfg.hub_host[0] ? cfg.hub_host : "(unset)",
           cfg.hub_port, cfg.keepalive_lan_mode);

    int hc_ok = (hichannel_open() == 0);
    hichannel_state_t st;
    memset(&st, 0, sizeof(st));
    if (hc_ok) {
        hichannel_query_basic_info(&st, 2000);
        /* Keep stock Hi3861L hichannel cmd watchdog fed every 20s while awake */
        hichannel_start_heartbeat(20);
        printf("[okam-fw] hi3861l ver=%u.%u.%u wakeup=%u (%s) mac=%02x:%02x:%02x:%02x:%02x:%02x(%d) ip=%s\n",
               st.ver_major, st.ver_minor, st.ver_patch,
               st.wakeup_reason, hichannel_wakeup_reason_kind(st.wakeup_reason),
               st.mac[0], st.mac[1], st.mac[2], st.mac[3], st.mac[4], st.mac[5],
               st.has_mac, st.has_ip ? st.ip_str : "(none)");
    }

    /* Bring wlan0 online IMMEDIATELY so LAN telnetd (port 23) is reachable even during capture */
    ensure_wifi_online(&cfg, hc_ok, hc_ok ? &st : NULL);

    /* Ensure queue dir exists (fallback to /tmp if SD is missing) */
    const char *qbase = cfg.sd_queue_dir;
    if (!file_exists("/mnt/sda0")) {
        qbase = "/tmp/okam_queue";
        snprintf(cfg.sd_queue_dir, sizeof(cfg.sd_queue_dir), "%s", qbase);
    }
    mkdir_p(qbase);

    char event_id[64];
    generate_event_id(cfg.camera_id, event_id);
    char edir[320], jpg_path[360], clip_path[360];
    snprintf(edir, sizeof(edir), "%s/%s", qbase, event_id);
    mkdir_p(edir);
    snprintf(jpg_path, sizeof(jpg_path), "%s/snap.jpg", edir);
    snprintf(clip_path, sizeof(clip_path), "%s/clip.%s", edir,
             (strcmp(cfg.codec, "hevc") == 0) ? "hevc" : "h264");

    okam_capture_result_t cap;
    if (okam_capture_event(&cfg, jpg_path, clip_path, &cap) == 0 && cap.ok) {
        okam_upload_req_t req;
        memset(&req, 0, sizeof(req));
        snprintf(req.event_id, sizeof(req.event_id), "%s", event_id);
        snprintf(req.kind, sizeof(req.kind), "%s", hichannel_wakeup_reason_kind(st.wakeup_reason));
        req.battery_pct = -1;
        req.charging = 0;
        req.wakeup_reason = st.wakeup_reason;
        if (cap.jpeg_bytes > 0) snprintf(req.snapshot_path, sizeof(req.snapshot_path), "%s", jpg_path);
        if (cap.clip_bytes > 0) snprintf(req.clip_path, sizeof(req.clip_path), "%s", clip_path);
        snprintf(req.clip_codec, sizeof(req.clip_codec), "%s", cfg.codec);
        okam_queue_save_manifest(edir, &req);
        printf("[okam-fw] queued event %s (jpeg=%dB clip=%dB frames=%d)\n",
               event_id, cap.jpeg_bytes, cap.clip_bytes, cap.clip_frames);
    } else {
        fprintf(stderr, "[okam-fw] capture failed; removing empty event dir and proceeding to network/drain\n");
        unlink(jpg_path);
        unlink(clip_path);
        rmdir(edir);
    }

    ensure_wifi_online(&cfg, hc_ok, hc_ok ? &st : NULL);
    if (cfg.hub_host[0]) {
        int drained = okam_queue_drain(&cfg);
        printf("[okam-fw] drained %d queued events to %s:%d\n", drained, cfg.hub_host, cfg.hub_port);
    }

    if (hc_ok) {
        hichannel_set_pir(cfg.pir_enable, cfg.pir_sensitivity);
        if (cfg.keepalive_lan_mode && cfg.keepalive_host[0] && cfg.keepalive_port > 0) {
            hi_pi_keepalive_cfg_t ka;
            memset(&ka, 0, sizeof(ka));
            ka.magic = 0x4F4B4131u; /* "OKA1" */
            ka.enabled = 1;
            ka.pir_enable = (uint8_t)(cfg.pir_enable ? 1 : 0);
            ka.port = (uint16_t)cfg.keepalive_port;
            ka.interval_sec = (uint16_t)(cfg.keepalive_interval_sec > 0 ? cfg.keepalive_interval_sec : 30);
            snprintf(ka.host, sizeof(ka.host), "%.63s", cfg.keepalive_host);
            snprintf(ka.camera_id, sizeof(ka.camera_id), "%.31s", cfg.camera_id);
            snprintf(ka.token, sizeof(ka.token), "%.79s", cfg.keepalive_token);
            hichannel_set_pi_keepalive(&ka);
        }
    }

    if (cfg.stay_awake_sec > 0) {
        printf("[okam-fw] staying awake %ds for LAN maintenance/ssh/telnet...\n", cfg.stay_awake_sec);
        for (int s = 0; s < cfg.stay_awake_sec && !g_stop; s++) sleep(1);
    }

    if (cfg.sleep_enabled && !file_exists("/tmp/no_sleep") && !file_exists("/mnt/sda0/stay_awake")) {
        sync();
        if (hc_ok) {
            hichannel_stop_heartbeat();
            printf("[okam-fw] entering Hi3861L sleep (lan_keepalive=%d)\n", cfg.keepalive_lan_mode);
            hichannel_enter_sleep(cfg.keepalive_lan_mode);
            sleep(2);
            hichannel_send_cmd(HICMD_HI3861L_POWEROFF, NULL, 0);
        }
    } else {
        printf("[okam-fw] sleep suppressed (stay_awake/no_sleep); idling with Hi3861L heartbeat.\n");
        while (!g_stop) sleep(5);
    }

    if (hc_ok) hichannel_close();
    return 0;
}
