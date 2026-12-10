# Hi3861L submit/completion; code sha256 e3b68afd01d2a39d3fa059d3143a8650329584ac14b0b7ac1674880830d36ba7
# base 0x0040d3c0; runtime = base + image
# 0x48d5b2 serializer; 0x48d296 completion pump; 0x48ce78 free chain

# control_init range 0x00483246..0x004832f0
0x00483246  ef72e7df      jal t0, -0x88a02  ; -> 0x003fa844
0x0048324a  37d41100      lui s0, 0x11d
0x0048324e  8327047c      lw a5, 0x7c0(s0)
0x00483252  0111          c.addi sp, -0x20
0x00483254  ae84          c.mv s1, a1
0x00483256  8d45          c.li a1, 3
0x00483258  2a89          c.mv s2, a0
0x0048325a  3ece          c.swsp a5, 0x1c(sp)
0x0048325c  ef30a69c      jal -0x9ce36  ; -> 0x003e6426
0x00483260  0dc1          c.beqz a0, 0x22  ; -> 0x00483282
0x00483262  9f0510ff0000  l.li a1, 0x0000ff10
0x00483268  1f051c031004  l.li a0, 0x0410031c
0x0048326e  ef30d6fe      jal -0x9c014  ; -> 0x003e725a
0x00483272  0545          c.li a0, 1
0x00483274  7247          c.lwsp a4, 0x1c(sp)
0x00483276  8327047c      lw a5, 0x7c0(s0)
0x0048327a  630bf706      beq a4, a5, 0x76  ; -> 0x004832f0
0x0048327e  ef20b7f3      jal -0x8d0c6  ; -> 0x003f61b8
0x00483282  9d45          c.li a1, 7
0x00483284  2685          c.mv a0, s1
0x00483286  ef30c69d      jal -0x9ce24  ; -> 0x003e6462
0x0048328a  61fd          c.bnez a0, -0x28  ; -> 0x00483262
0x0048328c  a685          c.mv a1, s1
0x0048328e  4a85          c.mv a0, s2
0x00483290  eff05fe8      jal -0x17c  ; -> 0x00483114
0x00483294  01c9          c.beqz a0, 0x10  ; -> 0x004832a4
0x00483296  9f0510ff0000  l.li a1, 0x0000ff10
0x0048329c  1f0530031004  l.li a0, 0x04100330
0x004832a2  f1b7          c.j -0x34  ; -> 0x0048326e
0x004832a4  b7074002      lui a5, 0x2400
0x004832a8  3ec6          c.swsp a5, 0xc(sp)
0x004832aa  8967          c.lui a5, 2
0x004832ac  3ec8          c.swsp a5, 0x10(sp)
0x004832ae  b7071003      lui a5, 0x3100
0x004832b2  3eca          c.swsp a5, 0x14(sp)
0x004832b4  4c08          c.addi4spn a1, sp, 0x14
0x004832b6  b167          c.lui a5, 0xc
0x004832b8  6800          c.addi4spn a0, sp, 0xc
0x004832ba  3ecc          c.swsp a5, 0x18(sp)
0x004832bc  ef30468a      jal -0x9cf5c  ; -> 0x003e6360
0x004832c0  01c9          c.beqz a0, 0x10  ; -> 0x004832d0
0x004832c2  9f0510ff0000  l.li a1, 0x0000ff10
0x004832c8  1f0554031004  l.li a0, 0x04100354
0x004832ce  45b7          c.j -0x60  ; -> 0x0048326e
0x004832d0  ef30b687      jal -0x9c786  ; -> 0x003e6b4a
0x004832d4  01c9          c.beqz a0, 0x10  ; -> 0x004832e4
0x004832d6  9f0510ff0000  l.li a1, 0x0000ff10
0x004832dc  1f0568031004  l.li a0, 0x04100368
0x004832e2  71b7          c.j -0x74  ; -> 0x0048326e
0x004832e4  9f073c013440  l.li a5, 0x4034013c
0x004832ea  5547          c.li a4, 0x15
0x004832ec  98c3          c.sw a4, 0(a5)
0x004832ee  59b7          c.j -0x7a  ; -> 0x00483274

