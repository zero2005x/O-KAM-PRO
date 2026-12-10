# Hi3861L send object / queue; code sha256 e3b68afd01d2a39d3fa059d3143a8650329584ac14b0b7ac1674880830d36ba7
# load base 0x0040d3c0; image->runtime add 0x40d3c0
# 0x48d09e: send object allocation -> copy -> header -> queue

# send range 0x0048d09e..0x0048d15c
0x0048d09e  efd2c6f8      jal t0, -0x92874  ; -> 0x003fa82a
0x0048d0a2  37d91100      lui s2, 0x11d
0x0048d0a6  8327097c      lw a5, 0x7c0(s2)
0x0048d0aa  4111          c.addi sp, -0x10
0x0048d0ac  3ec6          c.swsp a5, 0xc(sp)
0x0048d0ae  01c9          c.beqz a0, 0x10  ; -> 0x0048d0be
0x0048d0b0  9387f5ff      addi a5, a1, -1
0x0048d0b4  1307b05d      addi a4, zero, 0x5db
0x0048d0b8  ae84          c.mv s1, a1
0x0048d0ba  637ff700      bgeu a4, a5, 0x1e  ; -> 0x0048d0d8
0x0048d0be  1f0570c44900  l.li a0, 0x0049c470
0x0048d0c4  efd086be      jal -0x92c18  ; -> 0x003fa4ac
0x0048d0c8  0545          c.li a0, 1
0x0048d0ca  3247          c.lwsp a4, 0xc(sp)
0x0048d0cc  8327097c      lw a5, 0x7c0(s2)
0x0048d0d0  6303f708      beq a4, a5, 0x86  ; -> 0x0048d156
0x0048d0d4  ef90468e      jal -0x96f1c  ; -> 0x003f61b8
0x0048d0d8  aa89          c.mv s3, a0
0x0048d0da  8145          c.li a1, 0
0x0048d0dc  2685          c.mv a0, s1
0x0048d0de  ef501d88      jal -0x2a780  ; -> 0x0046295e
0x0048d0e2  2a84          c.mv s0, a0
0x0048d0e4  09e5          c.bnez a0, 0xa  ; -> 0x0048d0ee
0x0048d0e6  1f05a4c44900  l.li a0, 0x0049c4a4
0x0048d0ec  e1bf          c.j -0x28  ; -> 0x0048d0c4
0x0048d0ee  a685          c.mv a1, s1
0x0048d0f0  ef606fdd      jal -0x9a2a  ; -> 0x004836c6
0x0048d0f4  6848          c.lw a0, 0x54(s0)
0x0048d0f6  a686          c.mv a3, s1
0x0048d0f8  4e86          c.mv a2, s3
0x0048d0fa  a685          c.mv a1, s1
0x0048d0fc  efe066f2      jal -0x918da  ; -> 0x003fb822
0x0048d100  8547          c.li a5, 1
0x0048d102  3ec0          c.swsp a5, 0(sp)
0x0048d104  02c2          c.swsp zero, 4(sp)
0x0048d106  23040100      sb zero, 8(sp)
0x0048d10a  fd2c          c.jal 0x2fe  ; -> 0x0048d408
0x0048d10c  7c48          c.lw a5, 0x54(s0)
0x0048d10e  3848          c.lw a4, 0x50(s0)
0x0048d110  898f          c.sub a5, a0
0x0048d112  63fbe700      bgeu a5, a4, 0x16  ; -> 0x0048d128
0x0048d116  1f05d0c44900  l.li a0, 0x0049c4d0
0x0048d11c  efd006b9      jal -0x92c70  ; -> 0x003fa4ac
0x0048d120  2285          c.mv a0, s0
0x0048d122  eff01fd3      jal -0x2d0  ; -> 0x0048ce52
0x0048d126  4db7          c.j -0x5e  ; -> 0x0048d0c8
0x0048d128  5844          c.lw a4, 0xc(s0)
0x0048d12a  7cc8          c.sw a5, 0x54(s0)
0x0048d12c  3a95          c.add a0, a4
0x0048d12e  48c4          c.sw a0, 0xc(s0)
0x0048d130  fdd3          c.beqz a5, -0x1a  ; -> 0x0048d116
0x0048d132  9833          c.lbu a4, 1(a5)
0x0048d134  0146          c.li a2, 0
0x0048d136  8145          c.li a1, 0
0x0048d138  1377f7f9      andi a4, a4, -0x61
0x0048d13c  98b3          c.sb a4, 1(a5)
0x0048d13e  2285          c.mv a0, s0
0x0048d140  eff0ffe4      jal -0x1b2  ; -> 0x0048cf8e
0x0048d144  71dd          c.beqz a0, -0x24  ; -> 0x0048d120
0x0048d146  93950401      slli a1, s1, 0x10
0x0048d14a  0a86          c.mv a2, sp
0x0048d14c  c181          c.srli a1, 0x10
0x0048d14e  ef00702d      jal 0xad6  ; -> 0x0048dc24
0x0048d152  0145          c.li a0, 0
0x0048d154  9dbf          c.j -0x8a  ; -> 0x0048d0ca
0x0048d156  4101          c.addi sp, 0x10
0x0048d158  6fd066f0      j -0x928fa  ; -> 0x003fa85e

