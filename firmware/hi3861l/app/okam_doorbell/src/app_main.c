/*
 * BMW1 Doorbell Open Firmware Entry Point (Hi3861LV100)
 *
 * Clean-room replacement for stock vendor Hi3861L app:
 *   - 1-bit SDIO ONLY (GPIO 11/12/13) preserving BMW1 power/battery/PIR/key/charge pins
 *   - hichannel.ko compatible 64-byte HCC + vlwip Ethernet bridge
 *   - Bit-exact SDIO OTA receiver (cmd_update) for future flash updates without UART
 *   - LAN-only Raspberry Pi TCP keepalive & remote wakeup (ZERO external cloud)
 */

#include "okam_doorbell.h"

#include <hi3861_platform.h>
#include <hi_cipher.h>
#include <hi_cpu.h>
#include <hi_crash.h>
#include <hi_event.h>
#include <hi_flash.h>
#include <hi_io.h>
#include <hi_lowpower.h>
#include <hi_mdm.h>
#include <hi_nv.h>
#include <hi_partition_table.h>
#include <hi_sal.h>
#include <hi_sdio_slave.h>
#include <hi_time.h>
#include <hi_uart.h>
#include <hi_upg_api.h>
#include <hi_ver.h>
#include <hi_wifi_api.h>
#include <lwip/tcpip.h>
#include <stdio.h>

#define APP_INIT_EVENT_NUM  4
#define APP_INIT_VAP_NUM    2
#define APP_INIT_USR_NUM    2

extern hi_void app_io_init(hi_void);

static hi_bool g_have_inited = HI_FALSE;

static hi_void peripheral_init(hi_void)
{
    hi_cipher_set_clk_switch(HI_TRUE);
    hi_flash_deinit();
    (hi_void)hi_flash_init();

    if (g_have_inited) {
        (hi_void)hi_uart_lp_restore(HI_UART_IDX_0);
    }
    g_have_inited = HI_TRUE;

    app_io_init();
    (hi_void)hi_cipher_init();
}

static hi_u32 lp_before_sleep(hi_void)
{
    if (hi_lpc_get_type() == HI_DEEP_SLEEP) {
        (hi_void)hi_uart_lp_save(HI_UART_IDX_0);
    }
    return HI_ERR_SUCCESS;
}

static hi_u32 lp_after_sleep(hi_void)
{
    return HI_ERR_SUCCESS;
}

hi_void app_main(hi_void)
{
    printf("okam-doorbell hi3861l v%u.%u.%u (sdk:%s)\r\n",
           OKAM_HI3861L_VER_MAJOR, OKAM_HI3861L_VER_MINOR, OKAM_HI3861L_VER_PATCH,
           hi_get_sdk_version());

    peripheral_init();
    hi_lpc_register_wakeup_entry(peripheral_init);

    (hi_void)hi_factory_nv_init(HI_FNV_DEFAULT_ADDR, HI_NV_DEFAULT_TOTAL_SIZE, HI_NV_DEFAULT_BLOCK_SIZE);
    (hi_void)hi_flash_partition_init();
    hi_flash_partition_table *ptable = hi_get_partition_table();
    if (ptable != HI_NULL) {
        (hi_void)hi_nv_init(ptable->table[HI_FLASH_PARTITON_NORMAL_NV].addr,
                            ptable->table[HI_FLASH_PARTITON_NORMAL_NV].size,
                            HI_NV_DEFAULT_BLOCK_SIZE);
    }

    (hi_void)hi_upg_init();
    (hi_void)hi_event_init(APP_INIT_EVENT_NUM, HI_NULL);
    hi_sal_init();
    hi_syserr_watchdog_debug(HI_FALSE);
    (hi_void)hi_lpc_init();
    (hi_void)hi_lpc_register_hw_handler(lp_before_sleep, lp_after_sleep);

    /* Configure BMW1 GPIOs, power latch (GPIO 10), PIR/Key wakeup ISRs,
       and hold T31Z power LOW briefly so OTA/soft-reboot always cold-boots T31Z cleanly */
    okam_hw_init();
    okam_hw_soc_power_off();

    tcpip_init(HI_NULL, HI_NULL);
    (hi_void)hi_wifi_init(APP_INIT_VAP_NUM, APP_INIT_USR_NUM);

    okam_cmd_init();
    okam_keepalive_init();

#ifdef CONFIG_SDIO_SUPPORT
    hi_sdio_set_powerdown_when_deep_sleep(HI_FALSE);
    (hi_void)okam_hcc_sdio_init();
#endif

    /* Allow T31Z power rail to discharge & sdio_init_worker to register callbacks,
       then boot T31Z Linux SoC (GPIO 2 = HIGH) */
    hi_sleep(300);
    okam_hw_soc_power_on();
}