# submit range 0x00490e20..0x00490eac
0x00490e20  49c1          c.beqz a0, 0x82  ; -> 0x00490ea2
0x00490e22  ef9236a2      jal t0, -0x965de  ; -> 0x003fa844
0x00490e26  6449          c.lw s1, 0x54(a0)
0x00490e28  13070004      addi a4, zero, 0x40
0x00490e2c  9f0780120080  l.li a5, 0x80001280
0x00490e32  63459704      blt a4, s1, 0x4a  ; -> 0x00490e7c
0x00490e36  2a86          c.mv a2, a0
0x00490e38  2a84          c.mv s0, a0
0x00490e3a  93068005      addi a3, zero, 0x58
0x00490e3e  93058005      addi a1, zero, 0x58
0x00490e42  1f05a0b51100  l.li a0, 0x0011b5a0
0x00490e48  efa0b69d      jal -0x95626  ; -> 0x003fb822
0x00490e4c  fd57          c.li a5, -1
0x00490e4e  1de5          c.bnez a0, 0x2e  ; -> 0x00490e7c
0x00490e50  1c44          c.lw a5, 8(s0)
0x00490e52  89c7          c.beqz a5, 0xa  ; -> 0x00490e5c
0x00490e54  1f0700b81100  l.li a4, 0x0011b800
0x00490e5a  1cdb          c.sw a5, 0x30(a4)
0x00490e5c  03070401      lb a4, 0x10(s0)
0x00490e60  8547          c.li a5, 1
0x00490e62  6317f700      bne a4, a5, 0xe  ; -> 0x00490e70
0x00490e66  5844          c.lw a4, 0xc(s0)
0x00490e68  9f073c013440  l.li a5, 0x4034013c
0x00490e6e  98c3          c.sw a4, 0(a5)
0x00490e70  03071405      lb a4, 0x51(s0)
0x00490e74  8547          c.li a5, 1
0x00490e76  6301f702      beq a4, a5, 0x22  ; -> 0x00490e98
0x00490e7a  8147          c.li a5, 0
0x00490e7c  3e85          c.mv a0, a5
0x00490e7e  6f90b69e      j -0x96616  ; -> 0x003fa868
0x00490e82  b306f400      add a3, s0, a5
0x00490e86  03a61601      lw a2, 0x11(a3)
0x00490e8a  b386e700      add a3, a5, a4
0x00490e8e  9107          c.addi a5, 4
0x00490e90  90c2          c.sw a2, 0(a3)
0x00490e92  e3d8f4fe      bge s1, a5, -0x10  ; -> 0x00490e82
0x00490e96  d5b7          c.j -0x1c  ; -> 0x00490e7a
0x00490e98  8147          c.li a5, 0
0x00490e9a  1f0740013440  l.li a4, 0x40340140
0x00490ea0  cdbf          c.j -0xe  ; -> 0x00490e92
0x00490ea2  9f0780120080  l.li a5, 0x80001280
0x00490ea8  3e85          c.mv a0, a5
0x00490eaa  8280          c.jr ra

