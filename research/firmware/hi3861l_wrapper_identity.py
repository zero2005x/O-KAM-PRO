"""Reviewed local host allocator / wrapper identity, ET_REL-only evidence.

Named code and section-symbol-plus-addend references are resolved separately.
This proves a successful mode0 constructor identity, not MCU-to-host delivery.
"""
import hashlib
import struct
import hi3861l_sdio_host_consumer as h

FUNCTION_SHA = {'hcc_structure_conversion': '6b17c87b81892f3dde5b54a91e7e34ae93768e1b15200fcad110273edfbd3344', 'hcc_adapt_alloc_unc_buf': '2b43ad96bd1c94b8d221a7838d15d50d8ebd80458ee94dbd5cf73e5e0d158d0d', 'hcc_alloc_unc_buf': '06aa414577f57df627e5f370a26383bdc52bb1426b380e815da20f6c0651cc3f', 'hcc_host_init': '1e53bca920f7363d2b0e614f354287a4abcfea720398d3347fe85cc36bc768d7', 'hcc_adapt_init': '17ddf92bf485e4a31ba25476a0a0be745e4bcaf3cd06b150ae6ec01957c915c9', 'oal_sdio_init': '7f020f3a39bdc596d31b11108c5cb0ab412bf95f7a11d6d9184b43e04a7ec307', 'oal_sdio_init_module': '984494cf2585837f5d5799424c0061d403130ef0fd86f9cf05d8128c52ce9742', 'oal_sdio_build_rx_list': '0a0c3d47521eb30481b8c9e4a1f6f7b706b898fbbe503b36c548af116d45176b'}
WORDS = {27016: '0000043c', 27032: '20018424', 16796: '21200002', 16800: '01000524', 16812: '1401c624', 17200: 'b00312ae', 18052: '0000023c', 18168: '000050ac', 49552: '2128c000', 48684: '21a8a000', 49052: '080014ae', 49056: '0c0015ae', 7420: '0000023c', 7424: '0000428c', 7436: 'b003428c', 7448: '1800598c', 7460: '08002003', 39064: '21280000', 39080: '0c00428e', 39084: '0400428c', 39088: '09f84000', 25592: '1a00a014', 25660: '21202002', 25668: '09f84000', 25672: '21280000', 25352: '1b002016', 25360: 'a400428e', 25364: '000002ae', 25368: '5000428e', 25372: '080012ae', 25376: '040002ae', 25380: '0c0000ae'}


def resolve_data32(obj, section_name, offset):
    sec = next(x for x in obj['sections'] if x['name'] == section_name)
    rels = [x for x in obj['relocs'] if x['section'] == '.rel'+section_name and x['offset'] == offset]
    if len(rels) != 1 or rels[0]['type'] != 2:
        raise ValueError('missing/ambiguous R_MIPS_32')
    r = rels[0]; sym = obj['symbols'][r['sym']]
    if not 0 < sym['shndx'] < len(obj['sections']): raise ValueError('undefined data relocation')
    addend = struct.unpack_from('<I',sec['data'],offset)[0]
    value = sym['value'] + addend
    destsec = obj['sections'][sym['shndx']]
    names = [s['name'] for s in obj['symbols'] if s['shndx'] == sym['shndx'] and s['value'] == value and s['size']]
    return dict(section=destsec['name'], offset=value, addend=addend,
                symbol_index=r['sym'], symbol=sym['name'], resolved_names=names)


def resolve_hi_lo(obj, hi_addr, lo_addr):
    hi = h.reloc_at(obj, hi_addr); lo = h.reloc_at(obj, lo_addr)
    if not hi or not lo or hi['type'] != 5 or lo['type'] != 6 or hi['sym'] != lo['sym']:
        raise ValueError('HI16/LO16 symbol pair mismatch')
    sym = obj['symbols'][hi['sym']]
    if not 0 < sym['shndx'] < len(obj['sections']): raise ValueError('undefined HI16/LO16 symbol')
    text = next(s['data'] for s in obj['sections'] if s['name'] == '.text')
    hw = struct.unpack_from('<I',text,hi_addr)[0]; lw = struct.unpack_from('<I',text,lo_addr)[0]
    addend = ((hw & 0xffff)<<16) + h.sext(lw & 0xffff,16)
    return dict(section=obj['sections'][sym['shndx']]['name'], offset=sym['value']+addend,
                symbol_index=hi['sym'], symbol=sym['name'], addend=addend)


