"""WebSocket minimale, senza librerie esterne.

Il server serve gia' l'SSE a mano; il terminale ha bisogno di un canale
bidirezionale e il WebSocket e' la strada piu' corta. Qui c'e' solo il protocollo
(RFC 6455): la chiave di accettazione e i frame, codificati e decodificati a
mano. Niente socket, niente rete: le funzioni sono pure e testabili, e il filo
vero sta in `server.py`.

Un dettaglio che conta: il server non maschera i frame in uscita (come vuole
l'RFC), mentre il client — il browser — li maschera in entrata. Il decodificatore
gestisce entrambi i casi.
"""

from __future__ import annotations

import base64
import hashlib
import struct

GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"

OP_CONT = 0x0
OP_TEXT = 0x1
OP_BINARY = 0x2
OP_CLOSE = 0x8
OP_PING = 0x9
OP_PONG = 0xA


def accept_key(key: str) -> str:
    """La `Sec-WebSocket-Accept` che il server deve rispondere alla chiave data."""
    digest = hashlib.sha1((key.strip() + GUID).encode("ascii")).digest()
    return base64.b64encode(digest).decode("ascii")


def encode_frame(opcode: int, payload: bytes = b"", *, fin: bool = True) -> bytes:
    """Un frame dal server: mai mascherato, come prescrive l'RFC."""
    first = (0x80 if fin else 0x00) | (opcode & 0x0F)
    size = len(payload)
    if size < 126:
        header = bytes([first, size])
    elif size < 65536:
        header = bytes([first, 126]) + struct.pack(">H", size)
    else:
        header = bytes([first, 127]) + struct.pack(">Q", size)
    return header + payload


class FrameDecoder:
    """Accumula byte e restituisce i messaggi completi, uno alla volta.

    Gestisce mascheratura, frammentazione, ping/pong/close. `next()` restituisce
    una coppia `(opcode, payload)` oppure `None` se il buffer non contiene ancora
    un messaggio intero.
    """

    def __init__(self) -> None:
        self._buffer = bytearray()
        self._frag_opcode: int | None = None
        self._frag = bytearray()

    def feed(self, data: bytes) -> None:
        self._buffer += data

    def next(self) -> tuple[int, bytes] | None:
        while True:
            if self._frag_opcode is not None:
                frame = self._read_frame()
                if frame is None:
                    return None
                fin, opcode, payload = frame
                if opcode != OP_CONT:
                    # protocollo rotto: si ricomincia da capo
                    self._frag_opcode = None
                    self._frag = bytearray()
                    continue
                self._frag += payload
                if fin:
                    result = (self._frag_opcode, bytes(self._frag))
                    self._frag_opcode = None
                    self._frag = bytearray()
                    return result
                continue

            frame = self._read_frame()
            if frame is None:
                return None
            fin, opcode, payload = frame
            if opcode == OP_CONT:
                continue                # continuazione senza inizio: scartata
            if opcode == OP_PING:
                return (OP_PING, payload)
            if opcode == OP_CLOSE:
                return (opcode, payload)
            if opcode == OP_PONG:
                continue            # un pong non chiede niente a nessuno
            if opcode in (OP_TEXT, OP_BINARY):
                if fin:
                    return (opcode, payload)
                self._frag_opcode = opcode
                self._frag = bytearray(payload)
                continue
            # opcode sconosciuto: scartato

    def _read_frame(self) -> tuple[bool, int, bytes] | None:
        buf = self._buffer
        if len(buf) < 2:
            return None
        first, second = buf[0], buf[1]
        fin = bool(first & 0x80)
        opcode = first & 0x0F
        masked = bool(second & 0x80)
        length = second & 0x7F
        offset = 2
        if length == 126:
            if len(buf) < 4:
                return None
            length = struct.unpack(">H", buf[2:4])[0]
            offset = 4
        elif length == 127:
            if len(buf) < 10:
                return None
            length = struct.unpack(">Q", buf[2:10])[0]
            offset = 10
        mask = b""
        if masked:
            if len(buf) < offset + 4:
                return None
            mask = bytes(buf[offset:offset + 4])
            offset += 4
        if len(buf) < offset + length:
            return None
        payload = bytes(buf[offset:offset + length])
        del buf[:offset + length]
        if masked:
            payload = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
        return fin, opcode, payload
