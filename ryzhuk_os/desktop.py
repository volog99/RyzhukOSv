"""Vedere lo schermo e muovere mouse e tastiera.

I tre poteri del pannello — `schermo`, `mouse`, `tastiera` — restano spenti finche'
l'operatore non li accende, e ogni azione passa dal `Gate` come tutte le altre.
Qui c'e' solo la meccanica: catturare lo schermo in PNG senza Pillow, mandare
eventi di input con `SendInput`, e tradurre il testo di un agente in una lista
di azioni da eseguire con lo stesso stile di `tools`.

La cattura usa `ctypes` su `user32`/`gdi32`; se quella strada non funziona
riprova con PowerShell e `System.Drawing`. Su una macchina che non e' Windows
non c'e' niente da fare, e lo diciamo alzando `DesktopError`.

Il movimento assoluto del mouse passa per `MOUSEEVENTF_ABSOLUTE` con coordinate
normalizzate a 0..65535 sullo schermo virtuale; il testo passa per
`KEYEVENTF_UNICODE` un carattere alla volta, cosi' le lettere accentate escono
davvero invece di diventare punti interrogativi.
"""

from __future__ import annotations

import base64
import ctypes
import json
import re
import struct
import sys
import time
import zlib

from . import gate as gates

FENCE = re.compile(r"```(?:desktop|computer)\s*\n(.*?)```", re.S)

MAX_ACTIONS = 4  # azioni eseguibili in una singola risposta
MAX_EDGE = 1400  # lato lungo massimo di una schermata, in pixel
TYPE_LIMIT = 2000  # caratteri massimi per una `type`
WAIT_LIMIT = 30.0  # secondi massimi per una `wait`
PAUSE = 0.06  # pausa dopo ogni azione, per far reagire l'interfaccia

# flag di SendInput
MOUSEEVENTF_MOVE = 0x0001
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_RIGHTDOWN = 0x0008
MOUSEEVENTF_RIGHTUP = 0x0010
MOUSEEVENTF_MIDDLEDOWN = 0x0020
MOUSEEVENTF_MIDDLEUP = 0x0040
MOUSEEVENTF_WHEEL = 0x0800
MOUSEEVENTF_HWHEEL = 0x01000
MOUSEEVENTF_ABSOLUTE = 0x8000
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_UNICODE = 0x0004
WHEEL_DELTA = 120
SRCCOPY = 0x00CC0020
DIB_RGB_COLORS = 0
INPUT_MOUSE = 0
INPUT_KEYBOARD = 1

# metriche dello schermo virtuale di Windows
SM_XVIRTUALSCREEN = 76
SM_YVIRTUALSCREEN = 77
SM_CXVIRTUALSCREEN = 78
SM_CYVIRTUALSCREEN = 79

MODIFIERS = {
    "ctrl": 0x11,
    "control": 0x11,
    "shift": 0x10,
    "alt": 0x12,
    "win": 0x5B,
    "windows": 0x5B,
    "super": 0x5B,
    "cmd": 0x5B,
    "meta": 0x5B,
}

KEY_MAP = {
    "return": 0x0D,
    "enter": 0x0D,
    "tab": 0x09,
    "escape": 0x1B,
    "esc": 0x1B,
    "backspace": 0x08,
    "delete": 0x2E,
    "del": 0x2E,
    "space": 0x20,
    "home": 0x24,
    "end": 0x23,
    "pageup": 0x21,
    "pagedown": 0x22,
    "up": 0x26,
    "down": 0x28,
    "left": 0x25,
    "right": 0x27,
    "insert": 0x2D,
    "ins": 0x2D,
    "capslock": 0x14,
    "numlock": 0x90,
    "scrolllock": 0x91,
    "printscreen": 0x2C,
    "pause": 0x13,
    "appmenu": 0x5D,
    "apps": 0x5D,
}
for _index in range(1, 13):
    KEY_MAP["f%d" % _index] = 0x6F + _index  # F1..F12 -> 0x70..0x7B

KNOWN_ACTIONS = {
    "screenshot",
    "cursor_position",
    "mouse_move",
    "left_click",
    "right_click",
    "middle_click",
    "double_click",
    "left_click_drag",
    "scroll",
    "type",
    "key",
    "wait",
}