# alloc range 0x0046295e..0x004629a4
0x0046295e  ef7279ee      jal t0, -0x6811a  ; -> 0x003fa844
0x00462962  4111          c.addi sp, -0x10
0x00462964  2a84          c.mv s0, a0
0x00462966  2ec6          c.swsp a1, 0xc(sp)
0x00462968  0685          c.mv a0, ra
0x0046296a  ef70a9fb      jal -0x68846  ; -> 0x003fa124
0x0046296e  1305f401      addi a0, s0, 0x1f
0x00462972  ef003253      jal 0x20d32  ; -> 0x004836a4
0x00462976  05c5          c.beqz a0, 0x28  ; -> 0x0046299e
0x00462978  7c49          c.lw a5, 0x54(a0)
0x0046297a  b245          c.lwsp a1, 0xc(sp)
0x0046297c  184d          c.lw a4, 0x18(a0)
0x0046297e  23220506      sw zero, 0x64(a0)
0x00462982  ae97          c.add a5, a1
0x00462984  ba95          c.add a1, a4
0x00462986  7cc9          c.sw a5, 0x54(a0)
0x00462988  0ccd          c.sw a1, 0x18(a0)
0x0046298a  93f6f701      andi a3, a5, 0x1f
0x0046298e  81ca          c.beqz a3, 0x10  ; -> 0x0046299e
0x00462990  13070002      addi a4, zero, 0x20
0x00462994  158f          c.sub a4, a3
0x00462996  ba97          c.add a5, a4
0x00462998  ba95          c.add a1, a4
0x0046299a  7cc9          c.sw a5, 0x54(a0)
0x0046299c  0ccd          c.sw a1, 0x18(a0)
0x0046299e  4101          c.addi sp, 0x10
0x004629a0  6f7099ec      j -0x68138  ; -> 0x003fa868

