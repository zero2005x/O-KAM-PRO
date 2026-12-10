/*
 * BMW1 Doorbell Hi3861L Pinmux Initialization
 *
 * CRITICAL HARDWARE DIFFERENCE vs Hi3861L reference board:
 * BMW1 uses 1-bit SDIO ONLY (GPIO 11=CMD, 12=CLK, 13=D0).
 * GPIO 2  = T31Z SoC power enable (OUT: 1=ON, 0=OFF)
 * GPIO 5  = PIR wakeup sensor (IN)
 * GPIO 6  = PIR control output (OUT)
 * GPIO 7  = Doorbell / reset key (IN, pull-down)
 * GPIO 9  = Battery voltage ADC4 (IN, no pull) -- DO NOT MUX TO SDIO_D2!
 * GPIO 10 = Board power latch (OUT, pull-up)   -- DO NOT MUX TO SDIO_D3!
 * GPIO 14 = USB charge detect (IN, pull-down)  -- DO NOT MUX TO SDIO_D1!
 */

#include <hi_io.h>

hi_void app_io_init(hi_void)
{
    /* Debug UART0 */
    (hi_void)hi_io_set_func(HI_IO_NAME_GPIO_3, HI_IO_FUNC_GPIO_3_UART0_TXD);
    (hi_void)hi_io_set_func(HI_IO_NAME_GPIO_4, HI_IO_FUNC_GPIO_4_UART0_RXD);

    /* 1-bit SDIO ONLY (verified from BMW1 app_hardware_init 0x4194ca) */
#ifdef CONFIG_SDIO_SUPPORT
    (hi_void)hi_io_set_func(HI_IO_NAME_GPIO_11, HI_IO_FUNC_GPIO_11_SDIO_CMD);
    (hi_void)hi_io_set_func(HI_IO_NAME_GPIO_12, HI_IO_FUNC_GPIO_12_SDIO_CLK);
    (hi_void)hi_io_set_func(HI_IO_NAME_GPIO_13, HI_IO_FUNC_GPIO_13_SDIO_D0);
    (hi_void)hi_io_set_pull(HI_IO_NAME_GPIO_13, HI_IO_PULL_UP);
#endif
}