class DesktopError(RuntimeError):
    """Qualcosa che l'agente deve leggere e correggere, non un crash."""


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", ctypes.c_uint32),
        ("biWidth", ctypes.c_int32),
        ("biHeight", ctypes.c_int32),
        ("biPlanes", ctypes.c_uint16),
        ("biBitCount", ctypes.c_uint16),
        ("biCompression", ctypes.c_uint32),
        ("biSizeImage", ctypes.c_uint32),
        ("biXPelsPerMeter", ctypes.c_int32),
        ("biYPelsPerMeter", ctypes.c_int32),
        ("biClrUsed", ctypes.c_uint32),
        ("biClrImportant", ctypes.c_uint32),
    ]


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", ctypes.c_long),
        ("dy", ctypes.c_long),
        ("mouseData", ctypes.c_uint32),
        ("dwFlags", ctypes.c_uint32),
        ("time", ctypes.c_uint32),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", ctypes.c_uint16),
        ("wScan", ctypes.c_uint16),
        ("dwFlags", ctypes.c_uint32),
        ("time", ctypes.c_uint32),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class _INPUT_UNION(ctypes.Union):
    _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", ctypes.c_uint32), ("u", _INPUT_UNION)]


class POINT(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


_DPI_SET = False


def _chunk(tag: bytes, data: bytes) -> bytes:
    """Un blocco PNG: lunghezza + tipo + dati + CRC."""
    out = struct.pack(">I", len(data)) + tag + data
    out += struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
    return out


def _png(width: int, height: int, rgb: bytes) -> bytes:
    """Un PNG 8-bit RGB, scritto a mano: `struct` per le intestazioni, `zlib` per i dati."""
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    stride = width * 3
    raw = bytearray()
    for y in range(height):
        raw.append(0)  # filtro 0: la riga e' cosi' com'e'
        raw += rgb[y * stride : (y + 1) * stride]
    idat = zlib.compress(bytes(raw), 6)
    return (
        b"\x89PNG\r\n\x1a\n"
        + _chunk(b"IHDR", ihdr)
        + _chunk(b"IDAT", idat)
        + _chunk(b"IEND", b"")
    )


def _png_size(png: bytes) -> tuple[int, int]:
    """Larghezza e altezza lette dall'IHDR, senza decodificare l'immagine."""
    if len(png) >= 24 and png[:8] == b"\x89PNG\r\n\x1a\n":
        return struct.unpack(">I", png[16:20])[0], struct.unpack(">I", png[20:24])[0]
    return 0, 0


# ------------------------------------------------------------ windows: base


def _ensure_windows() -> None:
    """Il desktop si controlla solo su Windows, e solo con le coordinate giuste."""
    if not sys.platform.startswith("win"):
        raise DesktopError(
            "piattaforma non supportata: lo schermo e il mouse si controllano solo su Windows"
        )
    global _DPI_SET
    if not _DPI_SET:
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except Exception:
            try:
                ctypes.windll.user32.SetProcessDPIAware()
            except Exception:
                pass
        _DPI_SET = True


def _virtual_bounds() -> tuple[int, int, int, int]:
    """Origine e dimensioni dello schermo virtuale (tutti i monitor)."""
    _ensure_windows()
    if not sys.platform.startswith("win"):
        raise DesktopError(
            "piattaforma non supportata: lo schermo e il mouse si controllano solo su Windows"
        )
    user32 = ctypes.windll.user32
    x = user32.GetSystemMetrics(SM_XVIRTUALSCREEN)
    y = user32.GetSystemMetrics(SM_YVIRTUALSCREEN)
    w = user32.GetSystemMetrics(SM_CXVIRTUALSCREEN)
    h = user32.GetSystemMetrics(SM_CYVIRTUALSCREEN)
    return int(x), int(y), int(w), int(h)


def screen_size() -> tuple[int, int]:
    """La dimensione vera dello schermo virtuale, o (0, 0) se non e' leggibile."""
    if not sys.platform.startswith("win"):
        return (0, 0)
    try:
        _, _, w, h = _virtual_bounds()
        return (w, h) if w > 0 and h > 0 else (0, 0)
    except Exception:
        return (0, 0)


def _to_abs(x: int, y: int) -> tuple[int, int]:
    """Da pixel dello schermo a coordinate assolute 0..65535 per SendInput."""
    bx, by, bw, bh = _virtual_bounds()
    nx = int(round((x - bx) * 65535.0 / (bw - 1))) if bw > 1 else 0
    ny = int(round((y - by) * 65535.0 / (bh - 1))) if bh > 1 else 0
    return max(0, min(65535, nx)), max(0, min(65535, ny))


def _point(value) -> tuple[int, int] | None:
    """Una coppia (x, y) comunque sia arrivata: lista, tupla o stringa 'x,y'."""
    if isinstance(value, (list, tuple)) and len(value) == 2:
        try:
            return int(value[0]), int(value[1])
        except (TypeError, ValueError):
            return None
    if isinstance(value, str):
        parts = value.replace("(", "").replace(")", "").split(",")
        if len(parts) == 2:
            try:
                return int(parts[0]), int(parts[1])
            except ValueError:
                return None
    return None


def _point_required(value) -> tuple[int, int]:
    """Come `_point`, ma alza `DesktopError` invece di restituire None."""
    point = _point(value)
    if point is None:
        raise DesktopError("coordinate non valide: %r" % (value,))
    return point


# --------------------------------------------------------------- input


def _send(*inputs: INPUT) -> None:
    """Consegna gli eventi a SendInput e pretende che arrivino tutti."""
    if not inputs:
        return
    if not sys.platform.startswith("win"):
        raise DesktopError(
            "piattaforma non supportata: lo schermo e il mouse si controllano solo su Windows"
        )
    array = (INPUT * len(inputs))(*inputs)
    sent = ctypes.windll.user32.SendInput(len(inputs), array, ctypes.sizeof(INPUT))
    if sent != len(inputs):
        raise DesktopError(
            "SendInput ha consegnato %d eventi su %d" % (sent, len(inputs))
        )


def _mouse_input(dx: int, dy: int, flags: int, wheel: int = 0) -> INPUT:
    inp = INPUT()
    inp.type = INPUT_MOUSE
    inp.u.mi = MOUSEINPUT(dx, dy, wheel & 0xFFFFFFFF, flags, 0, 0)
    return inp


def _key_input(vk: int, scan: int, flags: int) -> INPUT:
    inp = INPUT()
    inp.type = INPUT_KEYBOARD
    inp.u.ki = KEYBDINPUT(vk, scan, flags, 0, 0)
    return inp


def _utf16(char: str) -> list[int]:
    code = ord(char)
    if code < 0x10000:
        return [code]
    code -= 0x10000
    return [0xD800 + (code >> 10), 0xDC00 + (code & 0x3FF)]


def _send_unicode(char: str) -> None:
    for code in _utf16(char):
        _send(_key_input(0, code, KEYEVENTF_UNICODE))
        _send(_key_input(0, code, KEYEVENTF_UNICODE | KEYEVENTF_KEYUP))


def _press_main(name: str, with_modifiers: bool) -> None:
    """Il tasto principale di una combinazione, premuto e rilasciato."""
    if len(name) == 1:
        if not with_modifiers:
            _send_unicode(name)
            return
        char = name
        if char.isascii() and char.isalpha():
            vk = ord(char.upper())
        elif char.isascii() and char.isdigit():
            vk = ord(char)
        else:
            _send_unicode(name)
            return
        _send(_key_input(vk, 0, 0))
        _send(_key_input(vk, 0, KEYEVENTF_KEYUP))
        return
    vk_code = KEY_MAP.get(name)
    if vk_code is None:
        raise DesktopError("tasto sconosciuto: «%s»" % name)
    _send(_key_input(vk_code, 0, 0))
    _send(_key_input(vk_code, 0, KEYEVENTF_KEYUP))


def _key(combo: str) -> None:
    parts = [p.strip().lower() for p in combo.split("+") if p.strip()]
    if not parts:
        raise DesktopError("key: nessun tasto indicato")
    modifiers, main = [], None
    for part in parts:
        if part in MODIFIERS:
            modifiers.append(MODIFIERS[part])
        else:
            main = part
    if main is None:
        raise DesktopError("key: manca il tasto principale")
    for vk in modifiers:
        _send(_key_input(vk, 0, 0))
    _press_main(main, bool(modifiers))
    for vk in reversed(modifiers):
        _send(_key_input(vk, 0, KEYEVENTF_KEYUP))
    time.sleep(PAUSE)


def _type_text(text: str) -> None:
    for char in text:
        _send_unicode(char)
    time.sleep(PAUSE)


def _mouse_move(x: int, y: int) -> None:
    nx, ny = _to_abs(x, y)
    _send(_mouse_input(nx, ny, MOUSEEVENTF_MOVE | MOUSEEVENTF_ABSOLUTE))
    time.sleep(PAUSE)


def _click(x: int, y: int, button: str) -> None:
    _mouse_move(x, y)
    down = {
        "left_click": MOUSEEVENTF_LEFTDOWN,
        "right_click": MOUSEEVENTF_RIGHTDOWN,
        "middle_click": MOUSEEVENTF_MIDDLEDOWN,
    }[button]
    up = {
        "left_click": MOUSEEVENTF_LEFTUP,
        "right_click": MOUSEEVENTF_RIGHTUP,
        "middle_click": MOUSEEVENTF_MIDDLEUP,
    }[button]
    _send(_mouse_input(0, 0, down))
    _send(_mouse_input(0, 0, up))
    time.sleep(PAUSE)


def _double_click(x: int, y: int) -> None:
    _mouse_move(x, y)
    for _ in range(2):
        _send(_mouse_input(0, 0, MOUSEEVENTF_LEFTDOWN))
        _send(_mouse_input(0, 0, MOUSEEVENTF_LEFTUP))
    time.sleep(PAUSE)


def _drag(start: tuple[int, int], end: tuple[int, int]) -> None:
    _mouse_move(start[0], start[1])
    _send(_mouse_input(0, 0, MOUSEEVENTF_LEFTDOWN))
    _mouse_move(end[0], end[1])
    _send(_mouse_input(0, 0, MOUSEEVENTF_LEFTUP))
    time.sleep(PAUSE)


def _scroll(x: int, y: int, direction: str, amount: int) -> None:
    _mouse_move(x, y)
    direction = (direction or "").lower()
    if direction == "up":
        flag, delta = MOUSEEVENTF_WHEEL, WHEEL_DELTA * amount
    elif direction == "down":
        flag, delta = MOUSEEVENTF_WHEEL, -WHEEL_DELTA * amount
    elif direction == "left":
        flag, delta = MOUSEEVENTF_HWHEEL, -WHEEL_DELTA * amount
    elif direction == "right":
        flag, delta = MOUSEEVENTF_HWHEEL, WHEEL_DELTA * amount
    else:
        raise DesktopError("scroll: direzione sconosciuta «%s»" % direction)
    _send(_mouse_input(0, 0, flag, wheel=delta))
    time.sleep(PAUSE)


def _wait(duration: float) -> None:
    time.sleep(duration)


def _cursor_position() -> tuple[int, int]:
    if not sys.platform.startswith("win"):
        raise DesktopError(
            "piattaforma non supportata: lo schermo e il mouse si controllano solo su Windows"
        )
    pt = POINT()
    ctypes.windll.user32.GetCursorPos(ctypes.byref(pt))
    return int(pt.x), int(pt.y)


# --------------------------------------------------------------- azioni


def act(action: str, **params) -> dict:
    """Esegue una singola azione su mouse o tastiera.

    Ritorna ``{"ok": True, "detail": "..."}`` oppure alza `DesktopError`.
    Le coordinate sono in pixel dello schermo vero, non dell'immagine scalata.
    """
    _ensure_windows()
    if action == "mouse_move":
        x, y = _point_required(params.get("coordinate"))
        _mouse_move(x, y)
        detail = "puntatore su (%d, %d)" % (x, y)
    elif action in ("left_click", "right_click", "middle_click"):
        x, y = _point_required(params.get("coordinate"))
        _click(x, y, action)
        detail = "%s su (%d, %d)" % (action.replace("_", " "), x, y)
    elif action == "double_click":
        x, y = _point_required(params.get("coordinate"))
        _double_click(x, y)
        detail = "doppio clic su (%d, %d)" % (x, y)
    elif action == "left_click_drag":
        start = _point_required(params.get("start"))
        end = _point_required(params.get("coordinate"))
        _drag(start, end)
        detail = "trascinato da %s a %s" % (start, end)
    elif action == "scroll":
        x, y = _point_required(params.get("coordinate"))
        amount = int(params.get("amount") or 0)
        direction = (params.get("direction") or "").lower()
        _scroll(x, y, direction, amount)
        detail = "scroll %s di %d su (%d, %d)" % (direction, amount, x, y)
    elif action == "type":
        text = str(params.get("text") or "")
        _type_text(text)
        detail = "digitati %d caratteri" % len(text)
    elif action == "key":
        combo = str(params.get("text") or "")
        _key(combo)
        detail = "tasto «%s»" % combo
    elif action == "wait":
        duration = float(params.get("duration") or 0)
        _wait(duration)
        detail = "attesi %.3gs" % duration
    elif action == "cursor_position":
        x, y = _cursor_position()
        return {"ok": True, "detail": "puntatore su (%d, %d)" % (x, y)}
    else:
        raise DesktopError("azione sconosciuta: «%s»" % action)
    return {"ok": True, "detail": detail}


# ------------------------------------------------------------ cattura


def _bgra_to_rgb(buf: bytes, width: int, height: int) -> bytes:
    """BGRA (come lo restituisce GetDIBits) in RGB per l'encoder PNG."""
    out = bytearray(width * height * 3)
    src = buf
    o, s = 0, 0
    for _ in range(width * height):
        out[o] = src[s + 2]
        out[o + 1] = src[s + 1]
        out[o + 2] = src[s]
        o += 3
        s += 4
    return bytes(out)


def _capture_win(region: tuple[int, int, int, int] | None, max_edge: int) -> dict:
    """Cattura con ctypes su user32/gdi32, riducendo il lato lungo a max_edge."""
    if not sys.platform.startswith("win"):
        raise DesktopError(
            "piattaforma non supportata: lo schermo e il mouse si controllano solo su Windows"
        )
    user32 = ctypes.windll.user32
    gdi32 = ctypes.windll.gdi32
    bx, by, bw, bh = _virtual_bounds()
    if region:
        rx, ry, rw, rh = region
        src_x, src_y, src_w, src_h = bx + rx, by + ry, rw, rh
    else:
        src_x, src_y, src_w, src_h = bx, by, bw, bh
    if src_w <= 0 or src_h <= 0:
        raise DesktopError("schermo non leggibile")
    scale = min(1.0, float(max_edge) / float(max(src_w, src_h)))
    tw = max(1, int(round(src_w * scale)))
    th = max(1, int(round(src_h * scale)))
    srcdc = user32.GetDC(None)
    memdc = gdi32.CreateCompatibleDC(srcdc)
    bmp = gdi32.CreateCompatibleBitmap(srcdc, tw, th)
    try:
        gdi32.SelectObject(memdc, bmp)
        gdi32.SetStretchBltMode(memdc, 4)  # HALFTONE: scalatura migliore
        if not gdi32.StretchBlt(
            memdc, 0, 0, tw, th, srcdc, src_x, src_y, src_w, src_h, SRCCOPY
        ):
            raise DesktopError("StretchBlt non e' riuscito")
        buf = ctypes.create_string_buffer(tw * th * 4)
        bmi = BITMAPINFOHEADER()
        bmi.biSize = ctypes.sizeof(BITMAPINFOHEADER)
        bmi.biWidth = tw
        bmi.biHeight = -th  # negativo: righe dall'alto in basso
        bmi.biPlanes = 1
        bmi.biBitCount = 32
        bmi.biCompression = 0
        if not gdi32.GetDIBits(
            memdc, bmp, 0, th, buf, ctypes.byref(bmi), DIB_RGB_COLORS
        ):
            raise DesktopError("GetDIBits non e' riuscito")
        rgb = _bgra_to_rgb(buf.raw, tw, th)
    finally:
        gdi32.DeleteObject(bmp)
        gdi32.DeleteDC(memdc)
        user32.ReleaseDC(None, srcdc)
    png = _png(tw, th, rgb)
    return {
        "png": png,
        "width": tw,
        "height": th,
        "scale": tw / src_w,
        "screen": (src_w, src_h),
    }


def _capture_powershell(max_edge: int) -> dict | None:
    """Ripiego senza ctypes: cattura e riduce con System.Drawing via PowerShell."""
    import os
    import subprocess
    import tempfile

    fd, path = tempfile.mkstemp(suffix=".png")
    os.close(fd)
    try:
        script = (
            "Add-Type -AssemblyName System.Drawing;"
            "Add-Type -AssemblyName System.Windows.Forms;"
            "$vs=[System.Windows.Forms.SystemInformation]::VirtualScreen;"
            "$src=New-Object System.Drawing.Bitmap($vs.Width,$vs.Height);"
            "$g=[System.Drawing.Graphics]::FromImage($src);"
            "$g.CopyFromScreen($vs.X,$vs.Y,0,0,$src.Size);"
            f"$scale=[Math]::Min(1.0,{float(max_edge)}/[Math]::Max($vs.Width,$vs.Height));"
            "$tw=[Math]::Max(1,[int][Math]::Round($vs.Width*$scale));"
            "$th=[Math]::Max(1,[int][Math]::Round($vs.Height*$scale));"
            "$dst=New-Object System.Drawing.Bitmap($tw,$th);"
            "$g2=[System.Drawing.Graphics]::FromImage($dst);"
            "$g2.InterpolationMode='HighQualityBicubic';"
            "$g2.DrawImage($src,0,0,$tw,$th);"
            f"$dst.Save('{path}',[System.Drawing.Imaging.ImageFormat]::Png);"
            "Write-Output ('' + $vs.Width + ' ' + $vs.Height + ' ' + $tw + ' ' + $th);"
        )
        done = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
            capture_output=True,
            timeout=60.0,
        )
        if done.returncode != 0 or not os.path.exists(path):
            return None
        with open(path, "rb") as handle:
            png = handle.read()
        parts = (done.stdout or b"").decode("utf-8", "replace").split()
        if len(parts) >= 4:
            sw, sh, tw, th = (int(v) for v in parts[:4])
        else:
            tw, th = _png_size(png)
            sw, sh = tw, th
        if sw <= 0 or sh <= 0:
            return None
        return {
            "png": png,
            "width": tw,
            "height": th,
            "scale": tw / sw,
            "screen": (sw, sh),
        }
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return None
    finally:
        try:
            os.remove(path)
        except OSError:
            pass


