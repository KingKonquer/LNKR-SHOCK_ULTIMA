"""Wi-Fi settings: see nearby networks, connect, disconnect and forget.

Windows uses the built-in ``netsh wlan`` tool (Windows's English output is parsed, with a
few fields read in a language-independent way). Linux uses ``nmcli``. Nothing to install.
Every call blocks for a second or more, so the launcher runs them on a background thread.
"""

import os
import re
import subprocess
import tempfile
import time
from dataclasses import dataclass
from xml.sax.saxutils import escape

IS_WINDOWS = os.name == "nt"
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class WifiError(Exception):
    pass


@dataclass
class WifiNetwork:
    ssid: str
    signal: int  # 0-100
    security: str  # "Open", "WPA2-Personal", ...
    connected: bool = False
    known: bool = False

    @property
    def secured(self) -> bool:
        return self.security.strip().lower() not in {"", "open"}

    @property
    def bars(self) -> str:
        level = 4 if self.signal >= 75 else 3 if self.signal >= 50 else 2 if self.signal >= 25 else 1
        return "▂▄▆█"[:level].ljust(4, "·")


def _sort(networks: list[WifiNetwork]) -> list[WifiNetwork]:
    return sorted(networks, key=lambda n: (not n.connected, not n.known, -n.signal, n.ssid.lower()))


# -- running commands ---------------------------------------------------------------


def _run(command: str | list[str], timeout: float = 20) -> str:
    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            errors="replace",
            timeout=timeout,
            creationflags=_NO_WINDOW,
        )
    except FileNotFoundError as error:
        raise WifiError("Wi-Fi tools aren't available on this system.") from error
    except subprocess.TimeoutExpired as error:
        raise WifiError("The Wi-Fi adapter took too long to answer.") from error
    output = (result.stdout or "") + (result.stderr or "")
    if result.returncode != 0:
        first = next((line.strip() for line in output.splitlines() if line.strip()), "")
        raise WifiError(first or "The Wi-Fi command failed.")
    return output


def _quote(value: str) -> str:
    if '"' in value or "\n" in value:
        raise WifiError("Network names containing quotes aren't supported here.")
    return f'"{value}"'


# -- Windows (netsh) parsers ----------------------------------------------------------


def parse_interfaces(text: str) -> str | None:
    """The SSID we are connected to, or None. Raises if there is no Wi-Fi adapter."""
    if "no wireless interface" in text.lower():
        raise WifiError("No Wi-Fi adapter was found on this computer.")
    for line in text.splitlines():
        key, sep, value = line.strip().partition(":")
        if sep and key.strip() == "SSID":  # "BSSID" is a different key
            return value.strip() or None
    return None


def parse_networks(text: str) -> list[WifiNetwork]:
    networks: list[WifiNetwork] = []
    current: WifiNetwork | None = None
    for raw in text.splitlines():
        line = raw.strip()
        match = re.match(r"^SSID\s+\d+\s*:\s*(.*)$", line)
        if match:
            ssid = match.group(1).strip()
            current = WifiNetwork(ssid, 0, "") if ssid else None  # hidden networks have no name
            if current is not None:
                networks.append(current)
            continue
        if current is None:
            continue
        match = re.match(r"^Authentication\s*:\s*(.+)$", line)
        if match:
            current.security = match.group(1).strip()
            continue
        match = re.match(r"^Signal\s*:\s*(\d+)\s*%", line)
        if match:
            current.signal = max(current.signal, int(match.group(1)))
    merged: dict[str, WifiNetwork] = {}
    for network in networks:  # the same name can be listed more than once
        known = merged.get(network.ssid)
        if known is None or network.signal > known.signal:
            merged[network.ssid] = network
    return list(merged.values())


def parse_profiles(text: str) -> set[str]:
    """Saved network names, read from the lines under the dashed headings."""
    names: set[str] = set()
    in_section = False
    for line in text.splitlines():
        stripped = line.strip()
        if stripped and set(stripped) == {"-"}:
            in_section = True
            continue
        if in_section and line[:1] in (" ", "\t") and ":" in line:
            name = line.split(":", 1)[1].strip()
            if name:
                names.add(name)
    return names


_WINDOWS_SECURITY = {
    "open": ("open", "none"),
    "wpa-personal": ("WPAPSK", "TKIP"),
    "wpa2-personal": ("WPA2PSK", "AES"),
    "wpa3-personal": ("WPA3SAE", "AES"),
}


def build_profile_xml(ssid: str, password: str, security: str) -> str:
    kind = security.strip().lower() or "wpa2-personal"
    if "enterprise" in kind:
        raise WifiError("Enterprise (work/school) networks can't be added from here.")
    authentication, encryption = _WINDOWS_SECURITY.get(kind, ("WPA2PSK", "AES"))
    name = escape(ssid)
    key = (
        ""
        if authentication == "open"
        else "<sharedKey><keyType>passphrase</keyType><protected>false</protected>"
        f"<keyMaterial>{escape(password)}</keyMaterial></sharedKey>"
    )
    return (
        '<?xml version="1.0"?>'
        '<WLANProfile xmlns="http://www.microsoft.com/networking/WLAN/profile/v1">'
        f"<name>{name}</name><SSIDConfig><SSID><name>{name}</name></SSID></SSIDConfig>"
        "<connectionType>ESS</connectionType><connectionMode>auto</connectionMode>"
        "<MSM><security><authEncryption>"
        f"<authentication>{authentication}</authentication><encryption>{encryption}</encryption>"
        f"<useOneX>false</useOneX></authEncryption>{key}</security></MSM></WLANProfile>"
    )


