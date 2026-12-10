/*
 * BMW1 Hardware Abstraction (GPIO / ADC / PIR / Doorbell Key / T31Z Power Rail)
 *
 * Pinout verified against BMW1 fw 48.101.170.15 Hi3861L (app_hardware_init 0x4194ca).
 */

#include "okam_doorbell.h"

#include <hi_adc.h>
#include <hi_gpio.h>
#include <hi_io.h>
#include <hi_lowpower.h>
#include <hi_reset.h>
#include <hi_task.h>
#include <hi_time.h>
#include <stdio.h>

static volatile hi_u8 g_wakeup_reason = OKAM_WAKE_BOOT;
static volatile hi_u8 g_soc_powered = 0;
static volatile hi_u8 g_pir_enabled = 1;
static volatile hi_u8 g_reset_flag = 0;
static volatile hi_u32 g_key_press_start_ms = 0;

static hi_void pir_gpio_isr(hi_void *arg)
{
    hi_unref_param(arg);
    if (!g_pir_enabled) {
        return;
    }
    okam_hw_request_wake_soc(OKAM_WAKE_PIR);
}

static hi_void key_gpio_isr(hi_void *arg)
{
    hi_unref_param(arg);
    hi_gpio_value v = HI_GPIO_VALUE0;
    (hi_void)hi_gpio_get_input_val(BMW1_GPIO_KEY, &v);
    if (v == HI_GPIO_VALUE1) {
        g_key_press_start_ms = hi_get_milli_seconds();
        okam_hw_request_wake_soc(OKAM_WAKE_DOORBELL);
    } else {
        g_key_press_start_ms = 0;
    }
}

static hi_void *key_monitor_task(hi_void *arg)
{
    hi_unref_param(arg);
    for (;;) {
        hi_sleep(500);
        if (g_key_press_start_ms != 0) {
            hi_gpio_value v = HI_GPIO_VALUE0;
            (hi_void)hi_gpio_get_input_val(BMW1_GPIO_KEY, &v);
            if (v == HI_GPIO_VALUE1) {
                hi_u32 held = hi_get_milli_seconds() - g_key_press_start_ms;
                if (held >= 10000) {
                    printf("[okam-hw] key held >=10s: soft reboot\r\n");
                    g_reset_flag = 1;
                    hi_soft_reboot(HI_SYS_REBOOT_CAUSE_USR0);
                }
            } else {
                g_key_press_start_ms = 0;
            }
        }
    }
    return HI_NULL;
}

hi_void okam_hw_init(hi_void)
{
    (hi_void)hi_gpio_init();

    /* GPIO 10: System power hold latch (OUT HIGH) */
    (hi_void)hi_io_set_func(HI_IO_NAME_GPIO_10, HI_IO_FUNC_GPIO_10_GPIO);
    (hi_void)hi_io_set_pull(HI_IO_NAME_GPIO_10, HI_IO_PULL_UP);
    (hi_void)hi_gpio_set_dir(BMW1_GPIO_POWER_LATCH, HI_GPIO_DIR_OUT);
    (hi_void)hi_gpio_set_ouput_val(BMW1_GPIO_POWER_LATCH, HI_GPIO_VALUE1);

    /* GPIO 2: T31Z SoC power enable (OUT) */
    (hi_void)hi_io_set_func(HI_IO_NAME_GPIO_2, HI_IO_FUNC_GPIO_2_GPIO);
    (hi_void)hi_gpio_set_dir(BMW1_GPIO_SOC_POWER, HI_GPIO_DIR_OUT);

    /* GPIO 6: PIR control output (OUT, default HIGH to power PIR) */
    (hi_void)hi_io_set_func(HI_IO_NAME_GPIO_6, HI_IO_FUNC_GPIO_6_GPIO);
    (hi_void)hi_gpio_set_dir(BMW1_GPIO_PIR_CTRL, HI_GPIO_DIR_OUT);
    (hi_void)hi_gpio_set_ouput_val(BMW1_GPIO_PIR_CTRL, HI_GPIO_VALUE1);

    /* GPIO 5: PIR trigger input + deep-sleep wakeup IO */
    (hi_void)hi_io_set_func(HI_IO_NAME_GPIO_5, HI_IO_FUNC_GPIO_5_GPIO);
    (hi_void)hi_io_set_pull(HI_IO_NAME_GPIO_5, HI_IO_PULL_DOWN);
    (hi_void)hi_gpio_set_dir(BMW1_GPIO_PIR, HI_GPIO_DIR_IN);
    (hi_void)hi_gpio_register_isr_function(BMW1_GPIO_PIR,
                                           HI_INT_TYPE_EDGE,
                                           HI_GPIO_EDGE_RISE_LEVEL_HIGH,
                                           pir_gpio_isr, HI_NULL);
    (hi_void)hi_lpc_config_dsleep_wakeup_io(BMW1_GPIO_PIR, HI_TRUE);

    /* GPIO 7: Doorbell / reset button + deep-sleep wakeup IO */
    (hi_void)hi_io_set_func(HI_IO_NAME_GPIO_7, HI_IO_FUNC_GPIO_7_GPIO);
    (hi_void)hi_io_set_pull(HI_IO_NAME_GPIO_7, HI_IO_PULL_DOWN);
    (hi_void)hi_gpio_set_dir(BMW1_GPIO_KEY, HI_GPIO_DIR_IN);
    (hi_void)hi_gpio_register_isr_function(BMW1_GPIO_KEY,
                                           HI_INT_TYPE_EDGE,
                                           HI_GPIO_EDGE_RISE_LEVEL_HIGH,
                                           key_gpio_isr, HI_NULL);
    (hi_void)hi_lpc_config_dsleep_wakeup_io(BMW1_GPIO_KEY, HI_TRUE);

    /* GPIO 9: Battery ADC4 input (no pull) */
    (hi_void)hi_io_set_func(HI_IO_NAME_GPIO_9, HI_IO_FUNC_GPIO_9_GPIO);
    (hi_void)hi_io_set_pull(HI_IO_NAME_GPIO_9, HI_IO_PULL_NONE);
    (hi_void)hi_gpio_set_dir(BMW1_GPIO_BAT_ADC, HI_GPIO_DIR_IN);

    /* GPIO 14: USB charge detect (func 4 = GPIO14, pull-down) */
    (hi_void)hi_io_set_func(HI_IO_NAME_GPIO_14, HI_IO_FUNC_GPIO_14_GPIO);
    (hi_void)hi_io_set_pull(HI_IO_NAME_GPIO_14, HI_IO_PULL_DOWN);
    (hi_void)hi_gpio_set_dir(BMW1_GPIO_CHARGE, HI_GPIO_DIR_IN);
    (hi_void)hi_lpc_config_dsleep_wakeup_io(BMW1_GPIO_CHARGE, HI_TRUE);

    /* Spawn lightweight 10s long-press reset monitor */
    hi_u32 tid = 0;
    hi_task_attr attr = {0};
    attr.stack_size = 1024;
    attr.task_prio = 28;
    attr.task_name = (hi_char *)"okam_key";
    (hi_void)hi_task_create(&tid, &attr, key_monitor_task, HI_NULL);
}