def screenshot(
    region: tuple[int, int, int, int] | None = None, max_edge: int = MAX_EDGE
) -> dict:
    """Cattura lo schermo (o un rettangolo) e lo restituisce come PNG.

    `region` e' ``(x, y, larghezza, altezza)`` in pixel dello schermo vero.
    L'immagine e' ridotta perche' il lato lungo non superi `max_edge`, e `scale`
    dice di quanto, cosi' chi riceve coordinate dal modello puo' riportarle allo
    schermo vero.
    """
    _ensure_windows()
    max_edge = int(max_edge or MAX_EDGE)
    if max_edge < 1:
        raise DesktopError("max_edge deve essere almeno 1")
    if region is not None:
        region = (int(region[0]), int(region[1]), int(region[2]), int(region[3]))
        if len(region) != 4 or region[2] <= 0 or region[3] <= 0:
            raise DesktopError("region deve essere (x, y, larghezza, altezza)")
    try:
        return _capture_win(region, max_edge)
    except DesktopError:
        raise
    except Exception as error:
        if region is not None:
            raise DesktopError("cattura non riuscita: %s" % error) from None
        fallback = _capture_powershell(max_edge)
        if fallback is None:
            raise DesktopError(
                "cattura dello schermo non riuscita: %s" % error
            ) from None
        return fallback