# core_alloc range 0x00483606..0x00483698
0x00483606  ef72e7a3      jal t0, -0x88dc2  ; -> 0x003fa844
0x0048360a  aa84          c.mv s1, a0
0x0048360c  03a54133      lw a0, 0x334(gp)
0x00483610  13060002      addi a2, zero, 0x20
0x00483614  93050008      addi a1, zero, 0x80
0x00483618  ef50d7f1      jal -0x8a0e4  ; -> 0x003f9534
0x0048361c  2a84          c.mv s0, a0
0x0048361e  01ed          c.bnez a0, 0x18  ; -> 0x00483636
0x00483620  9f0501ff0000  l.li a1, 0x0000ff01
0x00483626  1f057e000f04  l.li a0, 0x040f007e
0x0048362c  ef30f6c2      jal -0x9c3d2  ; -> 0x003e725a
0x00483630  2285          c.mv a0, s0
0x00483632  6f7067a3      j -0x88dca  ; -> 0x003fa868
0x00483636  03a54133      lw a0, 0x334(gp)
0x0048363a  13060002      addi a2, zero, 0x20
0x0048363e  a685          c.mv a1, s1
0x00483640  ef5057ef      jal -0x8a10c  ; -> 0x003f9534
0x00483644  2a89          c.mv s2, a0
0x00483646  11ed          c.bnez a0, 0x1c  ; -> 0x00483662
0x00483648  9f0501ff0000  l.li a1, 0x0000ff01
0x0048364e  1f0596000f04  l.li a0, 0x040f0096
0x00483654  ef3076c0      jal -0x9c3fa  ; -> 0x003e725a
0x00483658  2285          c.mv a0, s0
0x0048365a  ef7097f3      jal -0x880c8  ; -> 0x003fb592
0x0048365e  0144          c.li s0, 0
0x00483660  c1bf          c.j -0x30  ; -> 0x00483630
0x00483662  93060007      addi a3, zero, 0x70
0x00483666  0146          c.li a2, 0
0x00483668  93050007      addi a1, zero, 0x70
0x0048366c  2285          c.mv a0, s0
0x0048366e  ef8027a7      jal -0x87d8e  ; -> 0x003fb8e0
0x00483672  a686          c.mv a3, s1
0x00483674  0146          c.li a2, 0
0x00483676  a685          c.mv a1, s1
0x00483678  4a85          c.mv a0, s2
0x0048367a  ef8067a6      jal -0x87d9a  ; -> 0x003fb8e0
0x0048367e  93870408      addi a5, s1, 0x80
0x00483682  3ccc          c.sw a5, 0x58(s0)
0x00483684  8547          c.li a5, 1
0x00483686  3cd0          c.sw a5, 0x60(s0)
0x00483688  23282405      sw s2, 0x50(s0)
0x0048368c  232a2405      sw s2, 0x54(s0)
0x00483690  232c0400      sw zero, 0x18(s0)
0x00483694  44cc          c.sw s1, 0x1c(s0)
0x00483696  69bf          c.j -0x66  ; -> 0x00483630

# headroom range 0x004836a4..0x004836c6
0x004836a4  ef72079a      jal t0, -0x88e60  ; -> 0x003fa844
0x004836a8  13050504      addi a0, a0, 0x40
0x004836ac  eff0dffe      jal -0x14  ; -> 0x00483698
0x004836b0  09c9          c.beqz a0, 0x12  ; -> 0x004836c2
0x004836b2  7c49          c.lw a5, 0x54(a0)
0x004836b4  93870704      addi a5, a5, 0x40
0x004836b8  7cc9          c.sw a5, 0x54(a0)
0x004836ba  1c4d          c.lw a5, 0x18(a0)
0x004836bc  93870704      addi a5, a5, 0x40
0x004836c0  1ccd          c.sw a5, 0x18(a0)
0x004836c2  6f70679a      j -0x88e5a  ; -> 0x003fa868

# setup range 0x004836c6..0x004836f0
0x004836c6  ef72e797      jal t0, -0x88e82  ; -> 0x003fa844
0x004836ca  1c4d          c.lw a5, 0x18(a0)
0x004836cc  5845          c.lw a4, 0xc(a0)
0x004836ce  2049          c.lw s0, 0x50(a0)
0x004836d0  3e94          c.add s0, a5
0x004836d2  ae97          c.add a5, a1
0x004836d4  ba95          c.add a1, a4
0x004836d6  584d          c.lw a4, 0x1c(a0)
0x004836d8  1ccd          c.sw a5, 0x18(a0)
0x004836da  4cc5          c.sw a1, 0xc(a0)
0x004836dc  6377f700      bgeu a4, a5, 0xe  ; -> 0x004836ea
0x004836e0  1f0508b04900  l.li a0, 0x0049b008
0x004836e6  ef60b7d7      jal -0x89286  ; -> 0x003fa460
0x004836ea  2285          c.mv a0, s0
0x004836ec  6f70c797      j -0x88e84  ; -> 0x003fa868

