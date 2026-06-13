import sys
import socket
import threading
import re
import ctypes
from PyQt6.QtCore import Qt, QTimer, pyqtSignal, QObject, QRectF
from PyQt6.QtWidgets import QApplication, QLabel, QMainWindow, QSystemTrayIcon, QMenu, QVBoxLayout, QWidget, QHBoxLayout
from PyQt6.QtGui import QFont, QPainter, QColor, QPixmap, QAction, QIcon, QBrush

# --- NATIVE WINDOWS CONSTANTS ---
HWND_TOPMOST = -1
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOACTIVATE = 0x0010
SWP_SHOWWINDOW = 0x0040

try:
    myappid = "Marantz.VolumeOverlay.BackgroundApp.1.0"
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(myappid)
except Exception:
    pass

# --- CONFIGURATION ---
MARANTZ_IP = "111.222.333.444"  # <-- Update with your Marantz AV30 static IP address
TELNET_PORT = 23
OVERLAY_DURATION_MS = 3000       

class AudioFormatBadge(QWidget):
    """Programmatically draws sharp, vectorized media layout badges for audio profiles."""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.text = "UNKNOWN"
        self.badge_color = QColor(60, 60, 60)
        self.setMinimumSize(160, 26)

    def set_format(self, text):
        self.text = text.upper()
        if "ATMOS" in self.text:
            self.badge_color = QColor(0, 150, 255)  # Atmos Blue
        elif "DTS" in self.text:
            self.badge_color = QColor(255, 100, 0)   # DTS Orange
        elif "STEREO" in self.text or "PCM" in self.text:
            self.badge_color = QColor(40, 160, 80)   # PCM Green
        else:
            self.badge_color = QColor(80, 80, 80)    # Standard Gray
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        
        rect = QRectF(5, 0, self.width() - 10, self.height())
        
        painter.setBrush(QBrush(self.badge_color))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawRoundedRect(rect, 6, 6)
        
        painter.setPen(QColor(255, 255, 255))
        font = QFont("Arial", 10, QFont.Weight.Bold)
        painter.setFont(font)
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, self.text)
        painter.end()

class MarantzSignaler(QObject):
    status_changed = pyqtSignal(str, bool, str)