# ------------------------------------------------------------ controlli


def _check_point(value, sw: int, sh: int, label: str) -> tuple[bool, str]:
    point = _point(value)
    if point is None:
        return False, "%s deve essere una coppia (x, y)" % label
    x, y = point
    if sw > 0 and sh > 0 and (x < 0 or y < 0 or x >= sw or y >= sh):
        return False, "%s (%d, %d) fuori dallo schermo %dx%d" % (label, x, y, sw, sh)
    return True, ""


def _check_region(value, sw: int, sh: int) -> tuple[bool, str]:
    if not (isinstance(value, (list, tuple)) and len(value) == 4):
        return False, "region deve essere (x, y, larghezza, altezza)"
    try:
        x, y, w, h = (int(v) for v in value)
    except (TypeError, ValueError):
        return False, "region: valori non numerici"
    if w <= 0 or h <= 0:
        return False, "region: larghezza e altezza devono essere positive"
    if sw > 0 and sh > 0 and (x < 0 or y < 0 or x + w > sw or y + h > sh):
        return False, "region (%d,%d,%d,%d) fuori dallo schermo %dx%d" % (
            x,
            y,
            w,
            h,
            sw,
            sh,
        )
    return True, ""


def permitted(action: str, params: dict, screen: tuple[int, int]) -> tuple[bool, str]:
    """Rifiuta prima di eseguire. False + motivo quando qualcosa non torna."""
    if action not in KNOWN_ACTIONS:
        return False, "azione sconosciuta: «%s»" % action
    params = params or {}
    sw, sh = screen if screen else (0, 0)
    if action in (
        "mouse_move",
        "left_click",
        "right_click",
        "middle_click",
        "double_click",
    ):
        ok, why = _check_point(params.get("coordinate"), sw, sh, "coordinate")
        if not ok:
            return False, why
    elif action == "left_click_drag":
        ok, why = _check_point(params.get("start"), sw, sh, "start")
        if not ok:
            return False, why
        ok, why = _check_point(params.get("coordinate"), sw, sh, "coordinate")
        if not ok:
            return False, why
    elif action == "scroll":
        ok, why = _check_point(params.get("coordinate"), sw, sh, "coordinate")
        if not ok:
            return False, why
        if (params.get("direction") or "").lower() not in (
            "up",
            "down",
            "left",
            "right",
        ):
            return False, "scroll: direzione sconosciuta «%s»" % params.get("direction")
        amount_value = params.get("amount")
        if amount_value is None:
            return False, "scroll: amount deve essere un numero intero"
        try:
            amount = int(amount_value)
        except (TypeError, ValueError):
            return False, "scroll: amount deve essere un numero intero"
        if amount == 0:
            return False, "scroll: amount deve essere diverso da zero"
    elif action == "type":
        text = params.get("text") or ""
        if not isinstance(text, str):
            return False, "type: text deve essere una stringa"
        if len(text) > TYPE_LIMIT:
            return False, "type: testo oltre %d caratteri" % TYPE_LIMIT
    elif action == "key":
        text = params.get("text") or ""
        if not isinstance(text, str) or not text.strip():
            return False, "key: manca il tasto"
    elif action == "wait":
        duration_value = params.get("duration")
        if duration_value is None:
            return False, "wait: duration deve essere un numero"
        try:
            duration = float(duration_value)
        except (TypeError, ValueError):
            return False, "wait: duration deve essere un numero"
        if duration < 0 or duration > WAIT_LIMIT:
            return False, "wait: duration fuori da 0–%.0f secondi" % WAIT_LIMIT
    elif action == "screenshot":
        region = params.get("region")
        if region is not None:
            ok, why = _check_region(region, sw, sh)
            if not ok:
                return False, why
        if params.get("max_edge") is not None:
            max_edge_value = params.get("max_edge")
            if max_edge_value is None:
                return False, "screenshot: max_edge deve essere un numero intero"
            try:
                max_edge = int(max_edge_value)
            except (TypeError, ValueError):
                return False, "screenshot: max_edge deve essere un numero intero"
            if max_edge < 1:
                return False, "screenshot: max_edge deve essere almeno 1"
    return True, ""


