# -*- coding: utf-8 -*-
"""SQLCipher 4 页面级加解密（微信 4.x 参数）。

参数固定为微信 4.1/4.2 的取值：
  AES-256-CBC, HMAC-SHA512, page 4096, reserve 80 (IV@4016, HMAC@4032)
  enc_key = PBKDF2-HMAC-SHA512(passphrase, salt, 256000, 32)
  mac_key = PBKDF2-HMAC-SHA512(enc_key, salt ^ 0x3a, 2, 32)

page 1 特例：文件前 16 字节是 salt，明文头 "SQLite format 3\\0" 正好占 0..16，
被 salt 顶掉、不参与加密。所以逐页解密得到的 page 1 前 16 字节是 salt，
必须回填魔数才能被 sqlite3 打开 —— 这是所有微信解密工具都在做的事。
"""
from __future__ import annotations

import hashlib
import hmac
import os
import struct

from Crypto.Cipher import AES

PAGE = 4096
ITERS = 256000
RESERVE = 80
IV_OFF = PAGE - RESERVE          # 4016
MAC_OFF = PAGE - 64              # 4032
MAGIC = b"SQLite format 3\x00"


def derive_key(passphrase: bytes, salt: bytes, iters: int = ITERS) -> bytes:
    return hashlib.pbkdf2_hmac("sha512", passphrase, salt, iters, 32)


def key_pair(secret: bytes, salt: bytes, iters: int = ITERS, raw: bool = False) -> tuple[bytes, bytes]:
    """返回 (enc_key, mac_key)。

    微信 4.x 的库是用 **32 字节 raw key** 开的（等价 `PRAGMA key = "x'<64hex>'"`），
    这时 enc_key 就是这把 key 本身，**不做 256000 次 PBKDF2**；
    mac_key 仍然要 PBKDF2(enc_key, salt^0x3a, 2)。
    老 3.x / 部分工具走的是 passphrase 模式（raw=False）。
    """
    if raw:
        if len(secret) != 32:
            raise ValueError("raw key 必须是 32 字节")
        enc_key = bytes(secret)
    else:
        enc_key = derive_key(secret, salt, iters)
    return enc_key, mac_key_of(enc_key, salt)


def mac_key_of(enc_key: bytes, salt: bytes) -> bytes:
    return hashlib.pbkdf2_hmac("sha512", enc_key, bytes(b ^ 0x3A for b in salt), 2, 32)


def page_hmac(mac_key: bytes, page: bytes, pgno: int) -> bytes:
    if pgno == 1:
        body = page[16:MAC_OFF]
    else:
        body = page[0:MAC_OFF]
    return hmac.new(mac_key, body + struct.pack("<I", pgno), hashlib.sha512).digest()


def decrypt_page(enc_key: bytes, mac_key: bytes, page: bytes, pgno: int) -> bytes:
    if page_hmac(mac_key, page, pgno) != page[MAC_OFF:MAC_OFF + 64]:
        raise ValueError(f"HMAC 校验失败 @ page {pgno}（密钥不对或参数不符）")
    iv = page[IV_OFF:IV_OFF + 16]
    plain = bytearray(PAGE)
    if pgno == 1:
        plain[0:16] = page[0:16]            # salt 占位，调用方决定是否回填魔数
        plain[16:IV_OFF] = AES.new(enc_key, AES.MODE_CBC, iv).decrypt(page[16:IV_OFF])
    else:
        # 只加密了 [0:4016]，尾部 80 字节是 reserve，明文里恒为空
        plain[0:IV_OFF] = AES.new(enc_key, AES.MODE_CBC, iv).decrypt(page[0:IV_OFF])
    return bytes(plain)


def encrypt_page(enc_key: bytes, mac_key: bytes, plain: bytes, pgno: int, salt: bytes) -> bytes:
    plain = plain.ljust(PAGE, b"\x00")[:PAGE]
    iv = os.urandom(16)
    out = bytearray(PAGE)
    if pgno == 1:
        out[0:16] = salt
        out[16:IV_OFF] = AES.new(enc_key, AES.MODE_CBC, iv).encrypt(plain[16:IV_OFF])
    else:
        out[0:IV_OFF] = AES.new(enc_key, AES.MODE_CBC, iv).encrypt(plain[0:IV_OFF])
    out[IV_OFF:IV_OFF + 16] = iv
    out[MAC_OFF:MAC_OFF + 64] = page_hmac(mac_key, bytes(out), pgno)
    return bytes(out)


def decrypt_db(src: str, dst: str, passphrase: bytes, iters: int = ITERS,
               restore_magic: bool = True, progress=None, raw: bool = False) -> dict:
    """把 SQLCipher 库逐页解密成可被 sqlite3 打开的明文库。"""
    with open(src, "rb") as f:
        data = f.read()
    if len(data) < PAGE or len(data) % PAGE:
        raise ValueError(f"文件长度 {len(data)} 不是 page 的整数倍")
    salt = data[0:16]
    enc_key, mk = key_pair(passphrase, salt, iters, raw)
    n = len(data) // PAGE
    out = bytearray()
    for i in range(n):
        pgno = i + 1
        page = data[i * PAGE:(i + 1) * PAGE]
        plain = decrypt_page(enc_key, mk, page, pgno)
        if pgno == 1 and restore_magic:
            plain = MAGIC + plain[16:]
        out += plain
        if progress and (i % 200 == 0 or i == n - 1):
            progress(pgno, n)
    with open(dst, "wb") as f:
        f.write(out)
    return {"pages": n, "salt": salt.hex(), "size": len(out)}