# node range 0x0048cf8e..0x0048cffa
0x0048cf8e  efd2d689      jal t0, -0x92764  ; -> 0x003fa82a
0x0048cf92  aa84          c.mv s1, a0
0x0048cf94  2e89          c.mv s2, a1
0x0048cf96  b289          c.mv s3, a2
0x0048cf98  ef00b04f      jal 0xcfa  ; -> 0x0048dc92
0x0048cf9c  2a84          c.mv s0, a0
0x0048cf9e  29c1          c.beqz a0, 0x42  ; -> 0x0048cfe0
0x0048cfa0  93064002      addi a3, zero, 0x24
0x0048cfa4  0146          c.li a2, 0
0x0048cfa6  93054002      addi a1, zero, 0x24
0x0048cfaa  efe07693      jal -0x916ca  ; -> 0x003fb8e0
0x0048cfae  9f0778ce4800  l.li a5, 0x0048ce78
0x0048cfb4  1ccc          c.sw a5, 0x18(s0)
0x0048cfb6  8547          c.li a5, 1
0x0048cfb8  5cb8          c.sb a5, 21(s0)
0x0048cfba  04c8          c.sw s1, 0x10(s0)
0x0048cfbc  230a2401      sb s2, 0x14(s0)
0x0048cfc0  8947          c.li a5, 2
0x0048cfc2  6307f900      beq s2, a5, 0xe  ; -> 0x0048cfd0
0x0048cfc6  8d47          c.li a5, 3
0x0048cfc8  630ff900      beq s2, a5, 0x1e  ; -> 0x0048cfe6
0x0048cfcc  63120902      bnez s2, 0x24  ; -> 0x0048cff0
0x0048cfd0  fc48          c.lw a5, 0x54(s1)
0x0048cfd2  1cc0          c.sw a5, 0(s0)
0x0048cfd4  dc44          c.lw a5, 0xc(s1)
0x0048cfd6  63940900      bnez s3, 8  ; -> 0x0048cfde
0x0048cfda  fd07          c.addi a5, 0x1f
0x0048cfdc  819b          c.andi a5, -0x20
0x0048cfde  5cc0          c.sw a5, 4(s0)
0x0048cfe0  2285          c.mv a0, s0
0x0048cfe2  6fd0d687      j -0x92784  ; -> 0x003fa85e
0x0048cfe6  dc40          c.lw a5, 4(s1)
0x0048cfe8  1cc0          c.sw a5, 0(s0)
0x0048cfea  83d7a400      lhu a5, 0xa(s1)
0x0048cfee  e5b7          c.j -0x18  ; -> 0x0048cfd6
0x0048cff0  2285          c.mv a0, s0
0x0048cff2  ef00304b      jal 0xcb2  ; -> 0x0048dca4
0x0048cff6  0144          c.li s0, 0
0x0048cff8  e5b7          c.j -0x18  ; -> 0x0048cfe0