def permission_key(action: str) -> str:
    """Il permesso che un'azione tocca: schermo, mouse oppure tastiera."""
    if action in ("screenshot", "cursor_position"):
        return "schermo"
    if action in ("type", "key"):
        return "tastiera"
    return "mouse"


def supports_images(agent: dict) -> bool:
    """Vero quando il provider di questo agente sa ricevere un'immagine."""
    provider = agent.get("provider") or ""
    model = (agent.get("model") or "").lower()
    if provider == "anthropic":
        return True
    if provider == "openai":
        return any(
            marker in model
            for marker in (
                "gpt-4o",
                "gpt-4.1",
                "gpt-4-turbo",
                "o1",
                "o3",
                "o4",
                "vision",
            )
        )
    if provider == "openrouter":
        return any(
            marker in model
            for marker in (
                "claude",
                "gpt-4o",
                "gpt-4.1",
                "gemini",
                "vision",
                "qwen-vl",
                "llava",
                "pixtral",
            )
        )
    return False


def image_block(png: bytes, agent: dict) -> dict:
    """La schermata nella forma che il provider vuole, come blocco di contenuto."""
    encoded = base64.b64encode(png).decode("ascii")
    if (agent.get("provider") or "") == "anthropic":
        return {
            "type": "image",
            "source": {"type": "base64", "media_type": "image/png", "data": encoded},
        }
    return {
        "type": "image_url",
        "image_url": {"url": "data:image/png;base64," + encoded},
    }


