/*
 * Hi3861L <-> T31Z hichannel.ko SDIO / 64-byte HCC Slave Bridge + vlwip Ethernet Bridge
 *
 * Wire framing verified against BMW1 hichannel.ko (oal_sdio_do_isr, oal_sdio_build_rx_list,
 * hcc_tx_hcc_hdr_init, hcc_adapt_rx_data_process) and BMW1 Hi3861L (0x48d290..0x48e0c0).
 */

#include "okam_doorbell.h"

#include <hi_cpu.h>
#include <hi_isr.h>
#include <hi_sdio_slave.h>
#include <hi_sem.h>
#include <hi_task.h>
#include <hi_time.h>
#include <hi_watchdog.h>
#include <lwip/netif.h>
#include <lwip/netifapi.h>
#include <lwip/pbuf.h>
#include <stdio.h>
#include <string.h>

#define HCC_HDR_LEN             64
#define HCC_MAIN_TYPE_DATA      0   /* WLAN Ethernet frame <-> Linux wlan0 */
#define HCC_MAIN_TYPE_USER_CMD  1   /* Netlink 28 command <-> okam-fw */
#define HCC_MAIN_TYPE_CTRL      2   /* Control */

#define RX_SLOT_COUNT           16
#define RX_SLOT_SIZE            1664
#define TX_SLOT_COUNT           16
#define TX_SLOT_SIZE            1664
#define MAX_SCATT_SLOTS         16

typedef struct {
    hi_u8  buf[RX_SLOT_SIZE] __attribute__((aligned(32)));
    hi_u16 len;
    hi_u8  used;
} rx_slot_t;

typedef struct {
    hi_u8  buf[TX_SLOT_SIZE] __attribute__((aligned(32)));
    hi_u16 aligned_len;   /* 32-byte aligned total HCC frame length */
    hi_u16 xfer_len;      /* 4-byte (<512) or 512-byte (>=512) aligned SDIO xfer_count */
    hi_u8  used;
} tx_slot_t;

static hi_u8 g_h2d_descr[64] __attribute__((aligned(32)));
static hi_u8 g_rx_discard[2048] __attribute__((aligned(32)));

static rx_slot_t g_rx_ring[RX_SLOT_COUNT];
static volatile hi_u8 g_rx_prod = 0;
static volatile hi_u8 g_rx_cons = 0;

static tx_slot_t g_tx_ring[TX_SLOT_COUNT];
static volatile hi_u8 g_tx_prod = 0;
static volatile hi_u8 g_tx_cons = 0;
static volatile hi_u8 g_tx_inflight = 0;
static volatile hi_u8 g_tx_seq = 0;

/* Current H2D SDIO write transaction state */
static volatile hi_u32 g_last_wr_len = 0;
static volatile hi_u8  g_h2d_scatt_cnt = 0;
static hi_u16          g_h2d_scatt_lens[MAX_SCATT_SLOTS];
static hi_u8           g_wr_slot_idx[MAX_SCATT_SLOTS];
static volatile hi_u8  g_wr_slot_cnt = 0;
static volatile hi_u8  g_scatt_mode = 0;

static hi_u32 g_rx_sem = 0;
static hi_u32 g_tx_sem = 0;
static hi_u32 g_sdio_ready = 0;
static hi_char g_sta_ifname[16] = "wlan0";
static volatile hi_u8 g_filter_to_host = 1;

static hi_void sdio_publish_credits(hi_u8 large_cnt, hi_u8 hi_cnt, hi_u8 rx_cnt)
{
    hi_sdio_extendfunc *ext = hi_sdio_get_extend_info();
    if (ext == HI_NULL) {
        return;
    }
    (hi_void)memset(ext, 0, sizeof(*ext));
    ext->credit_info = ((hi_u32)large_cnt << 8) |
                       ((hi_u32)hi_cnt << 16) |
                       ((hi_u32)rx_cnt << 24);
    ext->credit_isvalid = 1;
    (hi_void)hi_sdio_write_extinfo(ext);
}

