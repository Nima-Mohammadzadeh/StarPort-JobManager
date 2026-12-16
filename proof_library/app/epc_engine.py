"""Logic-only EPC engine, V 1.0.0. Python 3.9+; standard library only.
GS1 TDS 2.3, sections 14.3–14.6; DoD Passive RFID Supplier Guide v15.
Identifiers are strings, serial numbers are strings or integers for numeric schemes.
"""
import re
import string
from urllib.parse import quote

__version__ = '1.0.0'
class EPCError(ValueError): pass

# header, logical bit length
SCHEMES = {'SGTIN-96': (0x30,96), 'SSCC-96': (0x31,96), 'USDOD-96': (0x2F,96),
           'GRAI-96': (0x33,96), 'GRAI-170': (0x37,170), 'GIAI-96': (0x34,96), 'GIAI-202': (0x38,202)}
HEADERS = {h:s for s,(h,_) in SCHEMES.items()}
CP_BITS = (40,37,34,30,27,24,20)
# GS1 AI encodable character set 82, ISO 646.
CHARSET = frozenset(string.ascii_letters + string.digits + '!"%&\'()*+,-./:;<=>?_')
URI_SAFE = frozenset(string.ascii_letters + string.digits + "!'()*+,-.:;=_")
DOD_RE = re.compile(r'[0-9A-HJ-NP-Z]{5,6}\Z')

def digits(value, length=None):
    if not isinstance(value,str) or not re.fullmatch(r'[0-9]+',value) or (length is not None and len(value)!=length):
        raise EPCError('Expected decimal string' + (f' of length {length}' if length is not None else ''))
    return value

def check_digit(body):
    return str((-sum(int(c)*(3 if i%2==0 else 1) for i,c in enumerate(reversed(digits(body)))))%10)

def validate_key(value,lengths):
    digits(value)
    if len(value) not in lengths or check_digit(value[:-1])!=value[-1]: raise EPCError('Invalid GS1 key length or check digit')
    return value

def gtin14(value): return validate_key(value,(8,12,13,14)).zfill(14)

def uint(value,width,name):
    if type(value) is int: v=value
    elif isinstance(value,str) and re.fullmatch(r'0|[1-9][0-9]*',value):
        if len(value)>len(str((1<<width)-1)): raise EPCError(f'{name} exceeds {width} bits')
        v=int(value)
    else: raise EPCError(f'{name} requires a nonnegative integer without leading zeroes')
    if not 0<=v<1<<width: raise EPCError(f'{name} exceeds {width} bits')
    return v

def ub(v,width): return format(v,f'0{width}b')
def partition(n):
    if type(n) is not int or not 6<=n<=12: raise EPCError('Assigned GS1 company prefix length must be 6–12')
    return 12-n

def scheme_name(s):
    s=str(s).upper()
    if s in ('USDOD','DOD-96','DOD'): s='USDOD-96'
    if s not in SCHEMES: raise EPCError('Unsupported or ambiguous scheme; specify exact variant')
    return s

def escape_component(s): return ''.join(c if c in URI_SAFE else f'%{ord(c):02X}' for c in s)
def text_bits(s,width,limit):
    if not isinstance(s,str) or not 1<=len(s)<=limit or any(c not in CHARSET for c in s):
        raise EPCError(f'Expected 1–{limit} permitted GS1 characters')
    return ''.join(ub(ord(c),7) for c in s).ljust(width,'0')