# -------------------------------------------------------- protocollo

PROTOCOL = """Puoi vedere lo schermo del computer e muovere mouse e tastiera, dentro limiti
che non decidi tu.

Per agire, scrivi le azioni cosi', una per riga:

```desktop
{"azione": "screenshot"}
{"azione": "left_click", "coordinate": [320, 180]}
```

L'esito ti viene riportato: leggilo prima di dire com'e' andata. Le coordinate
sono in pixel dello schermo vero; se hai appena guardato una schermata, riporta
le coordinate dell'immagine allo schermo moltiplicandole per 1/scale.
Al massimo {max} azioni per risposta.

AZIONI DISPONIBILI
- screenshot                     cattura una schermata (facoltativi: region=[x, y, larghezza, altezza], max_edge)
- cursor_position                posizione attuale del puntatore
- mouse_move                     coordinate=(x, y)
- left_click / right_click       coordinate=(x, y)
- middle_click / double_click    coordinate=(x, y)
- left_click_drag                start=(x, y), coordinate=(x, y)
- scroll                         coordinate=(x, y), direction="up|down|left|right", amount=int
- type                           text=str, massimo 2000 caratteri
- key                            text=str, es. "ctrl+s" oppure "Return"
- wait                           duration=float, massimo 30 secondi

Un'azione fuori da questo elenco, con coordinate fuori schermo o con testo
troppo lungo viene rifiutata, non eseguita."""


