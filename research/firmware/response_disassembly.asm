# Hi3861L response handlers (static); code sha256 e3b68afd01d2a39d3fa059d3143a8650329584ac14b0b7ac1674880830d36ba7
# load base 0x0040d3c0; image->runtime add 0x40d3c0
# 48-bit l.li decoded with the commit-pinned Huawei LLI specification.

# cmd_get_wifi_version entry 0x0041be02 / image 0xea42
0041be02  efe23da4      jal t0, -0x215be
0041be06  37d41100      lui s0, 0x11d
0041be0a  8327047c      lw a5, 0x7c0(s0)
0041be0e  4111          c.addi sp, -0x10
0041be10  2304a100      sb a0, 8(sp)    ; sp+8 = incoming a0 (entry index 24)
0041be14  3ec6          c.swsp a5, 0xc(sp)
0041be16  9d67          c.lui a5, 7
0041be18  9387a780      addi a5, a5, -0x7f6
0041be1c  a314f100      sh a5, 9(sp)    ; sp+9..10 = 0x0a,0x68
0041be20  9305f002      addi a1, zero, 0x2f
0041be24  930760fa      addi a5, zero, -0x5a
0041be28  1f0520334900  l.li a0, 0x00493320    ; l.li logging module string
0041be2e  a305f100      sb a5, 0xb(sp)    ; sp+11 = 0xa6
0041be32  eff03d96      jal -0x2069e
0041be36  9f0820334900  l.li a7, 0x00493320    ; l.li logging module string
0041be3c  01c9          c.beqz a0, 0x10
0041be3e  4685          c.mv a0, a7
0041be40  9305f002      addi a1, zero, 0x2f
0041be44  eff01d95      jal -0x206b0
0041be48  93081500      addi a7, a0, 1
0041be4c  93078006      addi a5, zero, 0x68
0041be50  2947          c.li a4, 0xa
0041be52  c685          c.mv a1, a7
0041be54  1308600a      addi a6, zero, 0xa6
0041be58  9f0664304900  l.li a3, 0x00493064    ; l.li function-name string
0041be5e  1306303f      addi a2, zero, 0x3f3
0041be62  1f05ac314900  l.li a0, 0x004931ac    ; l.li version log format
0041be68  efe04de4      jal -0x219bc
0041be6c  9145          c.li a1, 4    ; len = 4
0041be6e  2800          c.addi4spn a0, sp, 8    ; a0 = sp+8
0041be70  eff01fa9      jal -0x570    ; call send wrapper 0x41b900
0041be74  3247          c.lwsp a4, 0xc(sp)
0041be76  8327047c      lw a5, 0x7c0(s0)
0041be7a  13351500      seqz a0, a0    ; a0 = (send return == 0)
0041be7e  6304f700      beq a4, a5, 8
0041be82  efa06db3      jal -0x25cca
0041be86  4101          c.addi sp, 0x10
0041be88  6fe01d9e      j -0x21620    ; tail to restore helper 0x3fa868

