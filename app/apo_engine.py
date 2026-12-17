"""
Volume Booster Pro - Equalizer APO System Engine Integration
Safely inspects, configures, and dynamically controls Equalizer APO on Windows 10 & 11.
"""

import os
import shutil
import winreg
from typing import Optional, Dict, Any, Tuple

DEFAULT_APO_PATHS = [
    r"C:\Program Files\EqualizerAPO",
    r"C:\Program Files (x86)\EqualizerAPO"
]

APO_CLSIDS = {
    "{EACD2258-FCAC-4FF4-B36D-419E924A6D79}",  # EqualizerAPO Pre-Mix Class
    "{EC1CC9CE-FAED-4822-828A-82A81A6F018F}",  # EqualizerAPO Post-Mix Class
}

INCLUDE_DIRECTIVE = "Include: VolumeBoosterPro.txt"
CONFIG_FILE_NAME = "config.txt"
PROFILE_FILE_NAME = "VolumeBoosterPro.txt"


class EqualizerApoEngine:
    """Manages system-level audio processing via Equalizer APO."""

    def __init__(self):
        self.install_dir = self.detect_install_dir()
        self.config_dir = os.path.join(self.install_dir, "config") if self.install_dir else None
        self.main_config_path = os.path.join(self.config_dir, CONFIG_FILE_NAME) if self.config_dir else None
        self.profile_path = os.path.join(self.config_dir, PROFILE_FILE_NAME) if self.config_dir else None

    def detect_install_dir(self) -> Optional[str]:
        """Detect Equalizer APO directory via Registry or standard file paths."""
        # 1. Check Registry
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\EqualizerAPO", 0, winreg.KEY_READ) as key:
                val, _ = winreg.QueryValueEx(key, "InstallPath")
                if val and os.path.isdir(val):
                    return val
        except Exception:
            pass

        # 2. Check Standard Folders
        for path in DEFAULT_APO_PATHS:
            if os.path.isdir(path) and os.path.exists(os.path.join(path, "EqualizerAPO.dll")):
                return path

        return None

    def is_installed(self) -> bool:
        """Check if Equalizer APO is properly installed on the system."""
        if not self.install_dir or not os.path.isdir(self.install_dir):
            return False
        dll_path = os.path.join(self.install_dir, "EqualizerAPO.dll")
        return os.path.exists(dll_path)

    def get_active_endpoint_info(self) -> Tuple[Optional[str], str]:
        """Return (endpoint_guid, friendly_name) for the active Windows default playback device."""
        try:
            import comtypes
            from pycaw.pycaw import AudioUtilities
            comtypes.CoInitialize()
            spk = AudioUtilities.GetSpeakers()
            if spk and getattr(spk, "id", None):
                guid = str(spk.id).split(".")[-1]
                name = str(getattr(spk, "FriendlyName", "") or "Default Audio Device")
                return guid, name
        except Exception:
            pass

        # Fallback: scan MMDevices for an active render endpoint (DeviceState == 1)
        base = r"SOFTWARE\Microsoft\Windows\CurrentVersion\MMDevices\Audio\Render"
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, base, 0, winreg.KEY_READ) as root:
                count, _, _ = winreg.QueryInfoKey(root)
                for i in range(count):
                    guid = winreg.EnumKey(root, i)
                    try:
                        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, rf"{base}\{guid}", 0, winreg.KEY_READ) as dk:
                            state, _ = winreg.QueryValueEx(dk, "DeviceState")
                            if state != 1:
                                continue
                        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, rf"{base}\{guid}\Properties", 0, winreg.KEY_READ) as pk:
                            dev, _ = winreg.QueryValueEx(pk, "{a45c254e-df1c-4efd-8020-67d146a850e0},2")
                            desc, _ = winreg.QueryValueEx(pk, "{b3f8fa53-0004-438e-9003-51a46e139bfc},6")
                            return guid, f"{dev} ({desc})"
                    except Exception:
                        continue
        except Exception:
            pass
        return None, "Default Audio Device"

    def is_endpoint_apo_hooked(self, endpoint_guid: Optional[str]) -> Tuple[bool, bool]:
        """
        Verify whether Equalizer APO is genuinely attached to the given endpoint GUID
        in MMDevices FxProperties and whether Windows Audio Enhancements are enabled.
        Returns (is_hooked, enhancements_disabled).
        """
        if not endpoint_guid:
            return False, False

        fx_key_path = rf"SOFTWARE\Microsoft\Windows\CurrentVersion\MMDevices\Audio\Render\{endpoint_guid}\FxProperties"
        has_apo_clsid = False
        enhancements_disabled = False

        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, fx_key_path, 0, winreg.KEY_READ) as fx_key:
                idx = 0
                while True:
                    try:
                        name, val, _ = winreg.EnumValue(fx_key, idx)
                        idx += 1
                    except OSError:
                        break

                    # Windows Disable_SysFx flags
                    if name.lower().startswith("{1da5d803-d492-4edd-8c23-e0c0ffee7f0e},") and val == 1:
                        enhancements_disabled = True

                    val_str = " ".join(val) if isinstance(val, (list, tuple)) else str(val)
                    val_upper = val_str.upper()
                    if any(clsid in val_upper for clsid in APO_CLSIDS):
                        has_apo_clsid = True
        except Exception:
            return False, False

        return has_apo_clsid, enhancements_disabled

    def get_diagnostics(self) -> Dict[str, Any]:
        """Return detailed Equalizer APO and active playback device diagnostics."""
        installed = self.is_installed()
        integrated = self.is_integrated() if installed else False
        guid, name = self.get_active_endpoint_info()
        hooked, enh_disabled = self.is_endpoint_apo_hooked(guid) if installed else (False, False)

        active_ok = installed and hooked and not enh_disabled
        reason = ""
        if not installed:
            reason = "Equalizer APO is not installed on this PC."
        elif enh_disabled:
            reason = f"Windows 'Audio enhancements' are turned OFF on '{name}'. Enable them in Sound Settings."
        elif not hooked:
            reason = (
                f"Equalizer APO is installed, but NOT attached to your active device '{name}' "
                f"(a Windows/audio driver update may have reset it). Click 'Select Speakers (Admin)' to re-enable."
            )
        elif not integrated:
            reason = "Equalizer APO is attached, waiting to link VolumeBoosterPro.txt into config.txt."
        else:
            reason = f"Active on '{name}' via audiodg.exe."

        return {
            "installed": installed,
            "integrated": integrated,
            "active_device_guid": guid,
            "active_device_name": name,
            "endpoint_hooked": hooked,
            "enhancements_disabled": enh_disabled,
            "active": active_ok,
            "reason": reason,
        }

    def is_speaker_configured(self) -> bool:
        """Return True only if Equalizer APO is genuinely attached to the active playback device."""
        diag = self.get_diagnostics()
        return bool(diag["active"])

    @staticmethod
    def _build_sanitized_env_snapshot() -> Tuple[Dict[str, Optional[str]], str]:
        """
        Temporarily remove PyInstaller / PySide6 Qt environment overrides so external
        Qt6 tools (such as Equalizer APO's DeviceSelector.exe) initialize their own plugins cleanly.
        """
        import sys
        qt_and_pyi_keys = [
            "QT_PLUGIN_PATH",
            "QT_QPA_PLATFORM_PLUGIN_PATH",
            "QT_QPA_PLATFORM",
            "QML2_IMPORT_PATH",
            "QML_IMPORT_PATH",
            "QT_CONF_PATH",
            "_MEIPASS",
            "_MEIPASS2",
            "_PYI_APPLICATION_HOME_DIR",
            "_PYI_PARENT_PROCESS_LEVEL",
            "_PYI_SPLASH_IPC",
            "PYTHONHOME",
            "PYTHONPATH",
        ]
        saved: Dict[str, Optional[str]] = {}
        for k in qt_and_pyi_keys:
            if k in os.environ:
                saved[k] = os.environ.pop(k)

        orig_path = os.environ.get("PATH", "")
        meipass = getattr(sys, "_MEIPASS", "")
        exe_internal = os.path.join(os.path.dirname(os.path.abspath(sys.executable)), "_internal")
        cleaned_parts = []
        for part in orig_path.split(os.pathsep):
            clean_part = part.strip().strip('"')
            if not clean_part:
                continue
            try:
                norm = os.path.normcase(os.path.abspath(clean_part))
            except Exception:
                norm = os.path.normcase(clean_part)
            if meipass and norm.startswith(os.path.normcase(os.path.abspath(meipass))):
                continue
            if norm.startswith(os.path.normcase(os.path.abspath(exe_internal))):
                continue
            if "\\pyside6" in norm or "\\shiboken6" in norm:
                continue
            cleaned_parts.append(part)
        os.environ["PATH"] = os.pathsep.join(cleaned_parts)
        return saved, orig_path

    @staticmethod
    def _restore_env_snapshot(saved: Dict[str, Optional[str]], orig_path: str) -> None:
        """Restore parent process environment variables after launching an external tool."""
        os.environ["PATH"] = orig_path
        for k, v in saved.items():
            if v is not None:
                os.environ[k] = v

    def launch_configurator(self) -> bool:
        """Launch Equalizer APO Configurator (DeviceSelector.exe) as Administrator with clean Qt env."""
        import ctypes
        import ctypes.wintypes
        if not self.install_dir:
            return False

        class SHELLEXECUTEINFOW(ctypes.Structure):
            _fields_ = [
                ("cbSize", ctypes.wintypes.DWORD),
                ("fMask", ctypes.wintypes.ULONG),
                ("hwnd", ctypes.wintypes.HWND),
                ("lpVerb", ctypes.wintypes.LPCWSTR),
                ("lpFile", ctypes.wintypes.LPCWSTR),
                ("lpParameters", ctypes.wintypes.LPCWSTR),
                ("lpDirectory", ctypes.wintypes.LPCWSTR),
                ("nShow", ctypes.c_int),
                ("hInstApp", ctypes.wintypes.HINSTANCE),
                ("lpIDList", ctypes.c_void_p),
                ("lpClass", ctypes.wintypes.LPCWSTR),
                ("hkeyClass", ctypes.wintypes.HKEY),
                ("dwHotKey", ctypes.wintypes.DWORD),
                ("hIconOrMonitor", ctypes.wintypes.HANDLE),
                ("hProcess", ctypes.wintypes.HANDLE),
            ]

        for name in ["DeviceSelector.exe", "Configurator.exe", "DeviceSelector", "Configurator"]:
            exe = os.path.join(self.install_dir, name)
            if os.path.exists(exe):
                saved, orig_path = self._build_sanitized_env_snapshot()
                try:
                    sei = SHELLEXECUTEINFOW()
                    sei.cbSize = ctypes.sizeof(sei)
                    sei.fMask = 0x00000100  # SEE_MASK_NOASYNC (reads clean env synchronously)
                    sei.lpVerb = "runas"
                    sei.lpFile = exe
                    sei.lpParameters = None
                    sei.lpDirectory = self.install_dir
                    sei.nShow = 1
                    ok = ctypes.windll.shell32.ShellExecuteExW(ctypes.byref(sei))
                    return bool(ok)
                except Exception:
                    return False
                finally:
                    self._restore_env_snapshot(saved, orig_path)
        return False

    def is_integrated(self) -> bool:
        """Check if VolumeBoosterPro.txt is included in main config.txt."""
        if not self.main_config_path or not os.path.exists(self.main_config_path):
            return False
        try:
            with open(self.main_config_path, "r", encoding="utf-8") as f:
                content = f.read()
                return INCLUDE_DIRECTIVE in content
        except Exception:
            return False

    def ensure_integration(self) -> Tuple[bool, str]:
        """
        Safely insert 'Include: VolumeBoosterPro.txt' into config.txt.
        Disables sample 'Preamp: -6 dB' so it does not cancel out the volume boost.
        """
        if not self.is_installed():
            return False, "Equalizer APO is not installed."

        if not os.path.exists(self.config_dir):
            try:
                os.makedirs(self.config_dir, exist_ok=True)
            except Exception as e:
                return False, f"Failed to create config directory: {e}"

        # If config.txt does not exist, create it
        if not os.path.exists(self.main_config_path):
            try:
                with open(self.main_config_path, "w", encoding="utf-8") as f:
                    f.write(f"# Equalizer APO Configuration\n{INCLUDE_DIRECTIVE}\n")
                return True, "Created config.txt and enabled Volume Booster Pro."
            except Exception as e:
                return False, f"Failed to create config.txt: {e}"

        # Read existing config.txt
        try:
            with open(self.main_config_path, "r", encoding="utf-8") as f:
                content = f.read()
        except Exception as e:
            return False, f"Failed to read config.txt: {e}"

        modified = False
        # If it has the default sample "Preamp: -6 dB", comment it out so it doesn't reduce volume
        if "Preamp: -6 dB" in content and "# Preamp: -6 dB" not in content:
            content = content.replace("Preamp: -6 dB", "# Preamp: -6 dB  # Disabled by Volume Booster Pro")
            modified = True

        if INCLUDE_DIRECTIVE not in content:
            content += f"\n\n# Added by Volume Booster Pro\n{INCLUDE_DIRECTIVE}\n"
            modified = True

        if modified:
            # Backup existing config.txt
            backup_path = self.main_config_path + ".bak"
            if not os.path.exists(backup_path):
                try:
                    shutil.copy2(self.main_config_path, backup_path)
                except Exception:
                    pass

            try:
                with open(self.main_config_path, "w", encoding="utf-8") as f:
                    f.write(content)
                return True, "Successfully linked Volume Booster Pro into Equalizer APO."
            except Exception as e:
                return False, f"Error updating config.txt: {e}"

        return True, "Already integrated."

    def update_profile(self, volume_percent: float, bass_db: float, voice_db: float,
                       treble_db: float, bypassed: bool = False, device_name: str = "") -> Tuple[bool, str]:
        """
        Atomically write VolumeBoosterPro.txt for real-time audiodg.exe DSP processing.
        """
        if not self.is_installed():
            return False, "Equalizer APO is not installed."

        ok_int, msg_int = self.ensure_integration()
        if not ok_int and not self.is_integrated():
            return False, msg_int

        # Calculate decibel preamp from percentage
        import math
        gain = max(1.0, volume_percent / 100.0)
        preamp_db = 0.0 if bypassed else (20.0 * math.log10(gain))
        filter_state = "OFF" if bypassed else "ON"

        lines = [
            "# ==============================================================",
            "# Volume Booster Pro - Windows System-Wide Audio DSP Profile",
            "# Automatically updated by Volume Booster Pro desktop app.",
            "# ==============================================================",
            "",
            "# Apply boost and DSP to all active audio endpoints",
            "Device: all",
            "",
            f"Preamp: {preamp_db:+.2f} dB",
            "",
            f"Filter 1: {filter_state} LSC Fc 150.0 Hz Gain {bass_db:+.2f} dB",
            f"Filter 2: {filter_state} PK Fc 2200.0 Hz Gain {voice_db:+.2f} dB Q 1.00",
            f"Filter 3: {filter_state} HSC Fc 7000.0 Hz Gain {treble_db:+.2f} dB",
            ""
        ]

        content = "\n".join(lines)

        # Write atomically via temp file to avoid partial reads
        temp_path = self.profile_path + ".tmp"
        try:
            with open(temp_path, "w", encoding="utf-8") as f:
                f.write(content)
            # Atomic replace
            os.replace(temp_path, self.profile_path)
            return True, "Profile updated successfully."
        except Exception as e:
            if os.path.exists(temp_path):
                try: os.remove(temp_path)
                except Exception: pass
            return False, f"Failed to write APO profile: {e}"

    def remove_integration(self) -> Tuple[bool, str]:
        """Remove VolumeBoosterPro directive and restore original config.txt."""
        if not self.main_config_path or not os.path.exists(self.main_config_path):
            return True, "No config to clean up."

        try:
            with open(self.main_config_path, "r", encoding="utf-8") as f:
                lines = f.readlines()

            new_lines = [l for l in lines if INCLUDE_DIRECTIVE not in l and "Volume Booster Pro" not in l]

            with open(self.main_config_path, "w", encoding="utf-8") as f:
                f.writelines(new_lines)

            if self.profile_path and os.path.exists(self.profile_path):
                os.remove(self.profile_path)

            return True, "Volume Booster Pro integration cleanly removed."
        except Exception as e:
            return False, f"Error removing integration: {e}"
