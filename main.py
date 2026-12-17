"""
Volume Booster Pro - Application Entry Point
Native Windows Desktop Application for System-Wide Audio Amplification & DSP Equalization.
"""

import os
import sys
import ctypes
from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QIcon
from PySide6.QtCore import Qt
from PySide6.QtNetwork import QLocalServer, QLocalSocket

from app.config import ConfigManager, APP_DISPLAY_NAME, get_asset_path
from app.apo_engine import EqualizerApoEngine
from app.ui.main_window import MainWindow

SINGLE_INSTANCE_KEY = "VolumeBoosterPro_SingleInstance_v2"


def setup_windows_environment():
    """Configure Windows DPI awareness and Taskbar AppUserModelID."""
    try:
        # Windows AppUserModelID for taskbar icon grouping
        app_id = "Antigravity.VolumeBoosterPro.2.0"
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(app_id)
    except Exception:
        pass

    try:
        # Per-Monitor High DPI awareness
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass

    try:
        # Windows COM initialization for Core Audio
        import comtypes
        comtypes.CoInitialize()
    except Exception:
        pass


def main():
    """Main application routine."""
    setup_windows_environment()

    # Enable High DPI scaling in Qt
    QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)

    app = QApplication(sys.argv)
    app.setApplicationName(APP_DISPLAY_NAME)
    app.setApplicationDisplayName(APP_DISPLAY_NAME)
    app.setQuitOnLastWindowClosed(False)

    icon_path = get_asset_path("icon.png")
    if os.path.exists(icon_path):
        app.setWindowIcon(QIcon(icon_path))

    # Initialize configuration and engine
    config = ConfigManager()
    apo = EqualizerApoEngine()

    # Check CLI arguments
    start_minimized = "--minimized" in sys.argv or "-m" in sys.argv

    # Single-instance check (if installed or already dismissed portable prompt)
    from app.installer import is_running_installed
    should_check_existing = is_running_installed() or config.settings.get("install_prompt_dismissed", False) or start_minimized
    if should_check_existing:
        probe = QLocalSocket()
        probe.connectToServer(SINGLE_INSTANCE_KEY)
        if probe.waitForConnected(250):
            payload = b"PING" if start_minimized else b"SHOW"
            probe.write(payload)
            probe.flush()
            probe.waitForBytesWritten(250)
            probe.disconnectFromServer()
            sys.exit(0)

    if not start_minimized:
        # Prompt for installation if running portable for the first time
        from app.installer import check_first_run_install
        check_first_run_install(config)

    # Acquire single-instance local IPC server
    QLocalServer.removeServer(SINGLE_INSTANCE_KEY)
    ipc_server = QLocalServer(app)
    ipc_server.listen(SINGLE_INSTANCE_KEY)

    # Create main window
    window = MainWindow(config, apo)

    def _on_new_instance_connection():
        client = ipc_server.nextPendingConnection()
        if not client:
            return
        client.waitForReadyRead(250)
        msg = bytes(client.readAll()).decode("utf-8", errors="ignore").strip()
        client.close()
        client.deleteLater()
        if msg == "SHOW":
            window.restore_from_tray()

    ipc_server.newConnection.connect(_on_new_instance_connection)

    if not start_minimized:
        window.show()
    else:
        window.hide()

    sys.exit(app.exec())


if __name__ == "__main__":
    main()
