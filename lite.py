import sys
import json
from pathlib import Path
from threading import Thread
from http.server import HTTPServer, SimpleHTTPRequestHandler
import socket

import folium
import requests
import psutil
from PyQt5.QtWidgets import QApplication, QMainWindow, QPushButton, QVBoxLayout, QWidget, QLabel, QProgressBar
from PyQt5.QtWebEngineWidgets import QWebEngineView
from PyQt5.QtCore import QUrl, QTimer, pyqtSignal, QObject
from folium import Element


class Signal(QObject):
    """Signal for thread-safe updates"""
    done = pyqtSignal(list)
    progress = pyqtSignal(int, int)


class NetMapper:
    """Network connections and geolocation handler"""
    
    def __init__(self):
        self.my_loc = None
        self.cache = {}
    
    def get_my_loc(self):
        """Get current location once"""
        if self.my_loc:
            return self.my_loc
        try:
            data = requests.get("http://ip-api.com/json/", timeout=3).json()
            self.my_loc = {
                'lat': data.get('lat', 50),
                'lon': data.get('lon', 30),
                'city': data.get('city', 'Unknown'),
                'country': data.get('country', 'Unknown')
            }
        except:
            self.my_loc = {'lat': 50, 'lon': 30, 'city': 'Unknown', 'country': 'Unknown'}
        return self.my_loc
    
    def get_ips(self):
        """Get all unique external IPs"""
        result = []
        seen = set()
        try:
            for c in psutil.net_connections(kind='inet'):
                if not c.raddr or c.raddr.ip in seen:
                    continue
                ip = c.raddr.ip
                if ip.startswith(('127.', '192.168.', '10.')):
                    continue
                seen.add(ip)
                
                if c.pid:
                    try:
                        proc = psutil.Process(c.pid).name()
                    except:
                        proc = "Unknown"
                else:
                    proc = "System"
                
                result.append({'ip': ip, 'proc': proc})
        except:
            pass
        return result
    
    def get_locs(self, ips, progress_callback=None):
        """Get locations for IPs with cache"""
        result = []
        my = self.get_my_loc()
        total = len(ips)
        
        for idx, item in enumerate(ips):
            if progress_callback:
                progress_callback(idx + 1, total)
            
            ip = item['ip']
            if ip in self.cache:
                loc = self.cache[ip]
            else:
                try:
                    data = requests.get(f"http://ip-api.com/json/{ip}", timeout=2).json()
                    if data.get('status') != 'success':
                        continue
                    loc = {
                        'lat': data.get('lat'),
                        'lon': data.get('lon'),
                        'city': data.get('city', '?'),
                        'country': data.get('country', '?')
                    }
                    self.cache[ip] = loc
                except:
                    continue
            
            if loc.get('lat') and loc.get('lon'):
                result.append({
                    'lat': loc['lat'],
                    'lon': loc['lon'],
                    'popup': f"<b>{ip}</b><br>{loc['city']}, {loc['country']}<br>{item['proc']}",
                    'my_lat': my['lat'],
                    'my_lon': my['lon']
                })
        return result