def parse(text: str) -> list[dict]:
    """Le azioni scritte in una risposta, nell'ordine in cui compaiono."""
    found = []
    for match in FENCE.finditer(text or ""):
        body = match.group(1).strip()
        if not body:
            continue
        for row in _parse_body(body):
            if isinstance(row, dict) and (row.get("azione") or row.get("action")):
                found.append(row)
                if len(found) >= MAX_ACTIONS:
                    return found
    return found


def _parse_body(body: str) -> list[dict]:
    """Un blocco ```desktop come singolo JSON (oggetto o lista), o riga per riga."""
    try:
        parsed = json.loads(body)
    except json.JSONDecodeError:
        parsed = None
    if isinstance(parsed, dict):
        return [parsed]
    if isinstance(parsed, list):
        return [row for row in parsed if isinstance(row, dict)]
    rows = []
    for line in body.splitlines():
        line = line.strip().rstrip(",")
        if not line:
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(row, dict):
            rows.append(row)
    return rows


def _action_name(row: dict) -> str:
    return (row.get("azione") or row.get("action") or "").strip()


def _action_params(row: dict) -> dict:
    nested = row.get("parametri") or row.get("params") or row.get("argomenti")
    params = dict(nested) if isinstance(nested, dict) else {}
    for key, value in row.items():
        if key not in ("azione", "action", "parametri", "params", "argomenti"):
            params[key] = value
    return params


