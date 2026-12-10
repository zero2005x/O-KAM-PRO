# Hi3861L dispatcher disassembly (static); code sha256 e3b68afd01d2a39d3fa059d3143a8650329584ac14b0b7ac1674880830d36ba7
# load base 0x0040d3c0; image->runtime add 0x40d3c0
# table RAM 0x000dfe90 <- flash 0x004a0930; entry 12 bytes
# function app_hi_channel_handler_cmd entry 0x0041c93e

0041c93e  efd2fded      jal t0, -0x22122
0041c942  1f0990fe0d00  l.li s2, 0x000dfe90    ; table base = RAM alias of flash 0x4a0930
0041c948  2a8a          c.mv s4, a0
0041c94a  2e8b          c.mv s6, a1
0041c94c  0144          c.li s0, 0
0041c94e  ca84          c.mv s1, s2
0041c950  930ae003      addi s5, zero, 0x3e    ; 62 entries
0041c954  03254900      lw a0, 4(s2)    ; name_ptr = entry+4
0041c958  efe07ddd      jal -0x2122a    ; name length helper (ROM)
0041c95c  83254900      lw a1, 4(s2)
0041c960  aa89          c.mv s3, a0
0041c962  2a86          c.mv a2, a0
0041c964  5285          c.mv a0, s4
0041c966  efe07dde      jal -0x2121a    ; bounded compare helper (ROM); zero = match
0041c96a  19c5          c.beqz a0, 0xe
0041c96c  0504          c.addi s0, 1
0041c96e  3109          c.addi s2, 0xc
0041c970  e31254ff      bne s0, s5, -0x1c    ; stride 12 loop
0041c974  1304d003      addi s0, zero, 0x3d
0041c978  b147          c.li a5, 0xc
0041c97a  b307f402      mul a5, s0, a5
0041c97e  a697          c.add a5, s1
0041c980  9c47          c.lw a5, 8(a5)    ; handler_ptr = entry+8
0041c982  b9e3          c.bnez a5, 0x46    ; null handler branch
0041c984  9305f002      addi a1, zero, 0x2f
0041c988  1f0520334900  l.li a0, 0x00493320
0041c98e  efe07de0      jal -0x211fa
0041c992  9f0720334900  l.li a5, 0x00493320
0041c998  01c9          c.beqz a0, 0x10
0041c99a  3e85          c.mv a0, a5
0041c99c  9305f002      addi a1, zero, 0x2f
0041c9a0  efe05ddf      jal -0x2120c
0041c9a4  93071500      addi a5, a0, 1
0041c9a8  5287          c.mv a4, s4
0041c9aa  9f0658314900  l.li a3, 0x00493158
0041c9b0  1306c062      addi a2, zero, 0x62c
0041c9b4  be85          c.mv a1, a5
0041c9b6  1f05dc364900  l.li a0, 0x004936dc
0041c9bc  efd01daf      jal -0x22510
0041c9c0  8149          c.li s3, 0
0041c9c2  4e85          c.mv a0, s3
0041c9c4  6fd01de9      j -0x22170
0041c9c8  b30b3b41      sub s7, s6, s3    ; args_len = input_len - name_len
0041c9cc  814a          c.li s5, 0
0041c9ce  63846901      beq s3, s6, 8
0041c9d2  b30a3a01      add s5, s4, s3    ; args_ptr = input + name_len
0041c9d6  9f07000d0e00  l.li a5, 0x000e0d00
0041c9dc  1145          c.li a0, 4
0041c9de  23a00700      sw zero, 0(a5)
0041c9e2  ef60d00f      jal 0x68fc
0041c9e6  0545          c.li a0, 1
0041c9e8  efe0fff0      jal -0x10f2
0041c9ec  b147          c.li a5, 0xc
0041c9ee  b307f402      mul a5, s0, a5
0041c9f2  a697          c.add a5, s1
0041c9f4  9823          c.lbu a4, 0(a5)
0041c9f6  9947          c.li a5, 6
0041c9f8  6315f700      bne a4, a5, 0xa
0041c9fc  0545          c.li a0, 1
0041c9fe  efe05fee      jal -0x111c
0041ca02  3149          c.li s2, 0xc
0041ca04  33092403      mul s2, s0, s2
0041ca08  5e86          c.mv a2, s7
0041ca0a  d685          c.mv a1, s5
0041ca0c  2699          c.add s2, s1
0041ca0e  83278900      lw a5, 8(s2)    ; handler load
0041ca12  03450900      lbu a0, 0(s2)    ; a0 = entry index byte
0041ca16  8297          c.jalr a5    ; indirect handler call
0041ca18  03470900      lbu a4, 0(s2)
0041ca1c  9947          c.li a5, 6
0041ca1e  aa89          c.mv s3, a0
0041ca20  e301f7fa      beq a4, a5, -0x5e
0041ca24  9305f002      addi a1, zero, 0x2f
0041ca28  1f0520334900  l.li a0, 0x00493320
0041ca2e  efe07dd6      jal -0x2129a
0041ca32  9f0820334900  l.li a7, 0x00493320
0041ca38  01c9          c.beqz a0, 0x10
0041ca3a  4685          c.mv a0, a7
0041ca3c  9305f002      addi a1, zero, 0x2f
0041ca40  efe05dd5      jal -0x212ac
0041ca44  93081500      addi a7, a0, 1
0041ca48  b147          c.li a5, 0xc
0041ca4a  3304f402      mul s0, s0, a5
0041ca4e  4e88          c.mv a6, s3
0041ca50  9f0658314900  l.li a3, 0x00493158
0041ca56  1306c063      addi a2, zero, 0x63c
0041ca5a  c685          c.mv a1, a7
0041ca5c  1f0508374900  l.li a0, 0x00493708
0041ca62  2694          c.add s0, s1
0041ca64  5c40          c.lw a5, 4(s0)
0041ca66  1820          c.lbu a4, 0(s0)
0041ca68  efd05da4      jal -0x225bc
0041ca6c  99bf          c.j -0xaa