# serializer range 0x0048d5b2..0x0048d650
0x0048d5b2  efd286a7      jal t0, -0x92d88  ; -> 0x003fa82a
0x0048d5b6  37d91100      lui s2, 0x11d
0x0048d5ba  8327097c      lw a5, 0x7c0(s2)
0x0048d5be  4111          c.addi sp, -0x10
0x0048d5c0  1f0400bd0e00  l.li s0, 0x000ebd00
0x0048d5c6  3ec6          c.swsp a5, 0xc(sp)
0x0048d5c8  1c40          c.lw a5, 0(s0)
0x0048d5ca  02c4          c.swsp zero, 8(sp)
0x0048d5cc  89eb          c.bnez a5, 0x12  ; -> 0x0048d5de
0x0048d5ce  0145          c.li a0, 0
0x0048d5d0  3247          c.lwsp a4, 0xc(sp)
0x0048d5d2  8327097c      lw a5, 0x7c0(s2)
0x0048d5d6  630af706      beq a4, a5, 0x74  ; -> 0x0048d64a
0x0048d5da  ef80f6bd      jal -0x97422  ; -> 0x003f61b8
0x0048d5de  5840          c.lw a4, 4(s0)
0x0048d5e0  9307f01f      addi a5, zero, 0x1ff
0x0048d5e4  2e8a          c.mv s4, a1
0x0048d5e6  63efe702      bltu a5, a4, 0x3e  ; -> 0x0048d624
0x0048d5ea  5c40          c.lw a5, 4(s0)
0x0048d5ec  8d07          c.addi a5, 3
0x0048d5ee  f19b          c.andi a5, -4
0x0048d5f0  5840          c.lw a4, 4(s0)
0x0048d5f2  8144          c.li s1, 0
0x0048d5f4  63e5e700      bltu a5, a4, 0xa  ; -> 0x0048d5fe
0x0048d5f8  4440          c.lw s1, 4(s0)
0x0048d5fa  b3849740      sub s1, a5, s1
0x0048d5fe  8149          c.li s3, 0
0x0048d600  1c40          c.lw a5, 0(s0)
0x0048d602  63e7f902      bltu s3, a5, 0x2e  ; -> 0x0048d630
0x0048d606  89c8          c.beqz s1, 0x12  ; -> 0x0048d618
0x0048d608  2246          c.lwsp a2, 8(sp)
0x0048d60a  d285          c.mv a1, s4
0x0048d60c  2685          c.mv a0, s1
0x0048d60e  93071600      addi a5, a2, 1
0x0048d612  3ec4          c.swsp a5, 8(sp)
0x0048d614  ef5086d8      jal -0x9aa78  ; -> 0x003f2b9c
0x0048d618  a245          c.lwsp a1, 8(sp)
0x0048d61a  5285          c.mv a0, s4
0x0048d61c  ef50a6d6      jal -0x9aa96  ; -> 0x003f2b86
0x0048d620  2245          c.lwsp a0, 8(sp)
0x0048d622  7db7          c.j -0x52  ; -> 0x0048d5d0
0x0048d624  5c40          c.lw a5, 4(s0)
0x0048d626  9387f71f      addi a5, a5, 0x1ff
0x0048d62a  93f707e0      andi a5, a5, -0x200
0x0048d62e  c9b7          c.j -0x3e  ; -> 0x0048d5f0
0x0048d630  93973900      slli a5, s3, 3
0x0048d634  a297          c.add a5, s0
0x0048d636  d847          c.lw a4, 0xc(a5)
0x0048d638  59db          c.beqz a4, -0x6a  ; -> 0x0048d5ce
0x0048d63a  9047          c.lw a2, 8(a5)
0x0048d63c  d447          c.lw a3, 0xc(a5)
0x0048d63e  2c00          c.addi4spn a1, sp, 8
0x0048d640  5285          c.mv a0, s4
0x0048d642  eff0fff1      jal -0xe2  ; -> 0x0048d560
0x0048d646  8509          c.addi s3, 1
0x0048d648  65bf          c.j -0x48  ; -> 0x0048d600
0x0048d64a  4101          c.addi sp, 0x10
0x0048d64c  6fd026a1      j -0x92dee  ; -> 0x003fa85e