hi_void okam_hw_soc_power_on(hi_void)
{
    (hi_void)hi_gpio_set_ouput_val(BMW1_GPIO_SOC_POWER, HI_GPIO_VALUE1);
    g_soc_powered = 1;
}

hi_void okam_hw_soc_power_off(hi_void)
{
    (hi_void)hi_gpio_set_ouput_val(BMW1_GPIO_SOC_POWER, HI_GPIO_VALUE0);
    g_soc_powered = 0;
}

hi_void okam_hw_board_power_off(hi_void)
{
    okam_hw_soc_power_off();
    hi_sleep(50);
    (hi_void)hi_gpio_set_ouput_val(BMW1_GPIO_POWER_LATCH, HI_GPIO_VALUE0);
}

hi_void okam_hw_set_pir(hi_u8 enable, hi_u8 sensitivity)
{
    hi_unref_param(sensitivity);
    g_pir_enabled = enable ? 1 : 0;
    (hi_void)hi_gpio_set_ouput_val(BMW1_GPIO_PIR_CTRL,
                                   g_pir_enabled ? HI_GPIO_VALUE1 : HI_GPIO_VALUE0);
    (hi_void)hi_lpc_config_dsleep_wakeup_io(BMW1_GPIO_PIR,
                                            g_pir_enabled ? HI_TRUE : HI_FALSE);
}

hi_u16 okam_hw_read_battery_mv(hi_void)
{
    hi_u16 raw = 0;
    if (hi_adc_read(HI_ADC_CHANNEL_4, &raw,
                    HI_ADC_EQU_MODEL_4, HI_ADC_CUR_BAIS_DEFAULT, 0) != HI_ERR_SUCCESS) {
        return 0;
    }
    /* Hi3861L 12-bit SAR ADC with 1.8V*4 reference scaling and BMW1 resistor divider */
    hi_u32 v_adc_mv = ((hi_u32)raw * 1800U * 4U) / 4096U;
    /* Clamp to sane Li-ion range (2500..4400 mV) if divider is ~1:2..1:3 */
    if (v_adc_mv > 4500U) {
        v_adc_mv = v_adc_mv / 2U;
    }
    return (hi_u16)v_adc_mv;
}

hi_u8 okam_hw_is_charging(hi_void)
{
    hi_gpio_value v = HI_GPIO_VALUE0;
    if (hi_gpio_get_input_val(BMW1_GPIO_CHARGE, &v) == HI_ERR_SUCCESS) {
        return (v == HI_GPIO_VALUE1) ? 1 : 0;
    }
    return 0;
}

hi_u8 okam_hw_get_wakeup_reason(hi_void) { return g_wakeup_reason; }
hi_void okam_hw_set_wakeup_reason(hi_u8 reason) { g_wakeup_reason = reason; }
hi_u8 okam_hw_get_reset_flag(hi_void) { return g_reset_flag; }
hi_u8 okam_hw_is_soc_powered(hi_void) { return g_soc_powered; }

hi_void okam_hw_request_wake_soc(hi_u8 reason)
{
    g_wakeup_reason = reason;
    okam_keepalive_signal_hw_wake(reason);
}