# -- Linux (nmcli) parsers ------------------------------------------------------------


def _split_terse(line: str) -> list[str]:
    """Split nmcli's ``-t`` output on colons that are not escaped as ``\\:``."""
    return [part.replace("\\:", ":").replace("\\\\", "\\") for part in re.split(r"(?<!\\):", line)]


def parse_nmcli_networks(text: str) -> list[WifiNetwork]:
    merged: dict[str, WifiNetwork] = {}
    for line in text.splitlines():
        parts = _split_terse(line)
        if len(parts) < 4 or not parts[1]:
            continue
        in_use, ssid, signal, security = parts[0], parts[1], parts[2], parts[3]
        network = WifiNetwork(
            ssid, int(signal) if signal.isdigit() else 0, security.strip() or "Open", in_use.strip() == "*"
        )
        known = merged.get(ssid)
        if known is None or network.connected or network.signal > known.signal:
            merged[ssid] = network
    return list(merged.values())


# -- public API -------------------------------------------------------------------------


def scan() -> tuple[str | None, list[WifiNetwork]]:
    """(connected network name or None, nearby networks sorted best first)."""
    if IS_WINDOWS:
        connected = parse_interfaces(_run("netsh wlan show interfaces"))
        networks = parse_networks(_run("netsh wlan show networks mode=bssid"))
        try:
            known = parse_profiles(_run("netsh wlan show profiles"))
        except WifiError:
            known = set()
        for network in networks:
            network.connected = network.ssid == connected
            network.known = network.ssid in known
        if connected and all(n.ssid != connected for n in networks):
            networks.append(WifiNetwork(connected, 0, "", True, True))
        return connected, _sort(networks)
    if os.name == "posix" and _which("nmcli"):
        networks = parse_nmcli_networks(
            _run(["nmcli", "-t", "-f", "IN-USE,SSID,SIGNAL,SECURITY", "dev", "wifi", "list"])
        )
        known = set()
        try:
            for line in _run(["nmcli", "-t", "-f", "NAME,TYPE", "connection", "show"]).splitlines():
                name, _, kind = line.rpartition(":")
                if "wireless" in kind:
                    known.add(name.replace("\\:", ":"))
        except WifiError:
            pass
        for network in networks:
            network.known = network.known or network.ssid in known
        connected = next((n.ssid for n in networks if n.connected), None)
        return connected, _sort(networks)
    raise WifiError("Wi-Fi settings aren't supported on this system.")


def _which(name: str) -> str | None:
    import shutil

    return shutil.which(name)


def connect(ssid: str, password: str = "", security: str = "", known: bool = False) -> None:
    """Connect to a network. A new secured network needs its password."""
    if IS_WINDOWS:
        created = False
        if not known:
            if security.strip().lower() not in {"", "open"} and not password:
                raise WifiError("Enter the network password.")
            if len(password) and not 8 <= len(password) <= 63:
                raise WifiError("Wi-Fi passwords are 8 to 63 characters long.")
            _quote(ssid)  # rejects names the command line can't carry
            handle, path = tempfile.mkstemp(suffix=".xml", prefix="lnkr-wifi-")
            try:
                with os.fdopen(handle, "w", encoding="utf-8") as file:
                    file.write(build_profile_xml(ssid, password, security))
                _run(f"netsh wlan add profile filename={_quote(path)} user=current")
                created = True
            finally:
                try:
                    os.remove(path)  # it contains the password in plain text
                except OSError:
                    pass
        _run(f"netsh wlan connect name={_quote(ssid)} ssid={_quote(ssid)}")
        if _wait_until_connected(ssid):
            return
        if created:
            try:  # a wrong password would otherwise leave a broken saved network behind
                _run(f"netsh wlan delete profile name={_quote(ssid)}")
            except WifiError:
                pass
            raise WifiError("Couldn't connect. Check the password and try again.")
        raise WifiError("Couldn't connect to that network.")
    command = ["nmcli", "dev", "wifi", "connect", ssid]
    if password:
        command += ["password", password]
    _run(command, timeout=40)


def _wait_until_connected(ssid: str, seconds: float = 12.0) -> bool:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        try:
            if parse_interfaces(_run("netsh wlan show interfaces")) == ssid:
                return True
        except WifiError:
            pass
        time.sleep(1)
    return False


def disconnect() -> None:
    if IS_WINDOWS:
        _run("netsh wlan disconnect")
        return
    device = next(
        (
            line.split(":")[0]
            for line in _run(["nmcli", "-t", "-f", "DEVICE,TYPE", "dev"]).splitlines()
            if line.endswith(":wifi")
        ),
        None,
    )
    if device is None:
        raise WifiError("No Wi-Fi adapter was found on this computer.")
    _run(["nmcli", "dev", "disconnect", device])


def forget(ssid: str) -> None:
    """Remove a saved network (and its password) from this computer."""
    if IS_WINDOWS:
        _run(f"netsh wlan delete profile name={_quote(ssid)}")
        return
    _run(["nmcli", "connection", "delete", "id", ssid])