# header range 0x0048d436..0x0048d4c8
0x0048d436  efd2e6c0      jal t0, -0x92bf2  ; -> 0x003fa844
0x0048d43a  4111          c.addi sp, -0x10
0x0048d43c  11c1          c.beqz a0, 4  ; -> 0x0048d440
0x0048d43e  09ea          c.bnez a2, 0x12  ; -> 0x0048d450
0x0048d440  1f05fcc44900  l.li a0, 0x0049c4fc
0x0048d446  efd06686      jal -0x92f9a  ; -> 0x003fa4ac
0x0048d44a  4101          c.addi sp, 0x10
0x0048d44c  6fd0c6c1      j -0x92be4  ; -> 0x003fa868
0x0048d450  0041          c.lw s0, 0(a0)
0x0048d452  09e4          c.bnez s0, 0xa  ; -> 0x0048d45c
0x0048d454  1f0530c54900  l.li a0, 0x0049c530
0x0048d45a  f5b7          c.j -0x14  ; -> 0x0048d446
0x0048d45c  1c42          c.lw a5, 0(a2)
0x0048d45e  9f06fdbc0e00  l.li a3, 0x000ebcfd
0x0048d464  9d8b          c.andi a5, 7
0x0048d466  13974700      slli a4, a5, 4
0x0048d46a  1c20          c.lbu a5, 0(s0)
0x0048d46c  93f7f7f8      andi a5, a5, -0x71
0x0048d470  d98f          c.or a5, a4
0x0048d472  1ca0          c.sb a5, 0(s0)
0x0048d474  5842          c.lw a4, 4(a2)
0x0048d476  c19b          c.andi a5, -0x10
0x0048d478  32c6          c.swsp a2, 0xc(sp)
0x0048d47a  3d8b          c.andi a4, 0xf
0x0048d47c  d98f          c.or a5, a4
0x0048d47e  1ca0          c.sb a5, 0(s0)
0x0048d480  9822          c.lbu a4, 0(a3)
0x0048d482  93f7f500      andi a5, a1, 0xf
0x0048d486  9181          c.srli a1, 4
0x0048d488  2cb0          c.sb a1, 3(s0)
0x0048d48a  9207          c.slli a5, 4
0x0048d48c  93051700      addi a1, a4, 1
0x0048d490  3d8b          c.andi a4, 0xf
0x0048d492  d98f          c.or a5, a4
0x0048d494  8ca2          c.sb a1, 0(a3)
0x0048d496  3ca0          c.sb a5, 2(s0)
0x0048d498  eff01ff7      jal -0x90  ; -> 0x0048d408
0x0048d49c  3246          c.lwsp a2, 0xc(sp)
0x0048d49e  1c26          c.lbu a5, 8(a2)
0x0048d4a0  1d8d          c.sub a0, a5
0x0048d4a2  7115          c.addi a0, -4
0x0048d4a4  1375f50f      andi a0, a0, 0xff
0x0048d4a8  93771500      andi a5, a0, 1
0x0048d4ac  13977700      slli a4, a5, 7
0x0048d4b0  1c20          c.lbu a5, 0(s0)
0x0048d4b2  0581          c.srli a0, 1
0x0048d4b4  7d89          c.andi a0, 0x1f
0x0048d4b6  93f7f707      andi a5, a5, 0x7f
0x0048d4ba  d98f          c.or a5, a4
0x0048d4bc  1ca0          c.sb a5, 0(s0)
0x0048d4be  1c30          c.lbu a5, 1(s0)
0x0048d4c0  819b          c.andi a5, -0x20
0x0048d4c2  5d8d          c.or a0, a5
0x0048d4c4  08b0          c.sb a0, 1(s0)
0x0048d4c6  51b7          c.j -0x7c  ; -> 0x0048d44a