static hi_s32 sdio_rdstart_cb(hi_u32 len, hi_u8 *admatable)
{
    hi_watchdog_feed();
    hi_u32 idx = 0;
    tx_slot_t *slot = &g_tx_ring[g_tx_cons];

    if (!g_tx_inflight || !slot->used || slot->aligned_len == 0) {
        (hi_void)hi_sdio_set_pad_admatab(len, admatable, idx++);
        (hi_void)hi_sdio_complete_send(admatable, idx);
        hi_cache_flush();
        return (hi_s32)idx;
    }

    hi_u32 copy_len = (len < slot->aligned_len) ? len : slot->aligned_len;
    if (hi_sdio_set_admatable(admatable, idx++, (const hi_u32 *)slot->buf, copy_len) != HI_ERR_SUCCESS) {
        return HI_ERR_FAILURE;
    }
    if (len > copy_len) {
        if (hi_sdio_set_pad_admatab(len - copy_len, admatable, idx++) != HI_ERR_SUCCESS) {
            return HI_ERR_FAILURE;
        }
    }
    if (hi_sdio_complete_send(admatable, idx) != HI_ERR_SUCCESS) {
        return HI_ERR_FAILURE;
    }
    hi_cache_flush();
    return (hi_s32)idx;
}

static hi_s32 sdio_rdover_cb(hi_void)
{
    if (g_tx_inflight) {
        g_tx_ring[g_tx_cons].used = 0;
        g_tx_cons = (hi_u8)((g_tx_cons + 1) % TX_SLOT_COUNT);
        g_tx_inflight = 0;
    }
    (hi_void)hi_sem_signal(g_tx_sem);
    return HI_ERR_SUCCESS;
}

static hi_void sdio_rderr_cb(hi_void)
{
    if (g_tx_inflight) {
        g_tx_ring[g_tx_cons].used = 0;
        g_tx_cons = (hi_u8)((g_tx_cons + 1) % TX_SLOT_COUNT);
        g_tx_inflight = 0;
    }
    (hi_void)hi_sem_signal(g_tx_sem);
}

static hi_s32 sdio_wrstart_cb(hi_u32 len, hi_u8 *admatable)
{
    hi_watchdog_feed();
    g_last_wr_len = len;
    g_wr_slot_cnt = 0;

    if (len < HCC_HDR_LEN) {
        return 0;
    }

    hi_u32 idx = 0;
    /* Slot 0 is always the 64-byte H2D control / piggyback scatter descriptor */
    if (hi_sdio_set_admatable(admatable, idx++, (const hi_u32 *)g_h2d_descr, HCC_HDR_LEN) != HI_ERR_SUCCESS) {
        return HI_ERR_FAILURE;
    }

    if (len == HCC_HDR_LEN) {
        (hi_void)hi_sdio_complete_send(admatable, idx);
        hi_cache_flush();
        return (hi_s32)idx;
    }

    hi_u32 mapped = HCC_HDR_LEN;
    if (g_h2d_scatt_cnt == 0) {
        /* Single HCC frame transfer */
        hi_u32 pkt_len = len - HCC_HDR_LEN;
        hi_u8 next = (hi_u8)((g_rx_prod + 1) % RX_SLOT_COUNT);
        if (pkt_len <= RX_SLOT_SIZE && next != g_rx_cons && !g_rx_ring[g_rx_prod].used) {
            hi_u8 sidx = g_rx_prod;
            g_rx_ring[sidx].len = (hi_u16)pkt_len;
            g_wr_slot_idx[0] = sidx;
            g_wr_slot_cnt = 1;
            if (hi_sdio_set_admatable(admatable, idx++, (const hi_u32 *)g_rx_ring[sidx].buf, pkt_len) != HI_ERR_SUCCESS) {
                return HI_ERR_FAILURE;
            }
            mapped += pkt_len;
        } else {
            hi_u32 dlen = (pkt_len <= sizeof(g_rx_discard)) ? pkt_len : sizeof(g_rx_discard);
            (hi_void)hi_sdio_set_admatable(admatable, idx++, (const hi_u32 *)g_rx_discard, dlen);
            mapped += dlen;
        }
    } else {
        /* Scatter-gather transfer using lengths from previous 64-byte piggyback descr */
        hi_u8 prod = g_rx_prod;
        for (hi_u8 i = 0; i < g_h2d_scatt_cnt && i < MAX_SCATT_SLOTS; i++) {
            hi_u32 slen = g_h2d_scatt_lens[i];
            if (slen == 0 || mapped + slen > len) {
                break;
            }
            hi_u8 next = (hi_u8)((prod + 1) % RX_SLOT_COUNT);
            if (slen <= RX_SLOT_SIZE && next != g_rx_cons && !g_rx_ring[prod].used) {
                g_rx_ring[prod].len = (hi_u16)slen;
                g_wr_slot_idx[g_wr_slot_cnt++] = prod;
                (hi_void)hi_sdio_set_admatable(admatable, idx++, (const hi_u32 *)g_rx_ring[prod].buf, slen);
                prod = next;
            } else {
                hi_u32 dlen = (slen <= sizeof(g_rx_discard)) ? slen : sizeof(g_rx_discard);
                (hi_void)hi_sdio_set_admatable(admatable, idx++, (const hi_u32 *)g_rx_discard, dlen);
            }
            mapped += slen;
        }
    }

    if (mapped < len) {
        (hi_void)hi_sdio_set_pad_admatab(len - mapped, admatable, idx++);
    }
    (hi_void)hi_sdio_complete_send(admatable, idx);
    hi_cache_flush();
    return (hi_s32)idx;
}