def read_text(bits,limit):
    out=[]
    for i in range(0,len(bits)//7*7,7):
        c=int(bits[i:i+7],2)
        if c==0:
            if '1' in bits[i:]: raise EPCError('Nonzero data after string terminator')
            break
        if chr(c) not in CHARSET: raise EPCError('Invalid GS1 character')
        out.append(chr(c))
    if '1' in bits[len(bits)//7*7:]: raise EPCError('Nonzero string remainder')
    s=''.join(out)
    if not 1<=len(s)<=limit: raise EPCError('Invalid string length')
    return s

def bits_to_hex(bits,word_pad=False):
    if not isinstance(bits,str) or not re.fullmatch(r'[01]+',bits): raise EPCError('Invalid binary')
    k=16 if word_pad else 4
    padded=bits+'0'*((-len(bits))%k)
    return format(int(padded,2),f'0{len(padded)//4}X')

def hex_to_bits(value):
    if not isinstance(value,str) or not re.fullmatch(r'[0-9A-Fa-f]+',value): raise EPCError('Invalid hexadecimal')
    return ''.join(ub(int(c,16),4) for c in value)

def padded_decimal(bits,n):
    v=int(bits,2)
    if v>=10**n: raise EPCError('Decimal field exceeds partition range')
    return str(v).zfill(n) if n else ''

def encode(scheme, identifier, *, filter_value, gcp_length=None, serial=None, capacity_bits=None, allow_reserved_filter=False):
    """Return a decoded dictionary plus HEX and bit representations.
    SGTIN: full GTIN + serial; SSCC: full SSCC; GRAI:
    specifically 14-digit AI 8003 base (0 + 12-digit body + check digit) + separate serial,
    or full AI 8003 value with serial appended. GIAI: full AI 8004 value. USDOD: CAGE/DODAAC + serial.
    """
    s=scheme_name(scheme); h,L=SCHEMES[s]; f=uint(filter_value,4 if s=='USDOD-96' else 3,'Filter')
    if capacity_bits is not None and (type(capacity_bits) is not int or capacity_bits<((L+15)//16)*16): raise EPCError('Insufficient EPC word capacity')
    if s=='USDOD-96':
        if gcp_length is not None: raise EPCError('USDOD does not use a GS1 prefix')
        if f>2 and not allow_reserved_filter: raise EPCError('USDOD filter is reserved; use 0, 1 or 2')
        if not isinstance(identifier,str) or not DOD_RE.fullmatch(identifier): raise EPCError('Expected 5-character CAGE or 6-character DODAAC (uppercase, no I or O)')
        bits=ub(h,8)+ub(f,4)+''.join(ub(ord(c),8) for c in identifier.rjust(6,' '))+ub(uint(serial,36,'Serial'),36)
    else:
        p=partition(gcp_length); n=gcp_length; cb=CP_BITS[p]
        if s=='SGTIN-96':
            key=gtin14(identifier); cp=key[1:1+n]; ref=key[0]+key[1+n:-1]; tail=ub(int(ref),44-cb)+ub(uint(serial,38,'Serial'),38)
        elif s=='SSCC-96':
            if serial is not None: raise EPCError('SSCC already includes serial reference')
            key=validate_key(identifier,(18,)); cp=key[1:1+n]; ref=key[0]+key[1+n:-1]; tail=ub(int(ref),58-cb)+'0'*24
        elif s.startswith('GRAI-'):
            if not isinstance(identifier,str) or len(identifier)<14 or identifier[0]!='0': raise EPCError('GRAI requires AI 8003 value beginning with zero, 14-digit base')
            key=validate_key(identifier[1:14],(13,)); cp=key[:n]; ref=key[n:-1]
            if len(identifier)>14:
                if serial is not None: raise EPCError('Serial provided twice')
                serial=identifier[14:]
            tail=ub(int(ref or '0'),44-cb)+(ub(uint(serial,38,'Serial'),38) if s=='GRAI-96' else text_bits(serial,112,16))
        else:
            if serial is not None: raise EPCError('GIAI already includes individual asset reference')
            if not isinstance(identifier,str) or len(identifier)<=n: raise EPCError('GIAI requires company prefix and asset reference')
            cp=digits(identifier[:n],n); ref=identifier[n:]
            if s=='GIAI-96':
                if len(ref)>25-n: raise EPCError('GIAI numeric reference exceeds partition digit limit')
                tail=ub(uint(ref,82-cb,'Asset reference'),82-cb)
            else: tail=text_bits(ref,188-cb,30-n)
        bits=ub(h,8)+ub(f,3)+ub(p,3)+ub(int(cp),cb)+tail
    return decode(bits,input_format='binary')

def decode(value, *, input_format='hex', scheme=None):
    """Accept logical bits, nibble-padded HEX, byte-padded or word-padded EPC. No PC/CRC."""
    if input_format=='hex': bits=hex_to_bits(value)
    elif input_format=='binary' and isinstance(value,str) and re.fullmatch(r'[01]+',value): bits=value
    else: raise EPCError('Expected hex or binary EPC')
    if len(bits)<8 or int(bits[:8],2) not in HEADERS: raise EPCError('Unknown or unsupported EPC header')
    s=HEADERS[int(bits[:8],2)]; h,L=SCHEMES[s]
    if scheme is not None and scheme_name(scheme)!=s: raise EPCError('Scheme mismatch')
    if len(bits) not in {L,((L+3)//4)*4,((L+7)//8)*8,((L+15)//16)*16} or '1' in bits[L:]: raise EPCError('Incorrect EPC length or nonzero padding')
    bits=bits[:L]; f=int(bits[8:12 if s=='USDOD-96' else 11],2); p=None; cp=None; n=None; ai={}; fields={}
    family=s.split('-')[0].lower()
    if s=='USDOD-96':
        code=''.join(chr(int(bits[i:i+8],2)) for i in range(12,60,8))
        if code.startswith(' '): code=code[1:]
        if not DOD_RE.fullmatch(code): raise EPCError('Malformed CAGE/DODAAC')
        serial=str(int(bits[60:],2)); components=[code,serial]; fields={'government_id':code,'cage':code if len(code)==5 else None,'dodaac':code if len(code)==6 else None,'serial':serial}
    else:
        p=int(bits[11:14],2)
        if p==7: raise EPCError('Reserved partition 7')
        n=12-p; cb=CP_BITS[p]; cp=padded_decimal(bits[14:14+cb],n); rest=bits[14+cb:]
        if s=='SGTIN-96':
            ref=padded_decimal(rest[:44-cb],13-n); serial=str(int(rest[44-cb:],2)); body=ref[0]+cp+ref[1:]; key=body+check_digit(body); ai={'01':key,'21':serial}; components=[cp,ref,serial]; fields={'gtin14':key,'upc':key[2:] if key.startswith('00') else None,'item_reference':ref,'serial':serial}
        elif s=='SSCC-96':
            if '1' in rest[-24:]: raise EPCError('SSCC reserved bits must be zero')
            ref=padded_decimal(rest[:-24],17-n); body=ref[0]+cp+ref[1:]; key=body+check_digit(body); ai={'00':key}; components=[cp,ref]; fields={'sscc':key,'extension_digit':ref[0],'serial_reference':ref[1:]}
        elif s.startswith('GRAI-'):
            ref=padded_decimal(rest[:44-cb],12-n); tail=rest[44-cb:]; serial=str(int(tail,2)) if s=='GRAI-96' else read_text(tail,16); body=cp+ref; base='0'+body+check_digit(body); key=base+serial; ai={'8003':key}; components=[cp,ref,escape_component(serial)]; fields={'grai':key,'grai_base':base,'asset_type':ref,'serial':serial}
        else:
            ref=str(int(rest,2)) if s=='GIAI-96' else read_text(rest,30-n)
            if s=='GIAI-96' and len(ref)>25-n: raise EPCError('GIAI numeric reference exceeds partition digit limit')
            key=cp+ref; ai={'8004':key}; components=[cp,escape_component(ref)]; fields={'giai':key,'asset_reference':ref}
    body='.'.join(components); word_hex=bits_to_hex(bits,True)
    return {'scheme':s,'hex':bits_to_hex(bits),'byte_hex':bits_to_hex(bits).ljust(((L+7)//8)*2,'0'),'word_hex':word_hex,'binary':bits,'bit_length':L,'word_length':len(word_hex)//4,'header':f'{h:02X}','filter':f,'partition':p,'company_prefix':cp,'gcp_length':n,'ai':ai,'element_string':''.join(f'({k}){v}' for k,v in ai.items()) or None,'pure_identity_uri':f'urn:epc:id:{family}:{body}','tag_uri':f'urn:epc:tag:{s.lower()}:{f}.{body}','digital_link':('https://id.gs1.org/'+ '/'.join(f'{k}/{quote(v,safe="")}' for k,v in ai.items())) if ai else None,'warnings':['USDOD filter reserved'] if s=='USDOD-96' and f>2 else [],**fields}

def scheme_catalog():
    return [{'scheme':s,'header':f'{h:02X}','bit_length':L,'word_capacity_bits':((L+15)//16)*16} for s,(h,L) in SCHEMES.items()]

def identity_key(epc):
    """Compare across numeric/alpha variants and filters; not a persistent registry."""
    return decode(epc)['pure_identity_uri']