def probe(src: str, passphrase: bytes, iters: int = ITERS, raw: bool = False) -> bool:
    """只验证 page 1，用来批量筛密钥。raw=True 时按 32 字节 raw key 模式。"""
    with open(src, "rb") as f:
        page = f.read(PAGE)
    if len(page) < PAGE:
        return False
    salt = page[0:16]
    enc_key, mk = key_pair(passphrase, salt, iters, raw)
    if page_hmac(mk, page, 1) != page[MAC_OFF:MAC_OFF + 64]:
        return False
    plain = decrypt_page(enc_key, mk, page, 1)
    # 头部特征：page_size=4096，reserved 为 80（SQLCipher）或 0（个别工具导出后重加密的库）
    return plain[16:18] == b"\x10\x00" and plain[20] in (0, RESERVE)


def encrypt_db(src: str, dst: str, passphrase: bytes, iters: int = ITERS,
               raw: bool = False) -> dict:
    """把明文 sqlite 库加密回 SQLCipher（用于换密钥 / 重新加密导出）。"""
    with open(src, "rb") as f:
        data = f.read()
    if len(data) % PAGE:
        data = data.ljust((len(data) // PAGE + 1) * PAGE, b"\x00")
    salt = os.urandom(16)
    enc_key, mk = key_pair(passphrase, salt, iters, raw)
    n = len(data) // PAGE
    out = bytearray()
    for i in range(n):
        plain = data[i * PAGE:(i + 1) * PAGE]
        if i == 0:
            plain = MAGIC + plain[16:]   # 魔数位置让给 salt
            plain = bytearray(plain)
            plain[20] = RESERVE          # SQLCipher 会在头里声明预留字节数
            plain = bytes(plain)
        out += encrypt_page(enc_key, mk, plain, i + 1, salt)
    with open(dst, "wb") as f:
        f.write(out)
    return {"pages": n, "salt": salt.hex(), "size": len(out)}


def decrypt_wal(plain_path: str, wal_path: str, passphrase: bytes,
                iters: int = ITERS, raw: bool = False, salt: bytes | None = None) -> dict:
    """把 -wal 里的加密帧按页号覆盖回已解密的明文库。

    微信/FTS 写入先进 WAL，不处理它就只能看到旧数据 —— 实时监听必须过这一步。
    WAL 结构：32 字节头 + N×(24 字节帧头 + 一页数据)，帧头前 4 字节是页号。

    **salt 必须显式传入**：解密后的库里 page1 前 16 字节已经被回填成 `SQLite format 3\0`，
    拿它当 salt 会让所有帧的 HMAC 全部不通过（表现就是 frames>0 / applied=0）。
    """
    with open(plain_path, "rb") as f:
        plain = bytearray(f.read())
    with open(wal_path, "rb") as f:
        wal = f.read()
    if len(wal) < 32:
        return {"frames": 0, "applied": 0}
    page_size = struct.unpack_from(">I", wal, 8)[0]
    if page_size != PAGE:
        return {"frames": 0, "applied": 0, "error": f"WAL 页大小 {page_size} 与预期不符"}
    if salt is None:
        salt = bytes(plain[0:16])
        if salt == MAGIC:
            return {"frames": 0, "applied": 0,
                    "error": "缺少库级 salt（明文库头部已是魔数，需从加密原库取）"}
    hdr_salt = (struct.unpack_from(">I", wal, 16)[0], struct.unpack_from(">I", wal, 20)[0])
    enc_key, mk = key_pair(passphrase, salt, iters, raw)
    off = 32
    frames = applied = stale = 0
    while off + 24 + page_size <= len(wal):
        pgno = struct.unpack_from(">I", wal, off)[0]
        f_salt = (struct.unpack_from(">I", wal, off + 8)[0],
                  struct.unpack_from(">I", wal, off + 12)[0])
        body = wal[off + 24:off + 24 + page_size]
        frames += 1
        # SQLite 的基准：帧带的 salt 必须和 WAL 头一致；不一致就是旧一轮 WAL 的残留帧，
        # 重放它们会把新数据覆盖回旧版本（本机实测 VoiceInfo 185 行会被打回 29 行）。
        if f_salt != hdr_salt:
            stale += 1
            off += 24 + page_size
            continue
        try:
            plain_page = decrypt_page(enc_key, mk, body, pgno)
        except ValueError:
            off += 24 + page_size
            continue          # 校验失败的帧（比如半写入）直接跳过
        start = (pgno - 1) * PAGE
        if start + PAGE > len(plain):
            plain.extend(b"\x00" * (start + PAGE - len(plain)))
        if pgno == 1:
            plain_page = MAGIC + plain_page[16:]
        plain[start:start + PAGE] = plain_page
        applied += 1
        off += 24 + page_size
    with open(plain_path, "wb") as f:
        f.write(plain)
    return {"frames": frames, "applied": applied, "stale": stale}