# serializer_entry range 0x0048d560..0x0048d5b2
0x0048d560  a1ca          c.beqz a3, 0x50  ; -> 0x0048d5b0
0x0048d562  efd286ac      jal t0, -0x92d38  ; -> 0x003fa82a
0x0048d566  3684          c.mv s0, a3
0x0048d568  9f07c0ba0e00  l.li a5, 0x000ebac0
0x0048d56e  b286          c.mv a3, a2
0x0048d570  ae84          c.mv s1, a1
0x0048d572  6306f402      beq s0, a5, 0x2c  ; -> 0x0048d59e
0x0048d576  2a8a          c.mv s4, a0
0x0048d578  2289          c.mv s2, s0
0x0048d57a  8149          c.li s3, 0
0x0048d57c  5c38          c.lbu a5, 21(s0)
0x0048d57e  63d7f902      bge s3, a5, 0x2e  ; -> 0x0048d5ac
0x0048d582  8c40          c.lw a1, 0(s1)
0x0048d584  5285          c.mv a0, s4
0x0048d586  8509          c.addi s3, 1
0x0048d588  93871500      addi a5, a1, 1
0x0048d58c  9cc0          c.sw a5, 0(s1)
0x0048d58e  83264900      lw a3, 4(s2)
0x0048d592  03260900      lw a2, 0(s2)
0x0048d596  2109          c.addi s2, 8
0x0048d598  ef5066dc      jal -0x9aa3a  ; -> 0x003f2b5e
0x0048d59c  c5b7          c.j -0x20  ; -> 0x0048d57c
0x0048d59e  8c41          c.lw a1, 0(a1)
0x0048d5a0  93871500      addi a5, a1, 1
0x0048d5a4  9cc0          c.sw a5, 0(s1)
0x0048d5a6  1040          c.lw a2, 0(s0)
0x0048d5a8  ef5066db      jal -0x9aa4a  ; -> 0x003f2b5e
0x0048d5ac  6fd026ab      j -0x92d4e  ; -> 0x003fa85e
0x0048d5b0  8280          c.jr ra

# pump range 0x0048d296..0x0048d31a
0x0048d296  efd246d9      jal t0, -0x92a6c  ; -> 0x003fa82a
0x0048d29a  b7d71100      lui a5, 0x11d
0x0048d29e  03a7077c      lw a4, 0x7c0(a5)
0x0048d2a2  4111          c.addi sp, -0x10
0x0048d2a4  1f0400bd0e00  l.li s0, 0x000ebd00
0x0048d2aa  3ac6          c.swsp a4, 0xc(sp)
0x0048d2ac  8144          c.li s1, 0
0x0048d2ae  be89          c.mv s3, a5
0x0048d2b0  228a          c.mv s4, s0
0x0048d2b2  9f0a50b20e00  l.li s5, 0x000eb250
0x0048d2b8  1c40          c.lw a5, 0(s0)
0x0048d2ba  63edf402      bltu s1, a5, 0x3a  ; -> 0x0048d2f4
0x0048d2be  23220400      sw zero, 4(s0)
0x0048d2c2  4800          c.addi4spn a0, sp, 4
0x0048d2c4  23200400      sw zero, 0(s0)
0x0048d2c8  ef5076d0      jal -0x9a2fa  ; -> 0x003f2fce
0x0048d2cc  4800          c.addi4spn a0, sp, 4
0x0048d2ce  a3020100      sb zero, 5(sp)
0x0048d2d2  ef50f6d2      jal -0x9a2d2  ; -> 0x003f3000
0x0048d2d6  9f07b0b20e00  l.li a5, 0x000eb2b0
0x0048d2dc  9c47          c.lw a5, 8(a5)
0x0048d2de  99c3          c.beqz a5, 6  ; -> 0x0048d2e4
0x0048d2e0  ef00305b      jal 0xdb2  ; -> 0x0048e092
0x0048d2e4  3247          c.lwsp a4, 0xc(sp)
0x0048d2e6  83a7097c      lw a5, 0x7c0(s3)
0x0048d2ea  0145          c.li a0, 0
0x0048d2ec  6304f702      beq a4, a5, 0x28  ; -> 0x0048d314
0x0048d2f0  ef8096ec      jal -0x97138  ; -> 0x003f61b8
0x0048d2f4  83a70a00      lw a5, 0(s5)
0x0048d2f8  13993400      slli s2, s1, 3
0x0048d2fc  99c7          c.beqz a5, 0xe  ; -> 0x0048d30a
0x0048d2fe  9c4b          c.lw a5, 0x10(a5)
0x0048d300  89c7          c.beqz a5, 0xa  ; -> 0x0048d30a
0x0048d302  33072401      add a4, s0, s2
0x0048d306  4847          c.lw a0, 0xc(a4)
0x0048d308  8297          c.jalr a5
0x0048d30a  5299          c.add s2, s4
0x0048d30c  23260900      sw zero, 0xc(s2)
0x0048d310  8504          c.addi s1, 1
0x0048d312  5db7          c.j -0x5a  ; -> 0x0048d2b8
0x0048d314  4101          c.addi sp, 0x10
0x0048d316  6fd086d4      j -0x92ab8  ; -> 0x003fa85e