def conversion_mode0(obj, data_pointer=0x130000, length=96):
    """Execute only loads/stores 0x6310..6324 after successful mode0 allocation."""
    f = h.function_slice(obj,'hcc_structure_conversion')
    regs = {0:0,16:0x110000,18:0x120000}
    mem = {regs[18]+0xa4:data_pointer,regs[18]+0x50:length}
    trace = []
    for addr in range(0x6310,0x6328,4):
        word = struct.unpack_from('<I',f['bytes'],addr-f['module_addr'])[0]
        i = h.decode(word,addr); base=regs[i['rs']]; ea=base+i['simm']
        if i['op'] == 0x23: regs[i['rt']] = mem[ea]
        elif i['op'] == 0x2b: mem[ea] = regs[i['rt']]
        else: raise ValueError('unmodeled conversion instruction')
        trace.append(dict(section_offset=hex(addr),word=hex(word),effective_address=hex(ea)))
    w=regs[16]
    if any(w+offset not in mem for offset in [0,4,8,12]):
        raise ValueError("constructor did not write required wrapper fields")
    return dict(header_pointer=mem[w],netbuf=mem[w+8],length=mem[w+4],mode=mem[w+12],
                original_data=data_pointer,identity=mem[w] == data_pointer,trace=trace)


def analyze(ko):
    obj=h.parse_elf32(ko)
    text=next(s['data'] for s in obj['sections'] if s['name']=='.text')
    fingerprints={n:hashlib.sha256(h.function_slice(obj,n)['bytes']).hexdigest()==v for n,v in FUNCTION_SHA.items()}
    words=[dict(section_offset=hex(a),expected=v,actual=text[a:a+4].hex(),matches=text[a:a+4].hex()==v) for a,v in WORDS.items()]
    data=[resolve_data32(obj,'.data',a) for a in [0x118,0x138]]
    refs={'bus_ops_arg':resolve_hi_lo(obj,0x40c0,0x41ac),
          'adapt_ops_arg':resolve_hi_lo(obj,0x6988,0x6998),
          'handler_global_load':resolve_hi_lo(obj,0x1cfc,0x1d00),
          'handler_global_store':resolve_hi_lo(obj,0x4684,0x46f8)}
    conv=conversion_mode0(obj)
    checks={'reviewed_functions':all(fingerprints.values()),'reviewed_words':all(x['matches'] for x in words),
            'bus_ops_allocator':data[0]['section']=='.text' and data[0]['offset']==0x1cfc,
            'adapt_ops_allocator':data[1]['section']=='.text' and data[1]['offset']==0x63e4,
            'init_bus_ops_data114':refs['bus_ops_arg']['section']=='.data' and refs['bus_ops_arg']['offset']==0x114,
            'init_adapt_ops_data120':refs['adapt_ops_arg']['section']=='.data' and refs['adapt_ops_arg']['offset']==0x120,
            'mode0_header_equals_data':conv['identity'] and conv['mode']==0,
            'global_load_store_same_symbol':refs['handler_global_load']['symbol_index']==refs['handler_global_store']['symbol_index'],
            'conversion_named_call':h.reloc_at(obj,0x6438)['sym_name']=='hcc_structure_conversion' and h.reloc_at(obj,0x6440)['sym_name']=='hcc_structure_conversion',
            'init_named_call':h.reloc_at(obj,0x4198)['sym_name']=='oal_sdio_init' and h.reloc_at(obj,0x41a4)['sym_name']=='oal_sdio_init'}
    return dict(schema='okam.hi3861l.wrapper_identity.v1',checks=checks,
                function_fingerprints=fingerprints,instruction_words=words,data_relocations=data,address_references=refs,
                mode0_constructor=conv,
                conclusion='local successful mode0 constructor writes wrapper[0]=skb.data; bus ops and adapt ops have local initialization paths',
                limitations=['successful allocation/init and unchanged callback tables required',
                             'mode1 branch is different and excluded','no proof that host data pointer is MCU numeric H',
                             'transport byte correspondence, ROM copy/ADMA and runtime remain conditional'])