class VolumeOverlay(QMainWindow):
    def __init__(self):
        super().__init__()
        self.current_volume = "--"
        self.is_muted = False
        self.audio_format = "UNKNOWN"
        self.first_run = True 
        
        self.setWindowFlags(
            Qt.WindowType.WindowStaysOnTopHint | 
            Qt.WindowType.FramelessWindowHint | 
            Qt.WindowType.Tool |
            Qt.WindowType.WindowTransparentForInput
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        
        central_widget = QWidget(self)
        self.setCentralWidget(central_widget)
        layout = QVBoxLayout(central_widget)
        layout.setContentsMargins(25, 15, 25, 15)
        layout.setSpacing(8)
        
        self.vol_label = QLabel("", self)
        self.vol_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.vol_label.setFont(QFont("Arial", 46, QFont.Weight.Bold))
        layout.addWidget(self.vol_label)
        
        meta_container = QWidget(self)
        meta_layout = QHBoxLayout(meta_container)
        meta_layout.setContentsMargins(0, 0, 0, 0)
        meta_layout.setSpacing(10)
        meta_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        
        self.badge = AudioFormatBadge(self)
        meta_layout.addWidget(self.badge)
        
        layout.addWidget(meta_container)
        
        self.base_style = """
            QWidget {{
                background-color: {};
                border-radius: 15px;
            }}
            QLabel {{
                background-color: transparent;
                color: #FFFFFF;
            }}
        """
        
        self.resize(340, 150)
        self.position_on_screen()

        self.hide_timer = QTimer(self)
        self.hide_timer.setSingleShot(True)
        self.hide_timer.timeout.connect(self.hide)

        self.signaler = MarantzSignaler()
        self.signaler.status_changed.connect(self.handle_receiver_update)
        self.setup_tray()

        self.running = True
        self.network_thread = threading.Thread(target=self.tcp_listener, daemon=True)
        self.network_thread.start()
    def position_on_screen(self):
        screen = QApplication.primaryScreen().availableGeometry()
        padding = 20
        self.move(screen.left() + padding, screen.top() + padding)

    def setup_tray(self):
        self.tray_icon = QSystemTrayIcon(self)
        self.update_tray_icon_text("--", False)
        
        tray_menu = QMenu()
        self.status_action = QAction("Volume: --", self)
        self.status_action.setEnabled(False)
        
        self.format_action = QAction("Format: Unknown", self)
        self.format_action.setEnabled(False)
        
        quit_action = QAction("Exit Application", self)
        quit_action.triggered.connect(self.close_application)
        
        tray_menu.addAction(self.status_action)
        tray_menu.addAction(self.format_action)
        tray_menu.addSeparator()
        tray_menu.addAction(quit_action)
        
        self.tray_icon.setContextMenu(tray_menu)
        self.tray_icon.show()

    def update_tray_icon_text(self, text, muted):
        pixmap = QPixmap(32, 32)
        pixmap.fill(Qt.GlobalColor.transparent)
        
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        
        bg_color = QColor(180, 40, 40) if muted else QColor(40, 40, 40)
        painter.setBrush(bg_color)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawRoundedRect(0, 0, 32, 32, 6, 6)
        
        painter.setPen(QColor(255, 255, 255))
        font = QFont("Segoe UI", 11 if muted else 13, QFont.Weight.Bold)
        painter.setFont(font)
        
        display_text = "MUT" if muted else text
        painter.drawText(pixmap.rect(), Qt.AlignmentFlag.AlignCenter, display_text)
        painter.end()
        
        self.tray_icon.setIcon(QIcon(pixmap))
        self.tray_icon.setToolTip(f"Marantz: {'Muted' if muted else 'Vol ' + text}")

    def force_win32_topmost(self):
        hwnd = int(self.winId())
        if hwnd:
            ctypes.windll.user32.SetWindowPos(
                hwnd, HWND_TOPMOST, 0, 0, 0, 0,
                SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE | SWP_SHOWWINDOW
            )

    def handle_receiver_update(self, volume, muted, audio_format):
        if volume == "--":
            return

        has_volume_changed = (volume != self.current_volume)
        has_mute_changed = (muted != self.is_muted)
        has_format_changed = (audio_format != self.audio_format)

        self.current_volume = volume
        self.is_muted = muted
        self.audio_format = audio_format
        
        status_lbl = "Volume: Muted" if self.is_muted else f"Volume: {self.current_volume}"
        self.status_action.setText(status_lbl)
        self.format_action.setText(f"Format: {self.audio_format}")
        self.update_tray_icon_text(self.current_volume, self.is_muted)
        
        if self.first_run:
            self.first_run = False
            return

        if has_volume_changed or has_mute_changed or has_format_changed:
            self.badge.set_format(self.audio_format)
            
            if self.is_muted:
                self.vol_label.setText("MUTE")
                self.centralWidget().setStyleSheet(self.base_style.format("rgba(220, 40, 40, 220)"))
            else:
                self.vol_label.setText(f"VOL: {self.current_volume}")
                self.centralWidget().setStyleSheet(self.base_style.format("rgba(0, 0, 0, 180)"))
                
            self.show()
            self.force_win32_topmost()
            self.hide_timer.start(OVERLAY_DURATION_MS)

    def tcp_listener(self):
        buffer = ""
        vol_pattern = re.compile(r"^MV(\d{2,3})$")
        
        debounce_timer = None
        net_state = {"vol": "--", "mute": False, "format": "UNKNOWN"}
        state_lock = threading.Lock()

        def emit_stable_snapshot():
            with state_lock:
                self.signaler.status_changed.emit(net_state["vol"], net_state["mute"], net_state["format"])

        while self.running:
            try:
                s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                s.settimeout(10)
                s.connect((MARANTZ_IP, TELNET_PORT))
                s.sendall(b"MV?\rMU?\rMS?\r")
                
                while self.running:
                    data = s.recv(1024).decode('ascii', errors='ignore')
                    if not data:
                        break
                    buffer += data
                    while "\r" in buffer:
                        line, buffer = buffer.split("\r", 1)
                        line = line.strip()
                        
                        is_valid_packet = False
                        
                        with state_lock:
                            if line == "MUON":
                                net_state["mute"] = True
                                is_valid_packet = True
                            elif line == "MUOFF":
                                net_state["mute"] = False
                                is_valid_packet = True
                            elif line.startswith("MS") and not line.startswith("MSMAX"):
                                net_state["format"] = line[2:].strip().upper()
                                is_valid_packet = True
                            else:
                                match = vol_pattern.match(line)
                                if match:
                                    vol_digits = match.group(1)
                                    if len(vol_digits) == 2:
                                        net_state["vol"] = vol_digits
                                    elif len(vol_digits) == 3:
                                        net_state["vol"] = f"{vol_digits[:2]}.{vol_digits[2:]}"
                                    is_valid_packet = True
                        
                        if is_valid_packet:
                            if debounce_timer is not None:
                                debounce_timer.cancel()
                            debounce_timer = threading.Timer(0.05, emit_stable_snapshot)
                            debounce_timer.start()
                            
            except (socket.error, socket.timeout):
                pass
            finally:
                try:
                    s.close()
                except Exception:
                    pass
            
            threading.Event().wait(5)

    def close_application(self):
        self.running = False
        self.tray_icon.hide()
        QApplication.quit()

if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setApplicationName("Marantz")
    app.setQuitOnLastWindowClosed(False)
    overlay = VolumeOverlay()
    sys.exit(app.exec())