# cmd_get_wakeup_reason entry 0x0041bc8e / image 0xe8ce
0041bc8e  efe2ddb9      jal t0, -0x21464
0041bc92  b7d41100      lui s1, 0x11d
0041bc96  83a7047c      lw a5, 0x7c0(s1)
0041bc9a  4111          c.addi sp, -0x10
0041bc9c  aa89          c.mv s3, a0
0041bc9e  3ec6          c.swsp a5, 0xc(sp)
0041bca0  ef507039      jal 0x5b96    ; get reason code (image 0x14476, runtime 0x421836)
0041bca4  7d15          c.addi a0, -1
0041bca6  b947          c.li a5, 0xe
0041bca8  0144          c.li s0, 0
0041bcaa  63e7a700      bltu a5, a0, 0xe
0041bcae  9f07302f4900  l.li a5, 0x00492f30    ; l.li reason table base 0x492f30
0041bcb4  3e95          c.add a0, a5
0041bcb6  0021          c.lbu s0, 0(a0)    ; c.lbu reason = table[code-1]
0041bcb8  930744ff      addi a5, s0, -0xc
0041bcbc  1949          c.li s2, 6
0041bcbe  6367f900      bltu s2, a5, 0xe
0041bcc2  ef803062      jal 0x8e22
0041bcc6  63032501      beq a0, s2, 6
0041bcca  5914          c.addi s0, -0xa
0041bccc  9305f002      addi a1, zero, 0x2f
0041bcd0  1f0520334900  l.li a0, 0x00493320
0041bcd6  eff0fdab      jal -0x20542
0041bcda  9f0720334900  l.li a5, 0x00493320
0041bce0  01c9          c.beqz a0, 0x10
0041bce2  3e85          c.mv a0, a5
0041bce4  9305f002      addi a1, zero, 0x2f
0041bce8  eff0ddaa      jal -0x20554
0041bcec  93071500      addi a5, a0, 1
0041bcf0  be85          c.mv a1, a5
0041bcf2  2287          c.mv a4, s0
0041bcf4  9f061c304900  l.li a3, 0x0049301c
0041bcfa  13063036      addi a2, zero, 0x363
0041bcfe  1f05d0314900  l.li a0, 0x004931d0
0041bd04  efe08dfa      jal -0x21858
0041bd08  8945          c.li a1, 2
0041bd0a  2800          c.addi4spn a0, sp, 8
0041bd0c  23043101      sb s3, 8(sp)    ; sp+8 = index 20
0041bd10  a3048100      sb s0, 9(sp)    ; sp+9 = reason
0041bd14  eff0dfbe      jal -0x414    ; call send wrapper; len=2
0041bd18  3247          c.lwsp a4, 0xc(sp)
0041bd1a  83a7047c      lw a5, 0x7c0(s1)
0041bd1e  13351500      seqz a0, a0
0041bd22  6304f700      beq a4, a5, 8
0041bd26  efa02dc9      jal -0x25b6e
0041bd2a  4101          c.addi sp, 0x10
0041bd2c  6fe03db3      j -0x214ce

# cmd_get_reset_flag entry 0x0041be8c / image 0xeacc
0041be8c  efe29d9b      jal t0, -0x21648
0041be90  37d41100      lui s0, 0x11d
0041be94  8327047c      lw a5, 0x7c0(s0)
0041be98  4111          c.addi sp, -0x10
0041be9a  aa84          c.mv s1, a0
0041be9c  4800          c.addi4spn a0, sp, 4
0041be9e  3ec6          c.swsp a5, 0xc(sp)
0041bea0  ef602059      jal 0x6592    ; get flag into sp+4 (image 0x15072, runtime 0x422432)
0041bea4  0547          c.li a4, 1
0041bea6  8147          c.li a5, 0
0041bea8  6310e502      bne a0, a4, 0x20    ; only status==1 reaches send
0041beac  0145          c.li a0, 0
0041beae  ef602010      jal 0x6102
0041beb2  9247          c.lwsp a5, 4(sp)
0041beb4  8945          c.li a1, 2
0041beb6  2800          c.addi4spn a0, sp, 8
0041beb8  a304f100      sb a5, 9(sp)    ; sp+9 = low byte of flag
0041bebc  23049100      sb s1, 8(sp)    ; sp+8 = index 31
0041bec0  eff01fa4      jal -0x5c0    ; call send wrapper; len=2
0041bec4  93371500      seqz a5, a0
0041bec8  3e85          c.mv a0, a5
0041beca  3247          c.lwsp a4, 0xc(sp)
0041becc  8327047c      lw a5, 0x7c0(s0)
0041bed0  6304f700      beq a4, a5, 8
0041bed4  efa04dae      jal -0x25d1c
0041bed8  4101          c.addi sp, 0x10
0041beda  6fe0fd98      j -0x21672

# send wrapper 0x0041b900 / image 0xe540
0041b900  efe25df4      jal t0, -0x210bc
0041b904  ef10a779      jal 0x7179a
0041b908  6fe01df6      j -0x210a0

# downstream payload send slice 0x48d09e; not a complete CFG
0048d0ae  01c9          c.beqz a0, 0x10
0048d0b0  9387f5ff      addi a5, a1, -1
0048d0b4  1307b05d      addi a4, zero, 0x5db
0048d0ba  637ff700      bgeu a4, a5, 0x1e
0048d0de  ef501d88      jal -0x2a780
0048d0f0  ef606fdd      jal -0x9a2a
0048d0fc  efe066f2      jal -0x918da
0048d100  8547          c.li a5, 1
0048d14e  ef00702d      jal 0xad6