def _detail(name: str, params: dict) -> str:
    bits = [name]
    if params.get("coordinate") is not None:
        bits.append("coordinate=%s" % params.get("coordinate"))
    if params.get("text") is not None:
        bits.append("testo=%s" % str(params.get("text"))[:40])
    return " ".join(bits)


def execute(agent: dict, gate, actions: list[dict], images: list | None = None) -> str:
    """Passa al vaglio, chiede il permesso e poi esegue. Un rifiuto e' un esito.

    Le schermate non finiscono nel testo: vanno nella lista `images`, cosi'
    `hub._call` le aggiunge al messaggio successivo come contenuto immagine.
    Se il provider non sa ricevere immagini, lo dice nel report invece di fingere.
    """
    screen = screen_size()
    lines = []
    for row in actions:
        name = _action_name(row)
        params = _action_params(row)
        key = permission_key(name)
        ok, why = permitted(name, params, screen)
        if not ok:
            lines.append("→ %s/%s\n[RIFIUTATO] %s" % (key, name, why))
            continue
        try:
            gate.check(agent, key, _detail(name, params))
        except gates.Denied as denied:
            lines.append("→ %s/%s\n[RIFIUTATO] %s" % (key, name, denied))
            continue
        if name == "screenshot":
            try:
                shot = screenshot(
                    region=params.get("region"),
                    max_edge=params.get("max_edge") or MAX_EDGE,
                )
                if supports_images(agent):
                    if images is not None:
                        images.append(shot)
                    lines.append(
                        "→ schermo/screenshot\n[fatto] catturata %dx%d"
                        " (scala %.3f)" % (shot["width"], shot["height"], shot["scale"])
                    )
                else:
                    lines.append(
                        "→ schermo/screenshot\n[schermata non inviabile a questo modello]"
                    )
            except DesktopError as error:
                lines.append("→ schermo/screenshot\n[errore] %s" % error)
            continue
        try:
            result = act(name, **params)
            lines.append("→ %s/%s\n[fatto] %s" % (key, name, result["detail"]))
        except DesktopError as error:
            lines.append("→ %s/%s\n[errore] %s" % (key, name, error))
    return "\n\n".join(lines)