static hi_s32 sdio_wrover_cb(hi_void)
{
    hi_cache_flush();
    if (g_last_wr_len == HCC_HDR_LEN) {
        /* Control descriptor packet */
        hi_u32 ctrl_type = 0;
        (hi_void)memcpy(&ctrl_type, g_h2d_descr, sizeof(ctrl_type));
        if (ctrl_type == 0) {
            g_h2d_scatt_cnt = 0;
        } else if (ctrl_type == 1) {
            g_scatt_mode = g_h2d_descr[4];
        }
        return HI_ERR_SUCCESS;
    }

    /* Commit received slots to RX ring */
    for (hi_u8 i = 0; i < g_wr_slot_cnt; i++) {
        hi_u8 sidx = g_wr_slot_idx[i];
        g_rx_ring[sidx].used = 1;
        g_rx_prod = (hi_u8)((sidx + 1) % RX_SLOT_COUNT);
    }
    if (g_wr_slot_cnt > 0) {
        (hi_void)hi_sem_signal(g_rx_sem);
    }

    /* Parse piggybacked scatter lengths for NEXT H2D transfer (byte << 3),
       unconditionally matching stock BMW1 0x48d8c6 (zero first byte => single-frame). */
    g_h2d_scatt_cnt = 0;
    for (hi_u8 i = 0; i < MAX_SCATT_SLOTS; i++) {
        if (g_h2d_descr[i] == 0) {
            break;
        }
        g_h2d_scatt_lens[i] = (hi_u16)((hi_u16)g_h2d_descr[i] << 3);
        g_h2d_scatt_cnt++;
    }
    return HI_ERR_SUCCESS;
}

static hi_void sdio_processmsg_cb(hi_u32 msg)
{
    /* Host credit / ready request bits verified from BMW1 0x48db96 */
    if ((msg & (1U << 18)) || (msg & (1U << 20))) {
        sdio_publish_credits(32, 16, 16);
        (hi_void)hi_sdio_send_sync_msg(D2H_MSG_CREDIT_UPDATE);
    }
    if (msg & (1U << 3)) {
        /* Heartbeat ACK from hichannel.ko */
    }
}

static hi_void sdio_softrst_cb(hi_void)
{
    g_h2d_scatt_cnt = 0;
    g_scatt_mode = 0;
    g_tx_inflight = 0;
    sdio_publish_credits(32, 16, 16);
    (hi_void)hi_sdio_send_sync_msg(D2H_MSG_WLAN_READY);
}

static hi_void inject_eth_to_wifi(const hi_u8 *eth_frame, hi_u16 len)
{
    if (eth_frame == HI_NULL || len < 14 || len > 1536) {
        return;
    }
    struct netif *nif = netifapi_netif_find(g_sta_ifname);
    if (nif == HI_NULL) {
        return;
    }
    struct pbuf *p = pbuf_alloc(PBUF_RAW, len, PBUF_RAM);
    if (p == HI_NULL) {
        return;
    }
    if (pbuf_take(p, eth_frame, len) == ERR_OK) {
        /* driverif_output strips ETH_PAD_SIZE before calling hwal_lwip_send,
           so hwal_lwip_send expects raw 14-byte Ethernet header at p->payload. */
        (hi_void)hwal_lwip_send(nif, p);
    }
    (hi_void)pbuf_free(p);
}

static hi_void process_rx_hcc_frame(const hi_u8 *frame, hi_u16 raw_len)
{
    if (raw_len < HCC_HDR_LEN) {
        return;
    }
    hi_u8 main_type = (frame[0] >> 4) & 0x07;
    hi_u16 hdr_len = (hi_u16)(HCC_HDR_LEN + ((frame[1] >> 5) & 0x03));
    hi_u16 pay_len = (hi_u16)((frame[2] >> 4) | ((hi_u16)frame[3] << 4));
    if (hdr_len + pay_len > raw_len || pay_len == 0) {
        return;
    }
    const hi_u8 *payload = frame + hdr_len;
    if (main_type == HCC_MAIN_TYPE_USER_CMD) {
        okam_cmd_handle(payload, pay_len);
    } else if (main_type == HCC_MAIN_TYPE_DATA) {
        inject_eth_to_wifi(payload, pay_len);
    }
}