# completion range 0x0048ce78..0x0048cec4
0x0048ce78  29c5          c.beqz a0, 0x4a  ; -> 0x0048cec2
0x0048ce7a  efd2b69c      jal t0, -0x92636  ; -> 0x003fa844
0x0048ce7e  5c29          c.lbu a5, 20(a0)
0x0048ce80  0547          c.li a4, 1
0x0048ce82  2a84          c.mv s0, a0
0x0048ce84  6386e702      beq a5, a4, 0x2c  ; -> 0x0048ceb0
0x0048ce88  85c3          c.beqz a5, 0x20  ; -> 0x0048cea8
0x0048ce8a  0947          c.li a4, 2
0x0048ce8c  638ae700      beq a5, a4, 0x14  ; -> 0x0048cea0
0x0048ce90  0d47          c.li a4, 3
0x0048ce92  6384e702      beq a5, a4, 0x28  ; -> 0x0048ceba
0x0048ce96  2285          c.mv a0, s0
0x0048ce98  ef00d060      jal 0xe0c  ; -> 0x0048dca4
0x0048ce9c  6fd0d69c      j -0x92634  ; -> 0x003fa868
0x0048cea0  0849          c.lw a0, 0x10(a0)
0x0048cea2  ef102054      jal 0x1542  ; -> 0x0048e3e4
0x0048cea6  c5bf          c.j -0x10  ; -> 0x0048ce96
0x0048cea8  0849          c.lw a0, 0x10(a0)
0x0048ceaa  eff09ffa      jal -0x58  ; -> 0x0048ce52
0x0048ceae  e5b7          c.j -0x18  ; -> 0x0048ce96
0x0048ceb0  0c49          c.lw a1, 0x10(a0)
0x0048ceb2  0145          c.li a0, 0
0x0048ceb4  ef8046c2      jal -0x97bdc  ; -> 0x003f52d8
0x0048ceb8  f9bf          c.j -0x22  ; -> 0x0048ce96
0x0048ceba  0849          c.lw a0, 0x10(a0)
0x0048cebc  ef608aef      jal -0x59908  ; -> 0x004335b4
0x0048cec0  d9bf          c.j -0x2a  ; -> 0x0048ce96
0x0048cec2  8280          c.jr ra

# free_node range 0x0048dca4..0x0048dcb8
0x0048dca4  efc216ba      jal t0, -0x93460  ; -> 0x003fa844
0x0048dca8  aa85          c.mv a1, a0
0x0048dcaa  1f05e0c70e00  l.li a0, 0x000ec7e0
0x0048dcb0  eff0afe6      jal -0x996  ; -> 0x0048d31a
0x0048dcb4  6fc056bb      j -0x9344c  ; -> 0x003fa868