class MapWindow(QMainWindow):
    """Main window with network map"""
    
    def __init__(self):
        super().__init__()
        self.mapper = NetMapper()
        self.map_file = Path(__file__).parent / "net_map.html"
        self.server = None
        self.updating = False
        self.first_load = True
        self.signal = Signal()
        self.signal.done.connect(self.apply)
        self.signal.progress.connect(self.update_progress)
        
        self.setup_ui()
        self.start_server()
        self.create_map()
    
    def setup_ui(self):
        """Setup UI with gray-orange-yellow theme"""
        self.setWindowTitle("Network Map")
        self.resize(1200, 800)
        
        self.setStyleSheet("""
            QMainWindow {
                background-color: #2a2a2a;
            }
            QLabel {
                color: #ffa500;
                font-size: 11px;
                font-weight: bold;
            }
            QPushButton {
                background-color: #3a3a3a;
                color: #ffcc00;
                border: 2px solid #ffa500;
                border-radius: 5px;
                padding: 5px;
                font-weight: bold;
            }
            QPushButton:hover {
                background-color: #4a4a4a;
                border-color: #ffcc00;
            }
            QPushButton:pressed {
                background-color: #2a2a2a;
            }
            QPushButton:disabled {
                background-color: #2a2a2a;
                color: #666;
                border-color: #444;
            }
            QProgressBar {
                border: 2px solid #ffa500;
                border-radius: 5px;
                text-align: center;
                background-color: #2a2a2a;
                color: #ffcc00;
                font-weight: bold;
            }
            QProgressBar::chunk {
                background-color: #ffa500;
                border-radius: 3px;
            }
        """)
        
        self.web = QWebEngineView()
        self.web.loadFinished.connect(self.on_loaded)
        
        self.status = QLabel("Initializing...")
        self.status.setMaximumHeight(20)
        
        self.btn = QPushButton("⟳ Update")
        self.btn.clicked.connect(self.manual)
        self.btn.setMaximumWidth(100)
        self.btn.setMaximumHeight(25)
        
        self.progress = QProgressBar()
        self.progress.setMaximumHeight(20)
        self.progress.setVisible(False)
        self.progress.setTextVisible(True)
        
        central = QWidget()
        layout = QVBoxLayout(central)
        layout.addWidget(self.status)
        layout.addWidget(self.btn)
        layout.addWidget(self.progress)
        layout.addWidget(self.web)
        layout.setContentsMargins(2, 2, 2, 2)
        layout.setSpacing(2)
        self.setCentralWidget(central)
    
    def start_server(self):
        """Start local HTTP server"""
        directory = str(self.map_file.parent)
        
        class Handler(SimpleHTTPRequestHandler):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, directory=directory, **kwargs)
            def log_message(self, fmt, *args):
                pass
        
        with socket.socket() as s:
            s.bind(('127.0.0.1', 0))
            port = s.getsockname()[1]
        
        self.server = HTTPServer(('127.0.0.1', port), Handler)
        Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{port}"
    
    def create_map(self):
        """Create folium map"""
        loc = self.mapper.get_my_loc()
        
        m = folium.Map(
            location=[loc['lat'], loc['lon']],
            zoom_start=3,
            min_zoom=2,
            max_zoom=18,
            tiles="CartoDB dark_matter",
            zoom_control=False,
            world_copy_jump=False,
            no_wrap=True
        )
        
        m.fit_bounds([[-85, -180], [85, 180]])
        m.options['maxBounds'] = [[-85, -180], [85, 180]]
        m.options['maxBoundsViscosity'] = 1.0
        
        folium.CircleMarker(
            [loc['lat'], loc['lon']],
            radius=10,
            popup=f"<b>You</b><br>{loc['city']}, {loc['country']}",
            color='#ffcc00',
            fill=True,
            fillColor='#ffcc00',
            fillOpacity=0.8,
            weight=3
        ).add_to(m)
        
        map_name = m.get_name()
        js = f"""
        <script>
        var markers = [];
        var lines = [];
        
        function updateMarkers(data) {{
            markers.forEach(m => {map_name}.removeLayer(m));
            lines.forEach(l => {map_name}.removeLayer(l));
            markers = [];
            lines = [];
            
            data.forEach(d => {{
                var m = L.circleMarker([d.lat, d.lon], {{
                    radius: 6,
                    color: '#ffa500',
                    fillColor: '#ffa500',
                    fillOpacity: 0.7,
                    weight: 2
                }}).bindPopup(d.popup).addTo({map_name});
                
                var l = L.polyline(
                    [[d.my_lat, d.my_lon], [d.lat, d.lon]], 
                    {{color: '#ffa500', weight: 1.5, opacity: 0.5}}
                ).addTo({map_name});
                
                markers.push(m);
                lines.push(l);
            }});
        }}
        </script>
        """
        
        m.get_root().html.add_child(Element(js))
        m.save(str(self.map_file))
        self.web.load(QUrl(f"{self.url}/{self.map_file.name}"))
    
    def on_loaded(self, ok):
        """Map loaded - trigger first update"""
        if ok:
            self.status.setText("Ready. Starting first update...")
            QTimer.singleShot(100, self.manual)
        else:
            self.status.setText("Load error")
    
    def manual(self):
        """Manual update"""
        if self.updating:
            return
        self.updating = True
        self.status.setText("Updating...")
        self.btn.setEnabled(False)
        if self.first_load:
            self.progress.setVisible(True)
            self.progress.setValue(0)
        Thread(target=self.fetch, daemon=True).start()
    
    def update_progress(self, current, total):
        """Update progress bar"""
        if total > 0:
            percent = int((current / total) * 100)
            self.progress.setValue(percent)
            self.progress.setFormat(f"Processing: {current}/{total} ({percent}%)")
    
    def fetch(self):
        """Fetch data in thread"""
        try:
            ips = self.mapper.get_ips()
            locs = self.mapper.get_locs(ips, lambda c, t: self.signal.progress.emit(c, t))
            self.signal.done.emit(locs)
        except Exception as e:
            print(f"Error: {e}")
            self.signal.done.emit([])
    
    def apply(self, locs):
        """Apply update in main thread"""
        try:
            js = f"updateMarkers({json.dumps(locs)});"
            self.web.page().runJavaScript(js)
            self.status.setText(f"Found: {len(locs)} connections")
        except Exception as e:
            print(f"Error: {e}")
            self.status.setText("Update error")
        finally:
            self.btn.setEnabled(True)
            self.updating = False
            if self.first_load:
                self.progress.setVisible(False)
                self.first_load = False
    
    def closeEvent(self, event):
        """Cleanup on close"""
        if self.server:
            self.server.shutdown()
        event.accept()


if __name__ == "__main__":
    app = QApplication(sys.argv)
    win = MapWindow()
    win.show()
    sys.exit(app.exec_())