# queue range 0x0048dc24..0x0048dc92
0x0048dc24  efc216c2      jal t0, -0x933e0  ; -> 0x003fa844
0x0048dc28  37d41100      lui s0, 0x11d
0x0048dc2c  8327047c      lw a5, 0x7c0(s0)
0x0048dc30  0111          c.addi sp, -0x20
0x0048dc32  aa84          c.mv s1, a0
0x0048dc34  4808          c.addi4spn a0, sp, 0x14
0x0048dc36  2ec6          c.swsp a1, 0xc(sp)
0x0048dc38  32c4          c.swsp a2, 8(sp)
0x0048dc3a  3ece          c.swsp a5, 0x1c(sp)
0x0048dc3c  ef5026b9      jal -0x9ac6e  ; -> 0x003f2fce
0x0048dc40  6247          c.lwsp a4, 0x18(sp)
0x0048dc42  9547          c.li a5, 5
0x0048dc44  2246          c.lwsp a2, 8(sp)
0x0048dc46  b245          c.lwsp a1, 0xc(sp)
0x0048dc48  6317f700      bne a4, a5, 0xe  ; -> 0x0048dc56
0x0048dc4c  9f07fcbc0e00  l.li a5, 0x000ebcfc
0x0048dc52  9c23          c.lbu a5, 0(a5)
0x0048dc54  8de3          c.bnez a5, 0x22  ; -> 0x0048dc76
0x0048dc56  9f0750b20e00  l.li a5, 0x000eb250
0x0048dc5c  9c43          c.lw a5, 0(a5)
0x0048dc5e  89c7          c.beqz a5, 0xa  ; -> 0x0048dc68
0x0048dc60  9c4b          c.lw a5, 0x10(a5)
0x0048dc62  99c3          c.beqz a5, 6  ; -> 0x0048dc68
0x0048dc64  2685          c.mv a0, s1
0x0048dc66  8297          c.jalr a5
0x0048dc68  7247          c.lwsp a4, 0x1c(sp)
0x0048dc6a  8327047c      lw a5, 0x7c0(s0)
0x0048dc6e  630ff700      beq a4, a5, 0x1e  ; -> 0x0048dc8c
0x0048dc72  ef8066d4      jal -0x97aba  ; -> 0x003f61b8
0x0048dc76  2685          c.mv a0, s1
0x0048dc78  eff0effb      jal -0x842  ; -> 0x0048d436
0x0048dc7c  a685          c.mv a1, s1
0x0048dc7e  1f05b0b20e00  l.li a0, 0x000eb2b0
0x0048dc84  eff06fe9      jal -0x96a  ; -> 0x0048d31a
0x0048dc88  2921          c.jal 0x40a  ; -> 0x0048e092
0x0048dc8a  f9bf          c.j -0x22  ; -> 0x0048dc68
0x0048dc8c  0561          c.addi16sp sp, 0x20
0x0048dc8e  6fc0b6bd      j -0x93426  ; -> 0x003fa868

# list range 0x0048d31a..0x0048d34c
0x0048d31a  efd2a6d2      jal t0, -0x92ad6  ; -> 0x003fa844
0x0048d31e  4111          c.addi sp, -0x10
0x0048d320  2a84          c.mv s0, a0
0x0048d322  2ec6          c.swsp a1, 0xc(sp)
0x0048d324  ef70f6da      jal -0x98252  ; -> 0x003f50d2
0x0048d328  1c40          c.lw a5, 0(s0)
0x0048d32a  b245          c.lwsp a1, 0xc(sp)
0x0048d32c  d443          c.lw a3, 4(a5)
0x0048d32e  dccd          c.sw a5, 0x1c(a1)
0x0048d330  1387c501      addi a4, a1, 0x1c
0x0048d334  94d1          c.sw a3, 0x20(a1)
0x0048d336  d443          c.lw a3, 4(a5)
0x0048d338  98c2          c.sw a4, 0(a3)
0x0048d33a  d8c3          c.sw a4, 4(a5)
0x0048d33c  1c44          c.lw a5, 8(s0)
0x0048d33e  8507          c.addi a5, 1
0x0048d340  1cc4          c.sw a5, 8(s0)
0x0048d342  ef70d6d9      jal -0x98264  ; -> 0x003f50de
0x0048d346  4101          c.addi sp, 0x10
0x0048d348  6fd006d2      j -0x92ae0  ; -> 0x003fa868

# sem range 0x0048e092..0x0048e0a8
0x0048e092  efc226fb      jal t0, -0x9384e  ; -> 0x003fa844
0x0048e096  9f07ecc70e00  l.li a5, 0x000ec7ec
0x0048e09c  8843          c.lw a0, 0(a5)
0x0048e09e  8545          c.li a1, 1
0x0048e0a0  ef60f6c2      jal -0x993d2  ; -> 0x003f4cce
0x0048e0a4  6fc046fc      j -0x9383c  ; -> 0x003fa868