# init1 range 0x0048dcb8..0x0048dde2
0x0048dcb8  efc2d6b8      jal t0, -0x93474  ; -> 0x003fa844
0x0048dcbc  37d91100      lui s2, 0x11d
0x0048dcc0  8327097c      lw a5, 0x7c0(s2)
0x0048dcc4  1f0450b20e00  l.li s0, 0x000eb250
0x0048dcca  0111          c.addi sp, -0x20
0x0048dccc  0cc0          c.sw a1, 0(s0)
0x0048dcce  93068010      addi a3, zero, 0x108
0x0048dcd2  0146          c.li a2, 0
0x0048dcd4  93058010      addi a1, zero, 0x108
0x0048dcd8  1f0500bd0e00  l.li a0, 0x000ebd00
0x0048dcde  3ece          c.swsp a5, 0x1c(sp)
0x0048dce0  efd016c0      jal -0x92400  ; -> 0x003fb8e0
0x0048dce4  93064021      addi a3, zero, 0x214
0x0048dce8  0146          c.li a2, 0
0x0048dcea  93054021      addi a1, zero, 0x214
0x0048dcee  1f05e4ba0e00  l.li a0, 0x000ebae4
0x0048dcf4  efd0d6be      jal -0x92414  ; -> 0x003fb8e0
0x0048dcf8  93060004      addi a3, zero, 0x40
0x0048dcfc  0146          c.li a2, 0
0x0048dcfe  93050004      addi a1, zero, 0x40
0x0048dd02  1f0564b20e00  l.li a0, 0x000eb264
0x0048dd08  efd096bd      jal -0x92428  ; -> 0x003fb8e0
0x0048dd0c  9f0458b20e00  l.li s1, 0x000eb258
0x0048dd12  a146          c.li a3, 8
0x0048dd14  0146          c.li a2, 0
0x0048dd16  a145          c.li a1, 8
0x0048dd18  2685          c.mv a0, s1
0x0048dd1a  efd076bc      jal -0x9243a  ; -> 0x003fb8e0
0x0048dd1e  9f07b2d14800  l.li a5, 0x0048d1b2
0x0048dd24  9cc0          c.sw a5, 0(s1)
0x0048dd26  9f07e0d14800  l.li a5, 0x0048d1e0
0x0048dd2c  dcc0          c.sw a5, 4(s1)
0x0048dd2e  9f0755b20e00  l.li a5, 0x000eb255
0x0048dd34  23800700      sb zero, 0(a5)
0x0048dd38  eff05fec      jal -0x13c  ; -> 0x0048dbfc
0x0048dd3c  9f07b0b20e00  l.li a5, 0x000eb2b0
0x0048dd42  dcc3          c.sw a5, 4(a5)
0x0048dd44  9cc3          c.sw a5, 0(a5)
0x0048dd46  23a40700      sw zero, 8(a5)
0x0048dd4a  9f07a4b20e00  l.li a5, 0x000eb2a4
0x0048dd50  dcc3          c.sw a5, 4(a5)
0x0048dd52  9cc3          c.sw a5, 0(a5)
0x0048dd54  23a40700      sw zero, 8(a5)
0x0048dd58  1c40          c.lw a5, 0(s0)
0x0048dd5a  81c7          c.beqz a5, 8  ; -> 0x0048dd62
0x0048dd5c  dc43          c.lw a5, 4(a5)
0x0048dd5e  91c3          c.beqz a5, 4  ; -> 0x0048dd62
0x0048dd60  8297          c.jalr a5
0x0048dd62  9f0796d24800  l.li a5, 0x0048d296
0x0048dd68  3ec2          c.swsp a5, 4(sp)
0x0048dd6a  9f07b2d54800  l.li a5, 0x0048d5b2
0x0048dd70  3ec0          c.swsp a5, 0(sp)
0x0048dd72  9f07e0d74800  l.li a5, 0x0048d7e0
0x0048dd78  3ec6          c.swsp a5, 0xc(sp)
0x0048dd7a  9f0746d94800  l.li a5, 0x0048d946
0x0048dd80  3ec8          c.swsp a5, 0x10(sp)
0x0048dd82  9f0796db4800  l.li a5, 0x0048db96
0x0048dd88  3eca          c.swsp a5, 0x14(sp)
0x0048dd8a  9f070cd24800  l.li a5, 0x0048d20c
0x0048dd90  3ec4          c.swsp a5, 8(sp)
0x0048dd92  0a85          c.mv a0, sp
0x0048dd94  9f071ed24800  l.li a5, 0x0048d21e
0x0048dd9a  3ecc          c.swsp a5, 0x18(sp)
0x0048dd9c  ef4036c4      jal -0x9b3be  ; -> 0x003f29de
0x0048dda0  ef40d6ed      jal -0x9b124  ; -> 0x003f2c7c
0x0048dda4  ef4076c1      jal -0x9b3ea  ; -> 0x003f29ba
0x0048dda8  75fd          c.bnez a0, -4  ; -> 0x0048dda4
0x0048ddaa  1f0568c64900  l.li a0, 0x0049c668
0x0048ddb0  efc0c6ef      jal -0x93904  ; -> 0x003fa4ac
0x0048ddb4  eff08fd9      jal -0xa68  ; -> 0x0048d34c
0x0048ddb8  1c40          c.lw a5, 0(s0)
0x0048ddba  81c7          c.beqz a5, 8  ; -> 0x0048ddc2
0x0048ddbc  9c43          c.lw a5, 0(a5)
0x0048ddbe  91c3          c.beqz a5, 4  ; -> 0x0048ddc2
0x0048ddc0  8297          c.jalr a5
0x0048ddc2  1f05f2d14800  l.li a0, 0x0048d1f2
0x0048ddc8  ef50e6a7      jal -0x9ad82  ; -> 0x003f3046
0x0048ddcc  7247          c.lwsp a4, 0x1c(sp)
0x0048ddce  8327097c      lw a5, 0x7c0(s2)
0x0048ddd2  0145          c.li a0, 0
0x0048ddd4  6304f700      beq a4, a5, 8  ; -> 0x0048dddc
0x0048ddd8  ef8006be      jal -0x97c20  ; -> 0x003f61b8
0x0048dddc  0561          c.addi16sp sp, 0x20
0x0048ddde  6fc0b6a8      j -0x93576  ; -> 0x003fa868

