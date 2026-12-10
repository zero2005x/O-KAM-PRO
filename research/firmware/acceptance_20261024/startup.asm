image 0x04e000 runtime 0x0045b3c0 99a3         c.j 0x546
image 0x04e002 runtime 0x0045b3c2 6ff069ca     j -0x60b5a
image 0x04e006 runtime 0x0045b3c6 73500030     csrwi mstatus, 0
image 0x04e00a runtime 0x0045b3ca 73504030     csrwi mie, 0
image 0x04e00e runtime 0x0045b3ce 73700430     csrci mstatus, 8
image 0x04e012 runtime 0x0045b3d2 9712c8ff     auipc t0, 0xffc81
image 0x04e016 runtime 0x0045b3d6 93822203     addi t0, t0, 0x32
image 0x04e01a runtime 0x0045b3da 8502         c.addi t0, 1
image 0x04e01c runtime 0x0045b3dc 73905230     csrw mtvec, t0
image 0x04e020 runtime 0x0045b3e0 73d0f07e     csrwi 2031, 1
image 0x04e024 runtime 0x0045b3e4 97f1cbff     auipc gp, 0xffcbf
image 0x04e028 runtime 0x0045b3e8 9381c15d     addi gp, gp, 0x5dc
image 0x04e02c runtime 0x0045b3ec 17e1cbff     auipc sp, 0xffcbe
image 0x04e030 runtime 0x0045b3f0 1301411d     addi sp, sp, 0x1d4
image 0x04e034 runtime 0x0045b3f4 e942         c.li t0, 0x1a
image 0x04e036 runtime 0x0045b3f6 37030140     lui t1, 0x40010
image 0x04e03a runtime 0x0045b3fa 13030310     addi t1, t1, 0x100
image 0x04e03e runtime 0x0045b3fe 23205300     sw t0, 0(t1)
image 0x04e042 runtime 0x0045b402 b7020140     lui t0, 0x40010
image 0x04e046 runtime 0x0045b406 93824206     addi t0, t0, 0x64
image 0x04e04a runtime 0x0045b40a 03a30200     lw t1, 0(t0)
image 0x04e04e runtime 0x0045b40e 1373f30f     andi t1, t1, 0xff
image 0x04e052 runtime 0x0045b412 9303600a     addi t2, zero, 0xa6
image 0x04e056 runtime 0x0045b416 e39a63fe     bne t2, t1, -0xc
image 0x04e05a runtime 0x0045b41a b7120000     lui t0, 1
image 0x04e05e runtime 0x0045b41e 938202b0     addi t0, t0, -0x500
image 0x04e062 runtime 0x0045b422 7390023b     csrw pmpaddr0, t0
image 0x04e066 runtime 0x0045b426 8962         c.lui t0, 2
image 0x04e068 runtime 0x0045b428 7390123b     csrw pmpaddr1, t0
image 0x04e06c runtime 0x0045b42c 9712c8ff     auipc t0, 0xffc81
image 0x04e070 runtime 0x0045b430 938242bd     addi t0, t0, -0x42c
image 0x04e074 runtime 0x0045b434 93d22200     srli t0, t0, 2
image 0x04e078 runtime 0x0045b438 7390223b     csrw pmpaddr2, t0
image 0x04e07c runtime 0x0045b43c 9752c8ff     auipc t0, 0xffc85
image 0x04e080 runtime 0x0045b440 938242a2     addi t0, t0, -0x5dc
image 0x04e084 runtime 0x0045b444 93d22200     srli t0, t0, 2
image 0x04e088 runtime 0x0045b448 7390323b     csrw pmpaddr3, t0
image 0x04e08c runtime 0x0045b44c 9732ccff     auipc t0, 0xffcc3
image 0x04e090 runtime 0x0045b450 938242bb     addi t0, t0, -0x44c
image 0x04e094 runtime 0x0045b454 93d22200     srli t0, t0, 2
image 0x04e098 runtime 0x0045b458 7390423b     csrw pmpaddr4, t0
image 0x04e09c runtime 0x0045b45c b7e20e00     lui t0, 0xee
image 0x04e0a0 runtime 0x0045b460 7390523b     csrw pmpaddr5, t0
image 0x04e0a4 runtime 0x0045b464 b7021000     lui t0, 0x100
image 0x04e0a8 runtime 0x0045b468 7390623b     csrw pmpaddr6, t0
image 0x04e0ac runtime 0x0045b46c 9722fbff     auipc t0, 0xfffb2
image 0x04e0b0 runtime 0x0045b470 938242f5     addi t0, t0, -0xac
image 0x04e0b4 runtime 0x0045b474 93d22200     srli t0, t0, 2
image 0x04e0b8 runtime 0x0045b478 7390723b     csrw pmpaddr7, t0
image 0x04e0bc runtime 0x0045b47c 97720300     auipc t0, 0x37
image 0x04e0c0 runtime 0x0045b480 938242b6     addi t0, t0, -0x49c
image 0x04e0c4 runtime 0x0045b484 93d22200     srli t0, t0, 2
image 0x04e0c8 runtime 0x0045b488 7390823b     csrw pmpaddr8, t0
image 0x04e0cc runtime 0x0045b48c 97220400     auipc t0, 0x42
image 0x04e0d0 runtime 0x0045b490 938242a1     addi t0, t0, -0x5ec
image 0x04e0d4 runtime 0x0045b494 93d22200     srli t0, t0, 2
image 0x04e0d8 runtime 0x0045b498 7390923b     csrw pmpaddr9, t0
image 0x04e0dc runtime 0x0045b49c b7025000     lui t0, 0x500
image 0x04e0e0 runtime 0x0045b4a0 7390a23b     csrw pmpaddr10, t0
image 0x04e0e4 runtime 0x0045b4a4 b7029000     lui t0, 0x900
image 0x04e0e8 runtime 0x0045b4a8 7390b23b     csrw pmpaddr11, t0
image 0x04e0ec runtime 0x0045b4ac b7129000     lui t0, 0x901
image 0x04e0f0 runtime 0x0045b4b0 93820280     addi t0, t0, -0x800
image 0x04e0f4 runtime 0x0045b4b4 7390c23b     csrw pmpaddr12, t0
image 0x04e0f8 runtime 0x0045b4b8 b702c400     lui t0, 0xc40
image 0x04e0fc runtime 0x0045b4bc 7390d23b     csrw pmpaddr14, t0
image 0x04e100 runtime 0x0045b4c0 b7c2c400     lui t0, 0xc4c
image 0x04e104 runtime 0x0045b4c4 7390e23b     csrw pmpaddr13, t0
image 0x04e108 runtime 0x0045b4c8 930230f3     addi t0, zero, -0xcd
image 0x04e10c runtime 0x0045b4cc 7390827d     csrw 2008, t0
image 0x04e110 runtime 0x0045b4d0 b702f403     lui t0, 0x3f40
image 0x04e114 runtime 0x0045b4d4 9382f2ff     addi t0, t0, -1
image 0x04e118 runtime 0x0045b4d8 7390927d     csrw 2009, t0
image 0x04e11c runtime 0x0045b4dc b7928b0f     lui t0, 0xf8b9
image 0x04e120 runtime 0x0045b4e0 93828288     addi t0, t0, -0x778
image 0x04e124 runtime 0x0045b4e4 7390023a     csrw pmpcfg0, t0
image 0x04e128 runtime 0x0045b4e8 b7028d8b     lui t0, 0x8b8d0
image 0x04e12c runtime 0x0045b4ec 9382b208     addi t0, t0, 0x8b
image 0x04e130 runtime 0x0045b4f0 7390123a     csrw pmpcfg1, t0
image 0x04e134 runtime 0x0045b4f4 b7928b00     lui t0, 0x8b9
image 0x04e138 runtime 0x0045b4f8 9382d298     addi t0, t0, -0x673
image 0x04e13c runtime 0x0045b4fc 7390223a     csrw pmpcfg2, t0
image 0x04e140 runtime 0x0045b500 b7120f00     lui t0, 0xf1
image 0x04e144 runtime 0x0045b504 9382f2f0     addi t0, t0, -0xf1
image 0x04e148 runtime 0x0045b508 7390323a     csrw pmpcfg3, t0
image 0x04e14c runtime 0x0045b50c 73d0037c     csrwi 1984, 7
image 0x04e150 runtime 0x0045b510 0f00f00f     fence 
image 0x04e154 runtime 0x0045b514 73d0107c     csrwi 1985, 1
image 0x04e158 runtime 0x0045b518 0f00f00f     fence 
image 0x04e15c runtime 0x0045b51c 93820100     mv t0, gp
image 0x04e160 runtime 0x0045b520 1723ccff     auipc t1, 0xffcc2
image 0x04e164 runtime 0x0045b524 13034329     addi t1, t1, 0x294
image 0x04e168 runtime 0x0045b528 8143         c.li t2, 0
image 0x04e16a runtime 0x0045b52a 23a07200     sw t2, 0(t0)
image 0x04e16e runtime 0x0045b52e 9102         c.addi t0, 4
image 0x04e170 runtime 0x0045b530 e3cd62fe     blt t0, t1, -6
image 0x04e174 runtime 0x0045b534 9732ccff     auipc t0, 0xffcc3
image 0x04e178 runtime 0x0045b538 9382c29a     addi t0, t0, -0x654
image 0x04e17c runtime 0x0045b53c 1733ccff     auipc t1, 0xffcc3
image 0x04e180 runtime 0x0045b540 130343a7     addi t1, t1, -0x58c
image 0x04e184 runtime 0x0045b544 8143         c.li t2, 0
image 0x04e186 runtime 0x0045b546 23a07200     sw t2, 0(t0)
image 0x04e18a runtime 0x0045b54a 9102         c.addi t0, 4
image 0x04e18c runtime 0x0045b54c e3cd62fe     blt t0, t1, -6
image 0x04e190 runtime 0x0045b550 9722ccff     auipc t0, 0xffcc2
image 0x04e194 runtime 0x0045b554 93820229     addi t0, t0, 0x290
image 0x04e198 runtime 0x0045b558 17630400     auipc t1, 0x46
image 0x04e19c runtime 0x0045b55c 13038320     addi t1, t1, 0x208
image 0x04e1a0 runtime 0x0045b560 9303806e     addi t2, zero, 0x6e8
image 0x04e1a4 runtime 0x0045b564 9a93         c.add t2, t1
image 0x04e1a6 runtime 0x0045b566 032e0300     lw t3, 0(t1)
image 0x04e1aa runtime 0x0045b56a 23a0c201     sw t3, 0(t0)
image 0x04e1ae runtime 0x0045b56e 9102         c.addi t0, 4
image 0x04e1b0 runtime 0x0045b570 1103         c.addi t1, 4
image 0x04e1b2 runtime 0x0045b572 e34a73fe     blt t1, t2, -0xc
image 0x04e1b6 runtime 0x0045b576 9712c8ff     auipc t0, 0xffc81
image 0x04e1ba runtime 0x0045b57a 9382a2a8     addi t0, t0, -0x576
image 0x04e1be runtime 0x0045b57e 1713c8ff     auipc t1, 0xffc81
image 0x04e1c2 runtime 0x0045b582 130323e8     addi t1, t1, -0x17e
image 0x04e1c6 runtime 0x0045b586 8143         c.li t2, 0
image 0x04e1c8 runtime 0x0045b588 23a07200     sw t2, 0(t0)
image 0x04e1cc runtime 0x0045b58c 9102         c.addi t0, 4
image 0x04e1ce runtime 0x0045b58e e3cd62fe     blt t0, t1, -6
image 0x04e1d2 runtime 0x0045b592 9752c8ff     auipc t0, 0xffc85
image 0x04e1d6 runtime 0x0045b596 9382e272     addi t0, t0, 0x72e
image 0x04e1da runtime 0x0045b59a 1723c9ff     auipc t1, 0xffc92
image 0x04e1de runtime 0x0045b59e 13036340     addi t1, t1, 0x406
image 0x04e1e2 runtime 0x0045b5a2 8143         c.li t2, 0
image 0x04e1e4 runtime 0x0045b5a4 23a07200     sw t2, 0(t0)
image 0x04e1e8 runtime 0x0045b5a8 9102         c.addi t0, 4
image 0x04e1ea runtime 0x0045b5aa e3cd62fe     blt t0, t1, -6
image 0x04e1ee runtime 0x0045b5ae 9722ccff     auipc t0, 0xffcc2
image 0x04e1f2 runtime 0x0045b5b2 93822221     addi t0, t0, 0x212
image 0x04e1f6 runtime 0x0045b5b6 1723faff     auipc t1, 0xfffa2
image 0x04e1fa runtime 0x0045b5ba 1303a322     addi t1, t1, 0x22a
image 0x04e1fe runtime 0x0045b5be 93038000     addi t2, zero, 8
image 0x04e202 runtime 0x0045b5c2 9a93         c.add t2, t1
image 0x04e204 runtime 0x0045b5c4 032e0300     lw t3, 0(t1)
image 0x04e208 runtime 0x0045b5c8 23a0c201     sw t3, 0(t0)
image 0x04e20c runtime 0x0045b5cc 9102         c.addi t0, 4
image 0x04e20e runtime 0x0045b5ce 1103         c.addi t1, 4
image 0x04e210 runtime 0x0045b5d0 e34a73fe     blt t1, t2, -0xc
image 0x04e214 runtime 0x0045b5d4 9712c8ff     auipc t0, 0xffc81
image 0x04e218 runtime 0x0045b5d8 9382c2e2     addi t0, t0, -0x1d4
image 0x04e21c runtime 0x0045b5dc 17230400     auipc t1, 0x42
image 0x04e220 runtime 0x0045b5e0 1303438c     addi t1, t1, -0x73c
image 0x04e224 runtime 0x0045b5e4 9783baff     auipc t2, 0xffba8
image 0x04e228 runtime 0x0045b5e8 9383c347     addi t2, t2, 0x47c
image 0x04e22c runtime 0x0045b5ec 9a93         c.add t2, t1
image 0x04e22e runtime 0x0045b5ee 032e0300     lw t3, 0(t1)
image 0x04e232 runtime 0x0045b5f2 23a0c201     sw t3, 0(t0)
image 0x04e236 runtime 0x0045b5f6 9102         c.addi t0, 4
image 0x04e238 runtime 0x0045b5f8 1103         c.addi t1, 4
image 0x04e23a runtime 0x0045b5fa e34a73fe     blt t1, t2, -0xc
image 0x04e23e runtime 0x0045b5fe 9752c8ff     auipc t0, 0xffc85
image 0x04e242 runtime 0x0045b602 93822286     addi t0, t0, -0x79e
image 0x04e246 runtime 0x0045b606 17530400     auipc t1, 0x45
image 0x04e24a runtime 0x0045b60a 1303a32f     addi t1, t1, 0x2fa
image 0x04e24e runtime 0x0045b60e 9763baff     auipc t2, 0xffba6
image 0x04e252 runtime 0x0045b612 93832385     addi t2, t2, -0x7ae
image 0x04e256 runtime 0x0045b616 9a93         c.add t2, t1
image 0x04e258 runtime 0x0045b618 032e0300     lw t3, 0(t1)
image 0x04e25c runtime 0x0045b61c 23a0c201     sw t3, 0(t0)
image 0x04e260 runtime 0x0045b620 9102         c.addi t0, 4
image 0x04e262 runtime 0x0045b622 1103         c.addi t1, 4
image 0x04e264 runtime 0x0045b624 e34a73fe     blt t1, t2, -0xc
image 0x04e268 runtime 0x0045b628 edaa         c.j 0x1fa
image 0x04e26a runtime 0x0045b62a 638b050e     beqz a1, 0xf6
image 0x04e26e runtime 0x0045b62e 03a78124     lw a4, 0x248(gp)