static hi_void *hcc_rx_task(hi_void *arg)
{
    hi_unref_param(arg);
    for (;;) {
        (hi_void)hi_sem_wait(g_rx_sem, HI_SYS_WAIT_FOREVER);
        while (g_rx_ring[g_rx_cons].used) {
            rx_slot_t *slot = &g_rx_ring[g_rx_cons];
            process_rx_hcc_frame(slot->buf, slot->len);
            slot->used = 0;
            g_rx_cons = (hi_u8)((g_rx_cons + 1) % RX_SLOT_COUNT);
        }
    }
    return HI_NULL;
}

static hi_void *hcc_tx_task(hi_void *arg)
{
    hi_unref_param(arg);
    for (;;) {
        (hi_void)hi_sem_wait(g_tx_sem, 200);
        if (!g_sdio_ready || g_tx_inflight) {
            continue;
        }
        if (!g_tx_ring[g_tx_cons].used) {
            continue;
        }
        tx_slot_t *slot = &g_tx_ring[g_tx_cons];
        hi_sdio_extendfunc *ext = hi_sdio_get_extend_info();
        if (ext == HI_NULL) {
            continue;
        }
        (hi_void)memset(ext, 0, sizeof(*ext));
        ext->comm_reg[0] = (hi_u8)(slot->aligned_len >> 5);
        ext->comm_reg[1] = 0;
        ext->commreg_isvalid = 1;
        ext->valid_commreg_cnt = 0; /* writes comm_reg[0..3] incl. 0 terminator */
        ext->xfer_count = slot->xfer_len;
        g_tx_inflight = 1;
        (hi_void)hi_sdio_write_extinfo(ext);
        hi_sdio_send_data(slot->xfer_len);
    }
    return HI_NULL;
}

static hi_s32 hcc_enqueue_d2h_common(hi_u8 main_type, const hi_u8 *payload,
                                     struct pbuf *pbuf_src, hi_u16 pbuf_off, hi_u16 len)
{
    if (!g_sdio_ready || len == 0 || (HCC_HDR_LEN + len) > TX_SLOT_SIZE - 32) {
        return -1;
    }
    if (pbuf_src == HI_NULL && payload == HI_NULL) {
        return -1;
    }

    hi_u32 int_val = hi_int_lock();
    hi_u8 next = (hi_u8)((g_tx_prod + 1) % TX_SLOT_COUNT);
    if (next == g_tx_cons || g_tx_ring[g_tx_prod].used) {
        hi_int_restore(int_val);
        return -1;
    }
    tx_slot_t *slot = &g_tx_ring[g_tx_prod];
    if (pbuf_src != HI_NULL) {
        if (pbuf_copy_partial(pbuf_src, slot->buf + HCC_HDR_LEN, len, pbuf_off) != len) {
            hi_int_restore(int_val);
            return -1;
        }
    } else {
        (hi_void)memcpy(slot->buf + HCC_HDR_LEN, payload, len);
    }

    (hi_void)memset(slot->buf, 0, HCC_HDR_LEN);
    hi_u8 seq = g_tx_seq++;
    slot->buf[0] = (hi_u8)((main_type & 0x07) << 4);
    slot->buf[1] = 0x00; /* pad_payload=0 -> header_len = 0x40 */
    slot->buf[2] = (hi_u8)(((len & 0x0f) << 4) | (seq & 0x0f));
    slot->buf[3] = (hi_u8)((len >> 4) & 0xff);

    hi_u16 total = (hi_u16)(HCC_HDR_LEN + len);
    hi_u16 aligned32 = (hi_u16)((total + 31U) & ~31U);
    if (aligned32 > total) {
        (hi_void)memset(slot->buf + total, 0, aligned32 - total);
    }
    hi_u16 xfer = (aligned32 < 512U) ? (hi_u16)((aligned32 + 3U) & ~3U)
                                     : (hi_u16)((aligned32 + 511U) & ~511U);
    slot->aligned_len = aligned32;
    slot->xfer_len = xfer;
    slot->used = 1;
    g_tx_prod = next;
    hi_int_restore(int_val);

    (hi_void)hi_sem_signal(g_tx_sem);
    return 0;
}

static hi_s32 hcc_enqueue_d2h(hi_u8 main_type, const hi_u8 *payload, hi_u16 len)
{
    return hcc_enqueue_d2h_common(main_type, payload, HI_NULL, 0, len);
}

hi_s32 okam_hcc_send_cmd_reply(const hi_u8 *data, hi_u16 len)
{
    return hcc_enqueue_d2h(HCC_MAIN_TYPE_USER_CMD, data, len);
}