# init2 range 0x0048dde2..0x0048de64
0x0048dde2  efc236a6      jal t0, -0x9359e  ; -> 0x003fa844
0x0048dde6  37d41100      lui s0, 0x11d
0x0048ddea  8327047c      lw a5, 0x7c0(s0)
0x0048ddee  7971          c.addi16sp sp, -0x30
0x0048ddf0  0808          c.addi4spn a0, sp, 0x10
0x0048ddf2  3ed6          c.swsp a5, 0x2c(sp)
0x0048ddf4  9f0796d24800  l.li a5, 0x0048d296
0x0048ddfa  3eca          c.swsp a5, 0x14(sp)
0x0048ddfc  9f07b2d54800  l.li a5, 0x0048d5b2
0x0048de02  3ec8          c.swsp a5, 0x10(sp)
0x0048de04  9f07e0d74800  l.li a5, 0x0048d7e0
0x0048de0a  3ece          c.swsp a5, 0x1c(sp)
0x0048de0c  9f0746d94800  l.li a5, 0x0048d946
0x0048de12  3ed0          c.swsp a5, 0x20(sp)
0x0048de14  9f0796db4800  l.li a5, 0x0048db96
0x0048de1a  3ed2          c.swsp a5, 0x24(sp)
0x0048de1c  9f070cd24800  l.li a5, 0x0048d20c
0x0048de22  3ecc          c.swsp a5, 0x18(sp)
0x0048de24  9f071ed24800  l.li a5, 0x0048d21e
0x0048de2a  3ed4          c.swsp a5, 0x28(sp)
0x0048de2c  ef4036bb      jal -0x9b44e  ; -> 0x003f29de
0x0048de30  05e1          c.bnez a0, 0x20  ; -> 0x0048de50
0x0048de32  ef4016ec      jal -0x9b140  ; -> 0x003f2cf2
0x0048de36  ef4056b8      jal -0x9b47c  ; -> 0x003f29ba
0x0048de3a  19e9          c.bnez a0, 0x16  ; -> 0x0048de50
0x0048de3c  9f0750b20e00  l.li a5, 0x000eb250
0x0048de42  9c43          c.lw a5, 0(a5)
0x0048de44  91c7          c.beqz a5, 0xc  ; -> 0x0048de50
0x0048de46  9c4f          c.lw a5, 0x18(a5)
0x0048de48  81c7          c.beqz a5, 8  ; -> 0x0048de50
0x0048de4a  2ac6          c.swsp a0, 0xc(sp)
0x0048de4c  8297          c.jalr a5
0x0048de4e  3245          c.lwsp a0, 0xc(sp)
0x0048de50  3257          c.lwsp a4, 0x2c(sp)
0x0048de52  8327047c      lw a5, 0x7c0(s0)
0x0048de56  6304f700      beq a4, a5, 8  ; -> 0x0048de5e
0x0048de5a  ef80e6b5      jal -0x97ca2  ; -> 0x003f61b8
0x0048de5e  4561          c.addi16sp sp, 0x30
0x0048de60  6fc096a0      j -0x935f8  ; -> 0x003fa868
