"""Change only the Baliza entry in the Windows user's unexpanded PATH."""
import ntpath


def normalize(entry):
    return ntpath.normcase(ntpath.normpath(ntpath.expandvars(entry.strip().strip('"'))))


def contains(value, folder):
    expected = normalize(str(folder))
    return bool(value and any(normalize(e) == expected for e in value[0].split(";") if e.strip()))


def add(value, folder):
    if contains(value, folder):
        return value
    text, kind = value or ("", 2)  # REG_EXPAND_SZ
    if any(c in str(folder) for c in ';"\r\n'):
        raise ValueError("pasta incompatível com o PATH do Windows")
    result = text + (";" if text else "") + str(folder)
    if len(result.encode("utf-16-le")) // 2 >= 32767:
        raise ValueError("PATH do usuário excederia o limite do Windows")
    return result, kind


def remove(value, folder, created):
    if not value:
        return value
    parts = value[0].split(";")
    # Remove one literal entry we inserted. Never remove a pre-existing alias.
    if str(folder) not in parts:
        return value
    parts.remove(str(folder))
    if not parts and created:
        return None
    return ";".join(parts), value[1]


class UserPath:
    """Keep the original registry value type, percent variables and ordering."""

    def __init__(self):
        import winreg
        self.reg = winreg

    def _read(self, key):
        try:
            text, kind = self.reg.QueryValueEx(key, "Path")
        except FileNotFoundError:
            return None
        if kind not in (self.reg.REG_SZ, self.reg.REG_EXPAND_SZ) or "\0" in text:
            raise ValueError("formato inesperado no PATH do usuário")
        return text, kind

    def read(self):
        with self.reg.OpenKey(self.reg.HKEY_CURRENT_USER, "Environment") as key:
            return self._read(key)

    def replace(self, before, after):
        reg = self.reg
        with reg.OpenKey(reg.HKEY_CURRENT_USER, "Environment", 0,
                         reg.KEY_QUERY_VALUE | reg.KEY_SET_VALUE) as key:
            if self._read(key) != before:
                raise ValueError("PATH do usuário mudou durante a instalação. Repita a prévia.")
            if after is None:
                reg.DeleteValue(key, "Path")
            else:
                reg.SetValueEx(key, "Path", 0, after[1], after[0])


def announce():
    """Ask Windows to refresh the environment inherited by future processes."""
    import ctypes
    from ctypes import wintypes
    broadcast = ctypes.windll.user32.SendMessageTimeoutW
    broadcast.argtypes = (wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPCWSTR,
                          wintypes.UINT, wintypes.UINT, ctypes.c_void_p)
    broadcast.restype = wintypes.LPARAM
    return bool(broadcast(0xffff, 0x1a, 0, "Environment", 0x2, 1500, None))