hi_s32 okam_hcc_send_wlan_frame(const hi_u8 *eth_frame, hi_u16 len)
{
    return hcc_enqueue_d2h(HCC_MAIN_TYPE_DATA, eth_frame, len);
}

hi_void okam_hcc_set_sta_ifname(const hi_char *ifname)
{
    if (ifname && ifname[0]) {
        (hi_void)strncpy(g_sta_ifname, ifname, sizeof(g_sta_ifname) - 1);
        g_sta_ifname[sizeof(g_sta_ifname) - 1] = '\0';
    }
}

hi_void okam_hcc_set_filter_mode(hi_u8 to_host)
{
    g_filter_to_host = to_host ? 1 : 0;
    /* In libwifi_flash.a wal_vlwip.o: 0 = local lwIP, 1 = virtual host netif */
    (hi_void)hi_vlwip_set_default_filter(g_filter_to_host);
}

/*
 * Strong override of weak hi_virt_lwip_driverif_input() in libwifi_flash.a(wal_vlwip.o).
 * Called by Wi-Fi driver whenever a received Ethernet frame is routed to the host netif.
 */
hi_s32 hi_virt_lwip_driverif_input(struct netif *netif, struct pbuf *p)
{
    hi_unref_param(netif);
    if (p == HI_NULL) {
        return 0;
    }
    if (g_sdio_ready && g_filter_to_host && p->tot_len > ETH_PAD_SIZE) {
        hi_u16 eth_len = (hi_u16)(p->tot_len - ETH_PAD_SIZE);
        if (eth_len <= 1536U) {
            /* Zero-stack direct copy from pbuf into TX ring slot */
            (hi_void)hcc_enqueue_d2h_common(HCC_MAIN_TYPE_DATA, HI_NULL, p, ETH_PAD_SIZE, eth_len);
        }
    }
    (hi_void)pbuf_free(p);
    return 0;
}

static hi_void *sdio_init_worker(hi_void *arg)
{
    hi_unref_param(arg);
    hi_sdio_intcallback cb;
    (hi_void)memset(&cb, 0, sizeof(cb));
    cb.rdstart_callback    = sdio_rdstart_cb;
    cb.rdover_callback     = sdio_rdover_cb;
    cb.rderr_callback      = sdio_rderr_cb;
    cb.wrstart_callback    = sdio_wrstart_cb;
    cb.wrover_callback     = sdio_wrover_cb;
    cb.processmsg_callback = sdio_processmsg_cb;
    cb.soft_rst_callback   = sdio_softrst_cb;

    (hi_void)hi_sdio_register_callback(&cb);
    hi_watchdog_disable();
    hi_u32 ret = hi_sdio_init();
    hi_watchdog_enable();
    if (ret != HI_ERR_SUCCESS) {
        printf("[okam-sdio] hi_sdio_init failed: 0x%x\r\n", ret);
        return HI_NULL;
    }
    g_sdio_ready = 1;
    sdio_publish_credits(32, 16, 16);
    (hi_void)hi_sdio_send_sync_msg(D2H_MSG_WLAN_READY);
    printf("[okam-sdio] HCC/SDIO slave ready\r\n");
    return HI_NULL;
}

hi_void okam_hcc_sdio_reinit(hi_void)
{
    g_h2d_scatt_cnt = 0;
    g_scatt_mode = 0;
    g_tx_inflight = 0;
    hi_watchdog_disable();
    (hi_void)hi_sdio_reinit();
    hi_watchdog_enable();
    g_sdio_ready = 1;
    sdio_publish_credits(32, 16, 16);
    (hi_void)hi_sdio_send_sync_msg(D2H_MSG_WLAN_READY);
}

hi_u32 okam_hcc_sdio_init(hi_void)
{
    (hi_void)hi_sem_bcreate(&g_rx_sem, 0);
    (hi_void)hi_sem_bcreate(&g_tx_sem, 0);

    hi_u32 tid = 0;
    hi_task_attr attr = {0};

    attr.stack_size = 4096;
    attr.task_prio = 22;
    attr.task_name = (hi_char *)"okam_hcc_rx";
    (hi_void)hi_task_create(&tid, &attr, hcc_rx_task, HI_NULL);

    attr.stack_size = 2048;
    attr.task_prio = 23;
    attr.task_name = (hi_char *)"okam_hcc_tx";
    (hi_void)hi_task_create(&tid, &attr, hcc_tx_task, HI_NULL);

    attr.stack_size = 4096;
    attr.task_prio = 24;
    attr.task_name = (hi_char *)"okam_sdio";
    return hi_task_create(&tid, &attr, sdio_init_worker, HI_NULL);
}
