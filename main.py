import sys, json, socket
from pathlib import Path
from threading import Thread
from http.server import HTTPServer, SimpleHTTPRequestHandler

import folium, requests, psutil
from PyQt5.QtWidgets import *
from PyQt5.QtWebEngineWidgets import QWebEngineView
from PyQt5.QtCore import QUrl, QTimer, pyqtSignal, QObject
from folium import Element

PORTS = {80:"HTTP",443:"HTTPS",53:"DNS",22:"SSH",3389:"RDP",445:"SMB",135:"RPC",
         3306:"MySQL",5432:"PostgreSQL",8080:"HTTP-Alt"}

class Signal(QObject):
    done = pyqtSignal(list)
    progress = pyqtSignal(int,int)
    notify = pyqtSignal(str,str)

class NetMapper:
    def __init__(self):
        self.my_loc = self.cache = self.prev = None
    
    def get_my_loc(self):
        if self.my_loc: return self.my_loc
        try:
            d = requests.get("http://ip-api.com/json/",timeout=3).json()
            self.my_loc = {k:d.get(k,50 if k in['lat','lon']else'?')for k in['lat','lon','city','country']}
        except: self.my_loc = {'lat':50,'lon':30,'city':'?','country':'?'}
        return self.my_loc
    
    def get_ips(self):
        result,seen = [],set()
        try:
            for c in psutil.net_connections(kind='inet'):
                if not c.raddr or c.raddr.ip in seen or c.raddr.ip.startswith(('127.','192.168.','10.')): continue
                seen.add(c.raddr.ip)
                
                info = {'name':'System','pid':None,'rport':c.raddr.port,'lport':c.laddr.port if c.laddr else None,
                        'status':c.status,'type':c.type.name if hasattr(c.type,'name')else str(c.type)}
                
                if c.pid:
                    try:
                        p = psutil.Process(c.pid)
                        info.update({'name':p.name(),'pid':c.pid,'exe':p.exe(),'user':p.username()})
                    except: info['name']="Unknown"
                else:
                    svc = PORTS.get(c.raddr.port,f"Port {c.raddr.port}")
                    if c.laddr and c.laddr.port!=c.raddr.port and c.laddr.port in PORTS:
                        svc+=f" ← {PORTS[c.laddr.port]}"
                    info['name']=svc
                
                result.append({'ip':c.raddr.ip,'info':info})
        except: pass
        
        cur = {i['ip']for i in result}
        new = cur-(self.prev or set())
        self.prev = cur
        return result,new
    
    def get_locs(self,ips,cb=None):
        if not self.cache: self.cache={}
        result,my = [],self.get_my_loc()
        
        for idx,item in enumerate(ips):
            if cb: cb(idx+1,len(ips))
            ip = item['ip']
            
            if ip not in self.cache:
                try:
                    d = requests.get(f"http://ip-api.com/json/{ip}",timeout=2).json()
                    if d.get('status')!='success': continue
                    self.cache[ip] = {k:d.get(k,'?')for k in['lat','lon','city','country','isp','org']}
                except: continue
            
            loc = self.cache[ip]
            if not(loc.get('lat')and loc.get('lon')): continue
            
            info = item['info']
            ip_id = ip.replace('.','_')
            
            short = f"<div style='max-width:250px;word-wrap:break-word'><b>🌐 {ip}</b>"
            short += f"<br><button id='link_{ip_id}' onclick='showLink(\"{ip}\",\"{ip_id}\")' "
            short += "style='background:#ffa500;color:#000;border:none;padding:3px 8px;border-radius:3px;cursor:pointer;font-weight:bold;font-size:10px;margin:5px 0'>🔗 Show Link</button>"
            short += f"<div id='linkr_{ip_id}' style='margin:3px 0'></div>"
            short += f"<br><b>📍</b> {loc['city']}, {loc['country']}<br><b>🔧</b> {info['name']}"
            if info['pid']: short += f" (PID:{info['pid']})"
            short += "</div>"
            
            full = f"<div style='max-width:300px;word-wrap:break-word'><b>🌐 {ip}</b>"
            full += f"<br><button id='linkf_{ip_id}' onclick='showLink(\"{ip}\",\"{ip_id}\",1)' "
            full += "style='background:#ffa500;color:#000;border:none;padding:3px 8px;border-radius:3px;cursor:pointer;font-weight:bold;font-size:10px;margin:5px 0'>🔗 Show Link</button>"
            full += f"<div id='linkrf_{ip_id}' style='margin:3px 0'></div>"
            full += f"<br><br><b>📍</b> {loc['city']}, {loc['country']}"
            if loc['isp']!='?': full += f"<br><b>ISP:</b> {loc['isp']}"
            if loc['org']!='?' and loc['org']!=loc['isp']: full += f"<br><b>Org:</b> {loc['org']}"
            full += f"<br><br><b>🔧</b> {info['name']}"
            if info['pid']: full += f"<br><b>PID:</b> {info['pid']}"
            if info.get('user'): full += f"<br><b>User:</b> {info['user']}"
            if info.get('exe'): full += f"<br><b>Path:</b><br>{info['exe']}"
            full += f"<br><br><b>🔌</b> {info['rport']}"
            if info['lport']: full += f" ← {info['lport']}"
            full += f" | {info['type']} | {info['status']}</div>"
            
            popup = f"<div id='p_{ip_id}'><div id='s_{ip_id}'>{short}"
            popup += f"<br><button onclick=\"document.getElementById('s_{ip_id}').style.display='none';"
            popup += f"document.getElementById('f_{ip_id}').style.display='block'\" "
            popup += "style='background:#ffa500;color:#000;border:none;padding:5px 10px;border-radius:3px;cursor:pointer;font-weight:bold;margin-top:5px'>▼ More</button></div>"
            popup += f"<div id='f_{ip_id}' style='display:none'>{full}"
            popup += f"<br><button onclick=\"document.getElementById('f_{ip_id}').style.display='none';"
            popup += f"document.getElementById('s_{ip_id}').style.display='block'\" "
            popup += "style='background:#ffa500;color:#000;border:none;padding:5px 10px;border-radius:3px;cursor:pointer;font-weight:bold;margin-top:5px'>▲ Less</button></div></div>"
            
            result.append({'lat':loc['lat'],'lon':loc['lon'],'popup':popup,'my_lat':my['lat'],'my_lon':my['lon'],'country':loc['country'],'ip':ip})
        return result

class MapWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.mapper = NetMapper()
        self.map_file = Path(__file__).parent/"net_map.html"
        self.updating = self.first = False
        self.auto_on = False
        self.interval = 20
        
        self.signal = Signal()
        self.signal.done.connect(self.apply)
        self.signal.progress.connect(lambda c,t:t>0 and(self.progress.setValue(int(c/t*100)),
                                     self.progress.setFormat(f"{c}/{t} ({int(c/t*100)}%)")))
        self.signal.notify.connect(self.notify)
        
        self.setup_ui()
        self.start_server()
        self.create_map()
        
        self.timer = QTimer()
        self.timer.timeout.connect(lambda:not self.updating and self.manual())
    
    def setup_ui(self):
        self.setWindowTitle("Network Map")
        self.resize(1200,800)
        self.setStyleSheet("""
            QMainWindow{background:#2a2a2a}
            QLabel{color:#ffa500;font-size:12px;font-weight:bold}
            QPushButton{background:#3a3a3a;color:#ffcc00;border:2px solid #ffa500;border-radius:5px;padding:5px;font-weight:bold;font-size:12px}
            QPushButton:hover{background:#4a4a4a;border-color:#ffcc00}
            QPushButton:disabled{background:#2a2a2a;color:#666;border-color:#444}
            QCheckBox{color:#ffa500;font-weight:bold;font-size:12px}
            QCheckBox::indicator{width:18px;height:18px;border:2px solid #ffa500;border-radius:3px;background:#3a3a3a}
            QCheckBox::indicator:checked{background:#ffcc00;border-color:#ffcc00}
            QLineEdit{background:#3a3a3a;color:#ffcc00;border:2px solid #ffa500;border-radius:5px;padding:4px;font-weight:bold;font-size:12px}
            QProgressBar{border:2px solid #ffa500;border-radius:5px;text-align:center;background:#2a2a2a;color:#ffcc00;font-weight:bold;font-size:11px}
            QProgressBar::chunk{background:#ffa500;border-radius:3px}
        """)
        
        self.web = QWebEngineView()
        self.web.loadFinished.connect(lambda ok:ok and QTimer.singleShot(100,self.manual))
        
        self.status = QLabel("Ready")
        self.status.setMaximumHeight(22)
        
        self.btn = QPushButton("⟳")
        self.btn.clicked.connect(self.manual)
        self.btn.setMaximumSize(40,32)
        self.btn.setToolTip("Refresh now")
        
        self.auto_cb = QCheckBox("Auto")
        self.auto_cb.stateChanged.connect(self.toggle_auto)
        self.auto_cb.setMaximumHeight(32)
        
        self.int_inp = QLineEdit("20")
        self.int_inp.setMaximumSize(45,32)
        self.int_inp.textChanged.connect(self.upd_int)
        
        self.progress = QProgressBar()
        self.progress.setMaximumHeight(20)
        self.progress.setVisible(False)
        
        c = QHBoxLayout()
        c.addWidget(self.btn)
        c.addSpacing(5)
        c.addWidget(self.auto_cb)
        c.addWidget(self.int_inp)
        c.addWidget(QLabel("s"))
        c.addSpacing(10)
        c.addWidget(self.status)
        c.addStretch()
        
        l = QVBoxLayout()
        l.addLayout(c)
        l.addWidget(self.progress)
        l.addWidget(self.web)
        l.setContentsMargins(5,3,5,3)
        l.setSpacing(3)
        
        w = QWidget()
        w.setLayout(l)
        self.setCentralWidget(w)
        
        self.tray = QSystemTrayIcon(self.style().standardIcon(self.style().SP_ComputerIcon),self)
        m = QMenu()
        m.addAction("Show",self.show)
        m.addAction("Quit",self.close)
        self.tray.setContextMenu(m)
        self.tray.show()
    
    def notify(self,title,msg):
        self.tray.isSystemTrayAvailable()and self.tray.showMessage(title,msg,QSystemTrayIcon.Information,3000)
    
    def toggle_auto(self,s):
        self.auto_on = bool(s)
        (self.timer.start(self.interval*1000)if self.auto_on else self.timer.stop())
        self.status.setText(f"Auto {'ON' if self.auto_on else 'OFF'}")
        QTimer.singleShot(500,self.manual)
    
    def upd_int(self,t):
        try:
            i = int(t)
            if i>0:
                self.interval = i
                self.auto_on and(self.timer.stop(),self.timer.start(i*1000))
        except: pass
    
    def start_server(self):
        d = str(self.map_file.parent)
        class H(SimpleHTTPRequestHandler):
            def __init__(s,*a,**k): super().__init__(*a,directory=d,**k)
            def log_message(s,*a): pass
        
        with socket.socket()as s:
            s.bind(('127.0.0.1',0))
            p = s.getsockname()[1]
        
        self.srv = HTTPServer(('127.0.0.1',p),H)
        Thread(target=self.srv.serve_forever,daemon=True).start()
        self.url = f"http://127.0.0.1:{p}"
    
    def create_map(self):
        loc = self.mapper.get_my_loc()
        m = folium.Map(location=[loc['lat'],loc['lon']],zoom_start=3,min_zoom=2,max_zoom=18,
                       tiles="CartoDB dark_matter",zoom_control=False,world_copy_jump=False,no_wrap=True)
        m.fit_bounds([[-85,-180],[85,180]])
        m.options['maxBounds']=[[-85,-180],[85,180]]
        m.options['maxBoundsViscosity']=1.0
        
        folium.CircleMarker([loc['lat'],loc['lon']],radius=10,
                           popup=f"<b>You</b><br>{loc['city']}, {loc['country']}",
                           color='#ffcc00',fill=True,fillColor='#ffcc00',fillOpacity=0.8,weight=3).add_to(m)
        
        n = m.get_name()
        js = f"""<script>
        var markers=[],lines=[];
        function updateMarkers(d){{
            markers.forEach(m=>{n}.removeLayer(m));
            lines.forEach(l=>{n}.removeLayer(l));
            markers=[];lines=[];
            d.forEach(i=>{{
                var marker = L.circleMarker([i.lat,i.lon],{{radius:6,color:'#ffa500',fillColor:'#ffa500',
                             fillOpacity:0.7,weight:2}}).bindPopup(i.popup).addTo({n});
                markers.push(marker);
                var line = L.polyline([[i.my_lat,i.my_lon],[i.lat,i.lon]],
                           {{color:'#ffa500',weight:1.5,opacity:0.5}}).addTo({n});
                lines.push(line);
            }});
        }}
        function showLink(ip,id,full){{
                var bid = full?'linkf_'+id:'link_'+id;
                var did = full?'linkrf_'+id:'linkr_'+id;
                var btn = document.getElementById(bid);
                var div = document.getElementById(did);
                if(!btn || !div) return;

                btn.disabled = true;
                btn.innerHTML = '⏳ Looking up...';

                fetch('https://dns.google/resolve?name=' + ip + '&type=PTR')
                    .then(r => r.json())
                    .then(d => {{
                        if (d.Answer && d.Answer.length > 0) {{
                            let host = d.Answer[0].data;
                            if (host.endsWith('.')) host = host.slice(0,-1);
                            div.innerHTML =
                                `<span style="color:#00ff00;font-weight:bold">🔗 ${{host}}</span>`;
                        }} else {{
                            div.innerHTML =
                                `<span style="color:#ffaa00;font-weight:bold">ℹ️ No reverse DNS (normal)</span>`;
                        }}
                        btn.style.display='none';
                    }})
                    .catch(() => {{
                        div.innerHTML =
                            `<span style="color:#ff6666">⚠️ DNS lookup blocked</span>`;
                        btn.style.display='none';
                    }});
            }}

        </script>"""
        m.get_root().html.add_child(Element(js))
        m.save(str(self.map_file))
        self.web.load(QUrl(f"{self.url}/{self.map_file.name}"))
    
    def manual(self):
        if self.updating: return
        self.updating = True
        self.status.setText("Updating...")
        self.btn.setEnabled(False)
        if not self.first:
            self.progress.setVisible(True)
            self.progress.setValue(0)
            self.first = True
        Thread(target=self.fetch,daemon=True).start()
    
    def fetch(self):
        try:
            ips,new = self.mapper.get_ips()
            locs = self.mapper.get_locs(ips,lambda c,t:self.signal.progress.emit(c,t))
            
            if new and self.first:
                countries = {}
                for loc in locs:
                    if loc['ip'] in new:
                        c = loc['country']
                        countries[c] = countries.get(c,[])+[loc['ip']]
                if countries:
                    msg = ', '.join([f"{len(ips)} from {c}"for c,ips in countries.items()])
                    self.signal.notify.emit("🔴 New IP!",msg)
            
            self.signal.done.emit(locs)
        except Exception as e:
            print(f"Error: {e}")
            self.signal.done.emit([])
    
    def apply(self,locs):
        try:
            self.web.page().runJavaScript(f"updateMarkers({json.dumps(locs)});")
            self.status.setText(f"Found: {len(locs)}")
        except: self.status.setText("Error")
        finally:
            self.btn.setEnabled(True)
            self.updating = False
            self.progress.setVisible(False)
    
    def closeEvent(self,e):
        self.srv and self.srv.shutdown()
        e.accept()

if __name__=="__main__":
    app = QApplication(sys.argv)
    win = MapWindow()
    win.show()
    sys.exit(app.exec_())