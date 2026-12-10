hcc_adapt_mem_free
56fc 49008010 beq $4, $0, 73 rs=4 rt=0 rd=0 br=22564 reloc=None
5700 00000000 sll $0, $0, 0 rs=0 rt=0 rd=0 br=None reloc=None
5704 b8ffbd27 addiu $29, $29, -72 rs=29 rt=29 rd=31 br=None reloc=None
5708 3c00b0af sw $16, 60($29) rs=29 rt=16 rd=0 br=None reloc=None
570c 4400bfaf sw $31, 68($29) rs=29 rt=31 rd=0 br=None reloc=None
5710 4000b1af sw $17, 64($29) rs=29 rt=17 rd=0 br=None reloc=None
5714 0c00828c lw $2, 12($4) rs=4 rt=2 rd=0 br=None reloc=None
5718 27004010 beq $2, $0, 39 rs=2 rt=0 rd=0 br=22456 reloc=None
571c 21808000 addu rs=4 rt=0 rd=16 br=None reloc=None
5720 01000324 addiu $3, $0, 1 rs=0 rt=3 rd=0 br=None reloc=None
5724 32004310 beq $2, $3, 50 rs=2 rt=3 rd=0 br=22512 reloc=None
5728 0000023c lui $2, 0x0 rs=0 rt=2 rd=0 br=None reloc={'section': '.rel.text', 'offset': 22312, 'type': 5, 'sym': 492, 'sym_name': 'strrchr'}
572c 0000043c lui $4, 0x0 rs=0 rt=4 rd=0 br=None reloc={'section': '.rel.text', 'offset': 22316, 'type': 5, 'sym': 205, 'sym_name': '$LC0'}
5730 00008424 addiu $4, $4, 0 rs=4 rt=4 rd=0 br=None reloc={'section': '.rel.text', 'offset': 22320, 'type': 6, 'sym': 205, 'sym_name': '$LC0'}
5734 00004224 addiu $2, $2, 0 rs=2 rt=2 rd=0 br=None reloc={'section': '.rel.text', 'offset': 22324, 'type': 6, 'sym': 492, 'sym_name': 'strrchr'}
5738 2188e003 addu rs=31 rt=0 rd=17 br=None reloc=None
573c 09f84000 jalr $2 rs=2 rt=0 rd=31 br=None reloc=None
5740 2f000524 addiu $5, $0, 47 rs=0 rt=5 rd=0 br=None reloc=None
5744 02004010 beq $2, $0, 2 rs=2 rt=0 rd=0 br=22352 reloc=None
5748 21200000 addu rs=0 rt=0 rd=4 br=None reloc=None
574c 01004424 addiu $4, $2, 1 rs=2 rt=4 rd=0 br=None reloc=None
5750 0c00058e lw $5, 12($16) rs=16 rt=5 rd=0 br=None reloc=None
5754 01000324 addiu $3, $0, 1 rs=0 rt=3 rd=0 br=None reloc=None
5758 1000a3af sw $3, 16($29) rs=29 rt=3 rd=0 br=None reloc=None
575c 1400a3af sw $3, 20($29) rs=29 rt=3 rd=0 br=None reloc=None
5760 0000033c lui $3, 0x0 rs=0 rt=3 rd=0 br=None reloc={'section': '.rel.text', 'offset': 22368, 'type': 5, 'sym': 206, 'sym_name': '$LC1'}
5764 00006324 addiu $3, $3, 0 rs=3 rt=3 rd=0 br=None reloc={'section': '.rel.text', 'offset': 22372, 'type': 6, 'sym': 206, 'sym_name': '$LC1'}
5768 1c00a5af sw $5, 28($29) rs=29 rt=5 rd=0 br=None reloc=None
576c 0000023c lui $2, 0x0 rs=0 rt=2 rd=0 br=None reloc={'section': '.rel.text', 'offset': 22380, 'type': 5, 'sym': 393, 'sym_name': 'oal_print_nlogs'}
5770 0000053c lui $5, 0x0 rs=0 rt=5 rd=0 br=None reloc={'section': '.rel.text', 'offset': 22384, 'type': 5, 'sym': 7, 'sym_name': ''}
5774 1800a3af sw $3, 24($29) rs=29 rt=3 rd=0 br=None reloc=None
5778 2000a0af sw $0, 32($29) rs=29 rt=0 rd=0 br=None reloc=None
577c 2400a0af sw $0, 36($29) rs=29 rt=0 rd=0 br=None reloc=None
5780 2800a0af sw $0, 40($29) rs=29 rt=0 rd=0 br=None reloc=None
5784 d002a524 addiu $5, $5, 720 rs=5 rt=5 rd=0 br=None reloc={'section': '.rel.text', 'offset': 22404, 'type': 6, 'sym': 7, 'sym_name': ''}
5788 5c010624 addiu $6, $0, 348 rs=0 rt=6 rd=0 br=None reloc=None
578c 00004224 addiu $2, $2, 0 rs=2 rt=2 rd=0 br=None reloc={'section': '.rel.text', 'offset': 22412, 'type': 6, 'sym': 393, 'sym_name': 'oal_print_nlogs'}
5790 09f84000 jalr $2 rs=2 rt=0 rd=31 br=None reloc=None
5794 21382002 addu rs=17 rt=0 rd=7 br=None reloc=None
5798 4400bf8f lw $31, 68($29) rs=29 rt=31 rd=0 br=None reloc=None
579c 4000b18f lw $17, 64($29) rs=29 rt=17 rd=0 br=None reloc=None
57a0 0000193c lui $25, 0x0 rs=0 rt=25 rd=0 br=None reloc={'section': '.rel.text', 'offset': 22432, 'type': 5, 'sym': 448, 'sym_name': 'kfree'}
57a4 21200002 addu rs=16 rt=0 rd=4 br=None reloc=None
57a8 3c00b08f lw $16, 60($29) rs=29 rt=16 rd=0 br=None reloc=None
57ac 00003927 addiu $25, $25, 0 rs=25 rt=25 rd=0 br=None reloc={'section': '.rel.text', 'offset': 22444, 'type': 6, 'sym': 448, 'sym_name': 'kfree'}
57b0 08002003 jr $25 rs=25 rt=0 rd=0 br=None reloc=None
57b4 4800bd27 addiu $29, $29, 72 rs=29 rt=29 rd=0 br=None reloc=None
57b8 0800848c lw $4, 8($4) rs=4 rt=4 rd=0 br=None reloc=None
57bc f6ff8010 beq $4, $0, -10 rs=4 rt=0 rd=31 br=22424 reloc=None
57c0 0000023c lui $2, 0x0 rs=0 rt=2 rd=0 br=None reloc={'section': '.rel.text', 'offset': 22464, 'type': 5, 'sym': 421, 'sym_name': 'consume_skb'}
57c4 00004224 addiu $2, $2, 0 rs=2 rt=2 rd=0 br=None reloc={'section': '.rel.text', 'offset': 22468, 'type': 6, 'sym': 421, 'sym_name': 'consume_skb'}
57c8 09f84000 jalr $2 rs=2 rt=0 rd=31 br=None reloc=None
57cc 00000000 sll $0, $0, 0 rs=0 rt=0 rd=0 br=None reloc=None
57d0 0000193c lui $25, 0x0 rs=0 rt=25 rd=0 br=None reloc={'section': '.rel.text', 'offset': 22480, 'type': 5, 'sym': 448, 'sym_name': 'kfree'}
57d4 00003927 addiu $25, $25, 0 rs=25 rt=25 rd=0 br=None reloc={'section': '.rel.text', 'offset': 22484, 'type': 6, 'sym': 448, 'sym_name': 'kfree'}
57d8 4400bf8f lw $31, 68($29) rs=29 rt=31 rd=0 br=None reloc=None
57dc 4000b18f lw $17, 64($29) rs=29 rt=17 rd=0 br=None reloc=None
57e0 21200002 addu rs=16 rt=0 rd=4 br=None reloc=None
57e4 3c00b08f lw $16, 60($29) rs=29 rt=16 rd=0 br=None reloc=None
57e8 08002003 jr $25 rs=25 rt=0 rd=0 br=None reloc=None
57ec 4800bd27 addiu $29, $29, 72 rs=29 rt=29 rd=0 br=None reloc=None
57f0 0000848c lw $4, 0($4) rs=4 rt=4 rd=0 br=None reloc=None
57f4 0000193c lui $25, 0x0 rs=0 rt=25 rd=0 br=None reloc={'section': '.rel.text', 'offset': 22516, 'type': 5, 'sym': 448, 'sym_name': 'kfree'}
57f8 f7ff8010 beq $4, $0, -9 rs=4 rt=0 rd=31 br=22488 reloc=None
57fc 00003927 addiu $25, $25, 0 rs=25 rt=25 rd=0 br=None reloc={'section': '.rel.text', 'offset': 22524, 'type': 6, 'sym': 448, 'sym_name': 'kfree'}
5800 09f82003 jalr $25 rs=25 rt=0 rd=31 br=None reloc=None
5804 3000b9af sw $25, 48($29) rs=29 rt=25 rd=0 br=None reloc=None
5808 3000b98f lw $25, 48($29) rs=29 rt=25 rd=0 br=None reloc=None
580c 4400bf8f lw $31, 68($29) rs=29 rt=31 rd=0 br=None reloc=None
5810 4000b18f lw $17, 64($29) rs=29 rt=17 rd=0 br=None reloc=None
5814 21200002 addu rs=16 rt=0 rd=4 br=None reloc=None
5818 3c00b08f lw $16, 60($29) rs=29 rt=16 rd=0 br=None reloc=None
581c 08002003 jr $25 rs=25 rt=0 rd=0 br=None reloc=None
5820 4800bd27 addiu $29, $29, 72 rs=29 rt=29 rd=0 br=None reloc=None
5824 0800e003 jr $31 rs=31 rt=0 rd=0 br=None reloc=None
5828 00000000 sll $0, $0, 0 rs=0 rt=0 rd=0 br=None reloc=None
hcc_structure_conversion
628c e0ffbd27 addiu $29, $29, -32 rs=29 rt=29 rd=31 br=None reloc=None
6290 1800b2af sw $18, 24($29) rs=29 rt=18 rd=0 br=None reloc=None
6294 1400b1af sw $17, 20($29) rs=29 rt=17 rd=0 br=None reloc=None
6298 1c00bfaf sw $31, 28($29) rs=29 rt=31 rd=0 br=None reloc=None
629c 1000b0af sw $16, 16($29) rs=29 rt=16 rd=0 br=None reloc=None
62a0 ff07023c lui $2, 0x7ff rs=0 rt=2 rd=0 br=None reloc=None
62a4 1400838f lw $3, 20($28) rs=28 rt=3 rd=0 br=None reloc=None
62a8 00ff4234 ori $2, $2, -256 rs=2 rt=2 rd=31 br=None reloc=None
62ac 24106200 and rs=3 rt=2 rd=2 br=None reloc=None
62b0 21908000 addu rs=4 rt=0 rd=18 br=None reloc=None
62b4 2e004014 bne $2, $0, 46 rs=2 rt=0 rd=0 br=25456 reloc=None
62b8 2188a000 addu rs=5 rt=0 rd=17 br=None reloc=None
62bc 00600440 opcode(0x10) rs=0 rt=4 rd=12 br=None reloc=None
62c0 d0000524 addiu $5, $0, 208 rs=0 rt=5 rd=0 br=None reloc=None
62c4 01008430 andi $4, $4, 1 rs=4 rt=4 rd=0 br=None reloc=None
62c8 20000324 addiu $3, $0, 32 rs=0 rt=3 rd=0 br=None reloc=None
62cc 0a286400 movz rs=3 rt=4 rd=5 br=None reloc=None
62d0 0000033c lui $3, 0x0 rs=0 rt=3 rd=0 br=None reloc={'section': '.rel.text', 'offset': 25296, 'type': 5, 'sym': 613, 'sym_name': 'kmalloc_caches'}
62d4 0000023c lui $2, 0x0 rs=0 rt=2 rd=0 br=None reloc={'section': '.rel.text', 'offset': 25300, 'type': 5, 'sym': 491, 'sym_name': 'kmem_cache_alloc'}
62d8 00004224 addiu $2, $2, 0 rs=2 rt=2 rd=0 br=None reloc={'section': '.rel.text', 'offset': 25304, 'type': 6, 'sym': 491, 'sym_name': 'kmem_cache_alloc'}
62dc 09f84000 jalr $2 rs=2 rt=0 rd=31 br=None reloc=None
62e0 1c00648c lw $4, 28($3) rs=3 rt=4 rd=0 br=None reloc={'section': '.rel.text', 'offset': 25312, 'type': 6, 'sym': 613, 'sym_name': 'kmalloc_caches'}
62e4 1b004010 beq $2, $0, 27 rs=2 rt=0 rd=0 br=25428 reloc=None
62e8 21804000 addu rs=2 rt=0 rd=16 br=None reloc=None
62ec 21204000 addu rs=2 rt=0 rd=4 br=None reloc=None
62f0 0000023c lui $2, 0x0 rs=0 rt=2 rd=0 br=None reloc={'section': '.rel.text', 'offset': 25328, 'type': 5, 'sym': 505, 'sym_name': 'memset_s'}
62f4 20000524 addiu $5, $0, 32 rs=0 rt=5 rd=0 br=None reloc=None
62f8 21300000 addu rs=0 rt=0 rd=6 br=None reloc=None
62fc 00004224 addiu $2, $2, 0 rs=2 rt=2 rd=0 br=None reloc={'section': '.rel.text', 'offset': 25340, 'type': 6, 'sym': 505, 'sym_name': 'memset_s'}
6300 09f84000 jalr $2 rs=2 rt=0 rd=31 br=None reloc=None
6304 20000724 addiu $7, $0, 32 rs=0 rt=7 rd=0 br=None reloc=None
6308 1b002016 bne $17, $0, 27 rs=17 rt=0 rd=0 br=25464 reloc=None
630c 01000224 addiu $2, $0, 1 rs=0 rt=2 rd=0 br=None reloc=None
6310 a400428e lw $2, 164($18) rs=18 rt=2 rd=0 br=None reloc=None
6314 000002ae sw $2, 0($16) rs=16 rt=2 rd=0 br=None reloc=None
6318 5000428e lw $2, 80($18) rs=18 rt=2 rd=0 br=None reloc=None
631c 080012ae sw $18, 8($16) rs=16 rt=18 rd=0 br=None reloc=None
6320 040002ae sw $2, 4($16) rs=16 rt=2 rd=0 br=None reloc=None
6324 0c0000ae sw $0, 12($16) rs=16 rt=0 rd=0 br=None reloc=None
6328 0000023c lui $2, 0x0 rs=0 rt=2 rd=0 br=None reloc={'section': '.rel.text', 'offset': 25384, 'type': 5, 'sym': 15, 'sym_name': ''}
632c 500043c0 opcode(0x30) rs=2 rt=3 rd=0 br=None reloc={'section': '.rel.text', 'offset': 25388, 'type': 6, 'sym': 15, 'sym_name': ''}
6330 01006424 addiu $4, $3, 1 rs=3 rt=4 rd=0 br=None reloc=None
6334 500044e0 opcode(0x38) rs=2 rt=4 rd=0 br=None reloc={'section': '.rel.text', 'offset': 25396, 'type': 6, 'sym': 15, 'sym_name': ''}
6338 fcff8010 beq $4, $0, -4 rs=4 rt=0 rd=31 br=25388 reloc=None
633c 00000000 sll $0, $0, 0 rs=0 rt=0 rd=0 br=None reloc=None
6340 01006224 addiu $2, $3, 1 rs=3 rt=2 rd=0 br=None reloc=None
6344 100002ae sw $2, 16($16) rs=16 rt=2 rd=0 br=None reloc=None
6348 0000023c lui $2, 0x0 rs=0 rt=2 rd=0 br=None reloc={'section': '.rel.text', 'offset': 25416, 'type': 5, 'sym': 2, 'sym_name': ''}
634c fc564224 addiu $2, $2, 22268 rs=2 rt=2 rd=10 br=None reloc={'section': '.rel.text', 'offset': 25420, 'type': 6, 'sym': 2, 'sym_name': ''}
6350 140002ae sw $2, 20($16) rs=16 rt=2 rd=0 br=None reloc=None
6354 1c00bf8f lw $31, 28($29) rs=29 rt=31 rd=0 br=None reloc=None
6358 21100002 addu rs=16 rt=0 rd=2 br=None reloc=None
635c 1800b28f lw $18, 24($29) rs=29 rt=18 rd=0 br=None reloc=None
6360 1400b18f lw $17, 20($29) rs=29 rt=17 rd=0 br=None reloc=None
6364 1000b08f lw $16, 16($29) rs=29 rt=16 rd=0 br=None reloc=None
6368 0800e003 jr $31 rs=31 rt=0 rd=0 br=None reloc=None
636c 2000bd27 addiu $29, $29, 32 rs=29 rt=29 rd=0 br=None reloc=None
6370 d7ff0010 beq $0, $0, -41 rs=0 rt=0 rd=31 br=25296 reloc=None
6374 20000524 addiu $5, $0, 32 rs=0 rt=5 rd=0 br=None reloc=None
6378 0c002212 beq $17, $2, 12 rs=17 rt=2 rd=0 br=25516 reloc=None
637c 0000023c lui $2, 0x0 rs=0 rt=2 rd=0 br=None reloc={'section': '.rel.text', 'offset': 25468, 'type': 5, 'sym': 448, 'sym_name': 'kfree'}
6380 00004224 addiu $2, $2, 0 rs=2 rt=2 rd=0 br=None reloc={'section': '.rel.text', 'offset': 25472, 'type': 6, 'sym': 448, 'sym_name': 'kfree'}
6384 09f84000 jalr $2 rs=2 rt=0 rd=31 br=None reloc=None
6388 21200002 addu rs=16 rt=0 rd=4 br=None reloc=None
638c 1c00bf8f lw $31, 28($29) rs=29 rt=31 rd=0 br=None reloc=None
6390 21800000 addu rs=0 rt=0 rd=16 br=None reloc=None
6394 21100002 addu rs=16 rt=0 rd=2 br=None reloc=None
6398 1800b28f lw $18, 24($29) rs=29 rt=18 rd=0 br=None reloc=None
639c 1400b18f lw $17, 20($29) rs=29 rt=17 rd=0 br=None reloc=None
63a0 1000b08f lw $16, 16($29) rs=29 rt=16 rd=0 br=None reloc=None
63a4 0800e003 jr $31 rs=31 rt=0 rd=0 br=None reloc=None
63a8 2000bd27 addiu $29, $29, 32 rs=29 rt=29 rd=0 br=None reloc=None
63ac 0000428e lw $2, 0($18) rs=18 rt=2 rd=0 br=None reloc=None
63b0 000002ae sw $2, 0($16) rs=16 rt=2 rd=0 br=None reloc=None
63b4 0400428e lw $2, 4($18) rs=18 rt=2 rd=0 br=None reloc=None
63b8 080000ae sw $0, 8($16) rs=16 rt=0 rd=0 br=None reloc=None
63bc 040002ae sw $2, 4($16) rs=16 rt=2 rd=0 br=None reloc=None
63c0 0c0011ae sw $17, 12($16) rs=16 rt=17 rd=0 br=None reloc=None
63c4 0000023c lui $2, 0x0 rs=0 rt=2 rd=0 br=None reloc={'section': '.rel.text', 'offset': 25540, 'type': 5, 'sym': 15, 'sym_name': ''}
63c8 500043c0 opcode(0x30) rs=2 rt=3 rd=0 br=None reloc={'section': '.rel.text', 'offset': 25544, 'type': 6, 'sym': 15, 'sym_name': ''}
63cc 01006424 addiu $4, $3, 1 rs=3 rt=4 rd=0 br=None reloc=None
63d0 500044e0 opcode(0x38) rs=2 rt=4 rd=0 br=None reloc={'section': '.rel.text', 'offset': 25552, 'type': 6, 'sym': 15, 'sym_name': ''}
63d4 daff8014 bne $4, $0, -38 rs=4 rt=0 rd=31 br=25408 reloc=None
63d8 00000000 sll $0, $0, 0 rs=0 rt=0 rd=0 br=None reloc=None
63dc faff0010 beq $0, $0, -6 rs=0 rt=0 rd=31 br=25544 reloc=None
63e0 00000000 sll $0, $0, 0 rs=0 rt=0 rd=0 br=None reloc=None
hcc_transfer_rx_data_handler
3630 0000248e lw $4, 0($17) rs=17 rt=4 rd=0 br=None reloc=None
3634 0000023c lui $2, 0x0 rs=0 rt=2 rd=0 br=None reloc={'section': '.rel.text', 'offset': 13876, 'type': 5, 'sym': 597, 'sym_name': 'oal_sdio_transfer_list'}
3638 00004224 addiu $2, $2, 0 rs=2 rt=2 rd=0 br=None reloc={'section': '.rel.text', 'offset': 13880, 'type': 6, 'sym': 597, 'sym_name': 'oal_sdio_transfer_list'}
363c 09f84000 jalr $2 rs=2 rt=0 rd=31 br=None reloc=None
3640 21300000 addu rs=0 rt=0 rd=6 br=None reloc=None
3644 f4004014 bne $2, $0, 244 rs=2 rt=0 rd=0 br=14872 reloc=None
3648 21a84000 addu rs=2 rt=0 rd=21 br=None reloc=None
364c 3800b08f lw $16, 56($29) rs=29 rt=16 rd=0 br=None reloc=None
3650 4100022e sltiu $2, $16, 65 rs=16 rt=2 rd=0 br=None reloc=None
3654 d5004010 beq $2, $0, 213 rs=2 rt=0 rd=0 br=14764 reloc=None
3658 0000043c lui $4, 0x0 rs=0 rt=4 rd=0 br=None reloc={'section': '.rel.text', 'offset': 13912, 'type': 5, 'sym': 140, 'sym_name': '$LC0'}
365c 8a001026 addiu $16, $16, 138 rs=16 rt=16 rd=0 br=None reloc=None
3660 80801000 sll $16, $16, 2 rs=0 rt=16 rd=16 br=None reloc=None
3664 21803002 addu rs=17 rt=16 rd=16 br=None reloc=None
3668 0000028e lw $2, 0($16) rs=16 rt=2 rd=0 br=None reloc=None
366c 0000133c lui $19, 0x0 rs=0 rt=19 rd=0 br=None reloc={'section': '.rel.text', 'offset': 13932, 'type': 5, 'sym': 600, 'sym_name': 'arch_local_irq_save'}
3670 01004224 addiu $2, $2, 1 rs=2 rt=2 rd=0 br=None reloc=None
3674 0000143c lui $20, 0x0 rs=0 rt=20 rd=0 br=None reloc={'section': '.rel.text', 'offset': 13940, 'type': 5, 'sym': 561, 'sym_name': 'arch_local_irq_restore'}
3678 fc002326 addiu $3, $17, 252 rs=17 rt=3 rd=0 br=None reloc=None
367c 000002ae sw $2, 0($16) rs=16 rt=2 rd=0 br=None reloc=None
3680 00007326 addiu $19, $19, 0 rs=19 rt=19 rd=0 br=None reloc={'section': '.rel.text', 'offset': 13952, 'type': 6, 'sym': 600, 'sym_name': 'arch_local_irq_save'}
3684 00009426 addiu $20, $20, 0 rs=20 rt=20 rd=0 br=None reloc={'section': '.rel.text', 'offset': 13956, 'type': 6, 'sym': 561, 'sym_name': 'arch_local_irq_restore'}
3688 0000163c lui $22, 0x0 rs=0 rt=22 rd=0 br=None reloc={'section': '.rel.text', 'offset': 13960, 'type': 5, 'sym': 2, 'sym_name': ''}
368c 4000a3af sw $3, 64($29) rs=29 rt=3 rd=0 br=None reloc=None
3690 09f86002 jalr $19 rs=19 rt=0 rd=31 br=None reloc=None
3694 00000000 sll $0, $0, 0 rs=0 rt=0 rd=0 br=None reloc=None
3698 1400838f lw $3, 20($28) rs=28 rt=3 rd=0 br=None reloc=None
369c 01006324 addiu $3, $3, 1 rs=3 rt=3 rd=0 br=None reloc=None
36a0 140083af sw $3, 20($28) rs=28 rt=3 rd=0 br=None reloc=None
36a4 3000a38f lw $3, 48($29) rs=29 rt=3 rd=0 br=None reloc=None
36a8 0c004312 beq $18, $3, 12 rs=18 rt=3 rd=0 br=14044 reloc=None
36ac 21800000 addu rs=0 rt=0 rd=16 br=None reloc=None
36b0 72006010 beq $3, $0, 114 rs=3 rt=0 rd=0 br=14460 reloc=None
36b4 3800a48f lw $4, 56($29) rs=29 rt=4 rd=0 br=None reloc=None
36b8 e8ff7024 addiu $16, $3, -24 rs=3 rt=16 rd=31 br=None reloc=None
36bc ffff8424 addiu $4, $4, -1 rs=4 rt=4 rd=31 br=None reloc=None
36c0 3800a4af sw $4, 56($29) rs=29 rt=4 rd=0 br=None reloc=None
36c4 0000658c lw $5, 0($3) rs=3 rt=5 rd=0 br=None reloc=None
36c8 0400648c lw $4, 4($3) rs=3 rt=4 rd=0 br=None reloc=None
36cc 000060ac sw $0, 0($3) rs=3 rt=0 rd=0 br=None reloc=None
36d0 040060ac sw $0, 4($3) rs=3 rt=0 rd=0 br=None reloc=None
36d4 0400a4ac sw $4, 4($5) rs=5 rt=4 rd=0 br=None reloc=None
36d8 000085ac sw $5, 0($4) rs=4 rt=5 rd=0 br=None reloc=None
36dc 09f88002 jalr $20 rs=20 rt=0 rd=31 br=None reloc=None
36e0 21204000 addu rs=2 rt=0 rd=4 br=None reloc=None
36e4 1400828f lw $2, 20($28) rs=28 rt=2 rd=0 br=None reloc=None
36e8 ffff4224 addiu $2, $2, -1 rs=2 rt=2 rd=31 br=None reloc=None
36ec 140082af sw $2, 20($28) rs=28 rt=2 rd=0 br=None reloc=None
36f0 0800828f lw $2, 8($28) rs=28 rt=2 rd=0 br=None reloc=None
36f4 04004230 andi $2, $2, 4 rs=2 rt=2 rd=0 br=None reloc=None
36f8 f9004014 bne $2, $0, 249 rs=2 rt=0 rd=0 br=15072 reloc=None
36fc 00000000 sll $0, $0, 0 rs=0 rt=0 rd=0 br=None reloc=None
3700 96000012 beq $16, $0, 150 rs=16 rt=0 rd=0 br=14684 reloc=None
3704 0000023c lui $2, 0x0 rs=0 rt=2 rd=0 br=None reloc={'section': '.rel.text', 'offset': 14084, 'type': 5, 'sym': 573, 'sym_name': 'hcc_rx_sched_transfer'}
3708 00001e8e lw $30, 0($16) rs=16 rt=30 rd=0 br=None reloc=None
370c 0000c293 lbu $2, 0($30) rs=30 rt=2 rd=0 br=None reloc=None
3710 02110200 srl $2, $2, 4 rs=0 rt=2 rd=2 br=None reloc=None
3714 07004230 andi $2, $2, 7 rs=2 rt=2 rd=0 br=None reloc=None
3718 03004228 slti $2, $2, 3 rs=2 rt=2 rd=0 br=None reloc=None
371c 59004010 beq $2, $0, 89 rs=2 rt=0 rd=0 br=14468 reloc=None
3720 01000424 addiu $4, $0, 1 rs=0 rt=4 rd=0 br=None reloc=None
3724 e5002292 lbu $2, 229($17) rs=17 rt=2 rd=0 br=None reloc=None
3728 49004414 bne $2, $4, 73 rs=2 rt=4 rd=0 br=14416 reloc=None
372c 21202002 addu rs=17 rt=0 rd=4 br=None reloc=None
3730 ec002296 lhu $2, 236($17) rs=17 rt=2 rd=0 br=None reloc=None
3734 0401238e lw $3, 260($17) rs=17 rt=3 rd=0 br=None reloc=None
3738 2b104300 sltu rs=2 rt=3 rd=2 br=None reloc=None
373c 45004010 beq $2, $0, 69 rs=2 rt=0 rd=0 br=14420 reloc=None
3740 541fc226 addiu $2, $22, 8020 rs=22 rt=2 rd=3 br=None reloc={'section': '.rel.text', 'offset': 14144, 'type': 6, 'sym': 2, 'sym_name': ''}
3744 09f86002 jalr $19 rs=19 rt=0 rd=31 br=None reloc=None
3748 00000000 sll $0, $0, 0 rs=0 rt=0 rd=0 br=None reloc=None
374c 1400838f lw $3, 20($28) rs=28 rt=3 rd=0 br=None reloc=None
3750 01006324 addiu $3, $3, 1 rs=3 rt=3 rd=0 br=None reloc=None
3754 140083af sw $3, 20($28) rs=28 rt=3 rd=0 br=None reloc=None
3758 fc00238e lw $3, 252($17) rs=17 rt=3 rd=0 br=None reloc=None
375c 4000a48f lw $4, 64($29) rs=29 rt=4 rd=0 br=None reloc=None
3760 0d006410 beq $3, $4, 13 rs=3 rt=4 rd=0 br=14232 reloc=None
3764 21f00000 addu rs=0 rt=0 rd=30 br=None reloc=None
3768 0b006010 beq $3, $0, 11 rs=3 rt=0 rd=0 br=14232 reloc=None
376c 00000000 sll $0, $0, 0 rs=0 rt=0 rd=0 br=None reloc=None
3770 0401248e lw $4, 260($17) rs=17 rt=4 rd=0 br=None reloc=None
3774 e8ff7e24 addiu $30, $3, -24 rs=3 rt=30 rd=31 br=None reloc=None
3778 ffff8424 addiu $4, $4, -1 rs=4 rt=4 rd=31 br=None reloc=None
377c 040124ae sw $4, 260($17) rs=17 rt=4 rd=0 br=None reloc=None
3780 0000668c lw $6, 0($3) rs=3 rt=6 rd=0 br=None reloc=None
3784 0400648c lw $4, 4($3) rs=3 rt=4 rd=0 br=None reloc=None
3788 000060ac sw $0, 0($3) rs=3 rt=0 rd=0 br=None reloc=None
378c 040060ac sw $0, 4($3) rs=3 rt=0 rd=0 br=None reloc=None
3790 0400c4ac sw $4, 4($6) rs=6 rt=4 rd=0 br=None reloc=None
3794 000086ac sw $6, 0($4) rs=4 rt=6 rd=0 br=None reloc=None
3798 09f88002 jalr $20 rs=20 rt=0 rd=31 br=None reloc=None
379c 21204000 addu rs=2 rt=0 rd=4 br=None reloc=None
37a0 1400828f lw $2, 20($28) rs=28 rt=2 rd=0 br=None reloc=None
37a4 ffff4224 addiu $2, $2, -1 rs=2 rt=2 rd=31 br=None reloc=None
37a8 140082af sw $2, 20($28) rs=28 rt=2 rd=0 br=None reloc=None
37ac 0800828f lw $2, 8($28) rs=28 rt=2 rd=0 br=None reloc=None
37b0 04004230 andi $2, $2, 4 rs=2 rt=2 rd=0 br=None reloc=None
37b4 d4004014 bne $2, $0, 212 rs=2 rt=0 rd=0 br=15112 reloc=None
37b8 0000033c lui $3, 0x0 rs=0 rt=3 rd=0 br=None reloc={'section': '.rel.text', 'offset': 14264, 'type': 5, 'sym': 509, 'sym_name': 'preempt_schedule'}
37bc 0700c013 beq $30, $0, 7 rs=30 rt=0 rd=0 br=14300 reloc=None
37c0 00000000 sll $0, $0, 0 rs=0 rt=0 rd=0 br=None reloc=None
37c4 f800228e lw $2, 248($17) rs=17 rt=2 rd=0 br=None reloc=None
37c8 01004224 addiu $2, $2, 1 rs=2 rt=2 rd=0 br=None reloc=None
37cc f80022ae sw $2, 248($17) rs=17 rt=2 rd=0 br=None reloc=None
37d0 1400c28f lw $2, 20($30) rs=30 rt=2 rd=0 br=None reloc=None
37d4 09f84000 jalr $2 rs=2 rt=0 rd=31 br=None reloc=None
37d8 2120c003 addu rs=30 rt=0 rd=4 br=None reloc=None
37dc 09f86002 jalr $19 rs=19 rt=0 rd=31 br=None reloc=None
37e0 00000000 sll $0, $0, 0 rs=0 rt=0 rd=0 br=None reloc=None
37e4 1400838f lw $3, 20($28) rs=28 rt=3 rd=0 br=None reloc=None
37e8 01006324 addiu $3, $3, 1 rs=3 rt=3 rd=0 br=None reloc=None
37ec 140083af sw $3, 20($28) rs=28 rt=3 rd=0 br=None reloc=None
37f0 0001238e lw $3, 256($17) rs=17 rt=3 rd=0 br=None reloc=None
37f4 4000a48f lw $4, 64($29) rs=29 rt=4 rd=0 br=None reloc=None
37f8 18000526 addiu $5, $16, 24 rs=16 rt=5 rd=0 br=None reloc=None
37fc 000125ae sw $5, 256($17) rs=17 rt=5 rd=0 br=None reloc=None
3800 180004ae sw $4, 24($16) rs=16 rt=4 rd=0 br=None reloc=None
3804 1c0003ae sw $3, 28($16) rs=16 rt=3 rd=0 br=None reloc=None
3808 000065ac sw $5, 0($3) rs=3 rt=5 rd=0 br=None reloc=None
380c 0401238e lw $3, 260($17) rs=17 rt=3 rd=0 br=None reloc=None
3a18 0000133c lui $19, 0x0 rs=0 rt=19 rd=0 br=None reloc={'section': '.rel.text', 'offset': 14872, 'type': 5, 'sym': 600, 'sym_name': 'arch_local_irq_save'}
3a1c 0000143c lui $20, 0x0 rs=0 rt=20 rd=0 br=None reloc={'section': '.rel.text', 'offset': 14876, 'type': 5, 'sym': 561, 'sym_name': 'arch_local_irq_restore'}
3a20 00007326 addiu $19, $19, 0 rs=19 rt=19 rd=0 br=None reloc={'section': '.rel.text', 'offset': 14880, 'type': 6, 'sym': 600, 'sym_name': 'arch_local_irq_save'}
3a24 00009426 addiu $20, $20, 0 rs=20 rt=20 rd=0 br=None reloc={'section': '.rel.text', 'offset': 14884, 'type': 6, 'sym': 561, 'sym_name': 'arch_local_irq_restore'}
3a28 0000113c lui $17, 0x0 rs=0 rt=17 rd=0 br=None reloc={'section': '.rel.text', 'offset': 14888, 'type': 5, 'sym': 509, 'sym_name': 'preempt_schedule'}
3a2c 09f86002 jalr $19 rs=19 rt=0 rd=31 br=None reloc=None
3a30 00000000 sll $0, $0, 0 rs=0 rt=0 rd=0 br=None reloc=None
3a34 1400838f lw $3, 20($28) rs=28 rt=3 rd=0 br=None reloc=None
3a38 01006324 addiu $3, $3, 1 rs=3 rt=3 rd=0 br=None reloc=None
3a3c 140083af sw $3, 20($28) rs=28 rt=3 rd=0 br=None reloc=None
3a40 3000a38f lw $3, 48($29) rs=29 rt=3 rd=0 br=None reloc=None
3a44 0c004312 beq $18, $3, 12 rs=18 rt=3 rd=0 br=14968 reloc=None
3a48 21800000 addu rs=0 rt=0 rd=16 br=None reloc=None
3a4c 22006010 beq $3, $0, 34 rs=3 rt=0 rd=0 br=15064 reloc=None
3a50 3800a48f lw $4, 56($29) rs=29 rt=4 rd=0 br=None reloc=None
3a54 e8ff7024 addiu $16, $3, -24 rs=3 rt=16 rd=31 br=None reloc=None
3a58 ffff8424 addiu $4, $4, -1 rs=4 rt=4 rd=31 br=None reloc=None
3a5c 3800a4af sw $4, 56($29) rs=29 rt=4 rd=0 br=None reloc=None
3a60 0000658c lw $5, 0($3) rs=3 rt=5 rd=0 br=None reloc=None
3a64 0400648c lw $4, 4($3) rs=3 rt=4 rd=0 br=None reloc=None
3a68 000060ac sw $0, 0($3) rs=3 rt=0 rd=0 br=None reloc=None
3a6c 040060ac sw $0, 4($3) rs=3 rt=0 rd=0 br=None reloc=None
3a70 0400a4ac sw $4, 4($5) rs=5 rt=4 rd=0 br=None reloc=None
3a74 000085ac sw $5, 0($4) rs=4 rt=5 rd=0 br=None reloc=None
3a78 09f88002 jalr $20 rs=20 rt=0 rd=31 br=None reloc=None
3a7c 21204000 addu rs=2 rt=0 rd=4 br=None reloc=None
3a80 1400828f lw $2, 20($28) rs=28 rt=2 rd=0 br=None reloc=None
3a84 ffff4224 addiu $2, $2, -1 rs=2 rt=2 rd=31 br=None reloc=None
3a88 140082af sw $2, 20($28) rs=28 rt=2 rd=0 br=None reloc=None
3a8c 0800828f lw $2, 8($28) rs=28 rt=2 rd=0 br=None reloc=None
3a90 04004230 andi $2, $2, 4 rs=2 rt=2 rd=0 br=None reloc=None
3a94 18004014 bne $2, $0, 24 rs=2 rt=0 rd=0 br=15096 reloc=None
3a98 00002226 addiu $2, $17, 0 rs=17 rt=2 rd=0 br=None reloc={'section': '.rel.text', 'offset': 15000, 'type': 6, 'sym': 509, 'sym_name': 'preempt_schedule'}
3a9c 1f000012 beq $16, $0, 31 rs=16 rt=0 rd=0 br=15132 reloc=None
3aa0 0000043c lui $4, 0x0 rs=0 rt=4 rd=0 br=None reloc={'section': '.rel.text', 'offset': 15008, 'type': 5, 'sym': 140, 'sym_name': '$LC0'}
3aa4 1400028e lw $2, 20($16) rs=16 rt=2 rd=0 br=None reloc=None
3aa8 e0ff4010 beq $2, $0, -32 rs=2 rt=0 rd=31 br=14892 reloc=None
3aac 00000000 sll $0, $0, 0 rs=0 rt=0 rd=0 br=None reloc=None
3ab0 09f84000 jalr $2 rs=2 rt=0 rd=31 br=None reloc=None
3ab4 21200002 addu rs=16 rt=0 rd=4 br=None reloc=None
3ab8 09f86002 jalr $19 rs=19 rt=0 rd=31 br=None reloc=None
3abc 00000000 sll $0, $0, 0 rs=0 rt=0 rd=0 br=None reloc=None
3ac0 1400838f lw $3, 20($28) rs=28 rt=3 rd=0 br=None reloc=None
3ac4 01006324 addiu $3, $3, 1 rs=3 rt=3 rd=0 br=None reloc=None
3ac8 140083af sw $3, 20($28) rs=28 rt=3 rd=0 br=None reloc=None
3acc 3000a38f lw $3, 48($29) rs=29 rt=3 rd=0 br=None reloc=None
3ad0 deff4316 bne $18, $3, -34 rs=18 rt=3 rd=31 br=14924 reloc=None
3ad4 00000000 sll $0, $0, 0 rs=0 rt=0 rd=0 br=None reloc=None
3ad8 e7ff0010 beq $0, $0, -25 rs=0 rt=0 rd=31 br=14968 reloc=None
3adc 21800000 addu rs=0 rt=0 rd=16 br=None reloc=None
3ae0 0000043c lui $4, 0x0 rs=0 rt=4 rd=0 br=None reloc={'section': '.rel.text', 'offset': 15072, 'type': 5, 'sym': 509, 'sym_name': 'preempt_schedule'}
3ae4 00008224 addiu $2, $4, 0 rs=4 rt=2 rd=0 br=None reloc={'section': '.rel.text', 'offset': 15076, 'type': 6, 'sym': 509, 'sym_name': 'preempt_schedule'}
3ae8 09f84000 jalr $2 rs=2 rt=0 rd=31 br=None reloc=None
3aec 00000000 sll $0, $0, 0 rs=0 rt=0 rd=0 br=None reloc=None
3af0 03ff0010 beq $0, $0, -253 rs=0 rt=0 rd=31 br=14080 reloc=None
3af4 00000000 sll $0, $0, 0 rs=0 rt=0 rd=0 br=None reloc=None
3af8 09f84000 jalr $2 rs=2 rt=0 rd=31 br=None reloc=None
3afc 00000000 sll $0, $0, 0 rs=0 rt=0 rd=0 br=None reloc=None
3b00 e6ff0010 beq $0, $0, -26 rs=0 rt=0 rd=31 br=15004 reloc=None
3b04 00000000 sll $0, $0, 0 rs=0 rt=0 rd=0 br=None reloc=None
3b08 00006224 addiu $2, $3, 0 rs=3 rt=2 rd=0 br=None reloc={'section': '.rel.text', 'offset': 15112, 'type': 6, 'sym': 509, 'sym_name': 'preempt_schedule'}
3b0c 09f84000 jalr $2 rs=2 rt=0 rd=31 br=None reloc=None