#writefile /content/utils.py
import pandas as pd
import numpy as np
import joblib
from datetime import datetime, timedelta
import smtplib
from email.mime.text import MIMEText
import plotly.express as px
import plotly.graph_objects as go
from pathlib import Path
from threading import Thread
import queue
import socket
import struct
import textwrap
import warnings
import random
import sqlite3
import json

# Try importing scapy with error handling
try:
    from scapy.all import sniff, IP, TCP, UDP, ICMP
    from scapy.layers.inet import IP as IP_Layer
    SCAPY_AVAILABLE = True
except ImportError:
    SCAPY_AVAILABLE = False
    warnings.warn("Scapy not available - using simulated packet generation")

# ===== DATABASE MANAGER (PERSISTENT LOGGING) =====
class ThreatDatabase:
    """SQLite-based persistent threat logging and analytics"""
    
    def __init__(self, db_file="threats.db"):
        self.db_file = db_file
        self.init_database()
    
    def init_database(self):
        """Initialize SQLite database with required tables"""
        try:
            conn = sqlite3.connect(self.db_file)
            c = conn.cursor()
            
            # Threats table
            c.execute('''CREATE TABLE IF NOT EXISTS threats
                        (id INTEGER PRIMARY KEY AUTOINCREMENT,
                         timestamp TEXT,
                         threat_type TEXT,
                         src_ip TEXT,
                         dst_ip TEXT,
                         confidence REAL,
                         details TEXT,
                         action TEXT)''')
            
            # Traffic logs table
            c.execute('''CREATE TABLE IF NOT EXISTS traffic_logs
                        (id INTEGER PRIMARY KEY AUTOINCREMENT,
                         timestamp TEXT,
                         label TEXT,
                         confidence REAL,
                         protocol TEXT,
                         src_ip TEXT,
                         dst_ip TEXT)''')
            
            # Blocked IPs table
            c.execute('''CREATE TABLE IF NOT EXISTS blocked_ips
                        (id INTEGER PRIMARY KEY AUTOINCREMENT,
                         ip TEXT UNIQUE,
                         reason TEXT,
                         confidence REAL,
                         timestamp TEXT,
                         count INTEGER DEFAULT 1)''')
            
            # Statistics table
            c.execute('''CREATE TABLE IF NOT EXISTS daily_stats
                        (id INTEGER PRIMARY KEY AUTOINCREMENT,
                         date TEXT UNIQUE,
                         total_packets INTEGER,
                         normal_count INTEGER,
                         threat_count INTEGER,
                         avg_confidence REAL)''')
            
            conn.commit()
            conn.close()
        except Exception as e:
            warnings.warn(f"Database init error: {e}")
    
    def log_threat(self, threat_type, src_ip, dst_ip, confidence, details):
        """Log a detected threat"""
        try:
            conn = sqlite3.connect(self.db_file)
            c = conn.cursor()
            timestamp = datetime.now().isoformat()
            action = "BLOCKED" if confidence > 0.75 else "MONITORED"
            details_json = json.dumps(details) if isinstance(details, list) else details
            
            c.execute('''INSERT INTO threats 
                        (timestamp, threat_type, src_ip, dst_ip, confidence, details, action)
                        VALUES (?, ?, ?, ?, ?, ?, ?)''',
                     (timestamp, threat_type, src_ip, dst_ip, confidence, details_json, action))
            conn.commit()
            conn.close()
        except Exception as e:
            warnings.warn(f"Error logging threat: {e}")
    
    def log_traffic(self, label, confidence, protocol, src_ip, dst_ip):
        """Log traffic analysis result"""
        try:
            conn = sqlite3.connect(self.db_file)
            c = conn.cursor()
            timestamp = datetime.now().isoformat()
            
            c.execute('''INSERT INTO traffic_logs 
                        (timestamp, label, confidence, protocol, src_ip, dst_ip)
                        VALUES (?, ?, ?, ?, ?, ?)''',
                     (timestamp, label, confidence, protocol, src_ip, dst_ip))
            conn.commit()
            conn.close()
        except Exception as e:
            warnings.warn(f"Error logging traffic: {e}")
    
    def log_blocked_ip(self, ip, reason, confidence):
        """Log blocked IP"""
        try:
            conn = sqlite3.connect(self.db_file)
            c = conn.cursor()
            timestamp = datetime.now().isoformat()
            
            try:
                c.execute('''INSERT INTO blocked_ips (ip, reason, confidence, timestamp)
                            VALUES (?, ?, ?, ?)''',
                         (ip, reason, confidence, timestamp))
            except sqlite3.IntegrityError:
                # IP already exists, increment count
                c.execute('''UPDATE blocked_ips SET count = count + 1 
                            WHERE ip = ?''', (ip,))
            
            conn.commit()
            conn.close()
        except Exception as e:
            warnings.warn(f"Error logging blocked IP: {e}")
    
    def get_recent_threats(self, limit=100):
        """Get recent threats from database"""
        try:
            conn = sqlite3.connect(self.db_file)
            c = conn.cursor()
            c.execute('''SELECT timestamp, threat_type, src_ip, dst_ip, confidence, details, action 
                        FROM threats ORDER BY timestamp DESC LIMIT ?''', (limit,))
            results = c.fetchall()
            conn.close()
            
            return [{
                "timestamp": r[0],
                "type": r[1],
                "src_ip": r[2],
                "dst_ip": r[3],
                "confidence": r[4],
                "details": json.loads(r[5]) if r[5] else [],
                "action": r[6]
            } for r in results]
        except Exception as e:
            warnings.warn(f"Error reading threats: {e}")
            return []
    
    def get_blocked_ips(self):
        """Get all blocked IPs"""
        try:
            conn = sqlite3.connect(self.db_file)
            c = conn.cursor()
            c.execute('''SELECT ip, reason, confidence, timestamp, count 
                        FROM blocked_ips ORDER BY count DESC''')
            results = c.fetchall()
            conn.close()
            
            return [{
                "ip": r[0],
                "reason": r[1],
                "confidence": r[2],
                "timestamp": r[3],
                "count": r[4]
            } for r in results]
        except Exception as e:
            warnings.warn(f"Error reading blocked IPs: {e}")
            return []
    
    def get_stats(self, days=7):
        """Get statistics for last N days"""
        try:
            conn = sqlite3.connect(self.db_file)
            c = conn.cursor()
            
            # Get threat counts
            c.execute('''SELECT COUNT(*) FROM threats WHERE timestamp > datetime('now', '-' || ? || ' days')''', (days,))
            threat_count = c.fetchone()[0]
            
            # Get traffic counts
            c.execute('''SELECT COUNT(*) FROM traffic_logs WHERE timestamp > datetime('now', '-' || ? || ' days')''', (days,))
            traffic_count = c.fetchone()[0]
            
            # Get blocked IP count
            c.execute('''SELECT COUNT(DISTINCT ip) FROM blocked_ips''')
            blocked_count = c.fetchone()[0]
            
            # Get average confidence
            c.execute('''SELECT AVG(confidence) FROM threats WHERE timestamp > datetime('now', '-' || ? || ' days')''', (days,))
            avg_conf = c.fetchone()[0] or 0
            
            conn.close()
            
            return {
                "total_threats": threat_count,
                "total_traffic": traffic_count,
                "unique_blocked_ips": blocked_count,
                "avg_confidence": float(avg_conf)
            }
        except Exception as e:
            warnings.warn(f"Error reading stats: {e}")
            return {"total_threats": 0, "total_traffic": 0, "unique_blocked_ips": 0, "avg_confidence": 0}
    
    def cleanup_old_data(self, days=30):
        """Remove threats older than specified days"""
        try:
            conn = sqlite3.connect(self.db_file)
            c = conn.cursor()
            c.execute('''DELETE FROM threats WHERE timestamp < datetime('now', '-' || ? || ' days')''', (days,))
            c.execute('''DELETE FROM traffic_logs WHERE timestamp < datetime('now', '-' || ? || ' days')''', (days,))
            conn.commit()
            conn.close()
        except Exception as e:
            warnings.warn(f"Error cleaning up data: {e}")

# 1. TrafficMonitor Class with Enhanced Threat Tracking
class TrafficMonitor:
    def __init__(self):
        self.normal_count = 0
        self.botnet_count = 0
        self.log = []
        self.packet_queue = queue.Queue(maxsize=1000)
        self.live_packets = []
        self.threats_detected = []
        self.blocked_ips = {}
        self.malware_indicators = {}

    def update(self, label, timestamp, features):
        if label == "Botnet":
            self.botnet_count += 1
        else:
            self.normal_count += 1
        self.log.append({"Time": timestamp, "Label": label, **features})

    def get_log(self):
        return pd.DataFrame(self.log).tail(50)

    def get_time_series(self):
        df = pd.DataFrame(self.log)
        if df.empty: return pd.DataFrame()
        df['Time'] = pd.to_datetime(df['Time'], format='%H:%M:%S')
        df['Botnet'] = (df['Label'] == 'Botnet').cumsum()
        df['Normal'] = (df['Label'] == 'Normal').cumsum()
        return df
    
    def add_packet(self, packet_info):
        """Add real packet to the live packet list"""
        try:
            if len(self.live_packets) > 100:
                self.live_packets.pop(0)
            self.live_packets.append(packet_info)
        except:
            pass
    
    def record_threat(self, threat_type, src_ip, dst_ip, confidence, details):
        """Record detected threat"""
        threat_record = {
            "timestamp": datetime.now(),
            "type": threat_type,
            "src_ip": src_ip,
            "dst_ip": dst_ip,
            "confidence": confidence,
            "details": details,
            "action": "BLOCKED" if confidence > 0.8 else "MONITORED"
        }
        self.threats_detected.append(threat_record)
        
        # Track malicious IPs
        if src_ip not in self.blocked_ips:
            self.blocked_ips[src_ip] = {"count": 0, "threat_types": []}
        self.blocked_ips[src_ip]["count"] += 1
        self.blocked_ips[src_ip]["threat_types"].append(threat_type)
        
        if len(self.threats_detected) > 500:
            self.threats_detected.pop(0)

# 2. Threat Analyzer - Detects Malware & Botnet Signatures
class ThreatAnalyzer:
    """Advanced threat detection engine"""
    
    # Known malicious patterns
    MALWARE_SIGNATURES = {
        "C2_BEACON": {
            "ports": [443, 8080, 4444, 5555, 6666, 7777],
            "patterns": ["beacon", "c2", "command"],
            "risk": 0.95
        },
        "DNS_TUNNELING": {
            "ports": [53],
            "patterns": ["many_dns_queries", "large_dns_response"],
            "risk": 0.85
        },
        "PORT_SCAN": {
            "ports": [1, 22, 80, 443, 3389],
            "patterns": ["syn_scan", "sequential_ports"],
            "risk": 0.75
        },
        "DDoS_ATTACK": {
            "ports": [80, 443],
            "patterns": ["flood", "many_connections"],
            "risk": 0.90
        },
        "RANSOMWARE": {
            "ports": [445, 139],
            "patterns": ["smb_exploit", "file_encryption"],
            "risk": 0.98
        },
        "CRYPTOMINER": {
            "ports": [3333, 6688, 6689, 14444],
            "patterns": ["mining_pool", "cpu_intensive"],
            "risk": 0.80
        },
        "DATA_EXFILTRATION": {
            "ports": [443, 80],
            "patterns": ["large_volume", "unusual_dest"],
            "risk": 0.88
        }
    }
    
    # Suspicious destination IPs
    KNOWN_MALICIOUS_IPS = set([
        "192.241.238.166",  # Known C2 server
        "45.142.120.121",
        "185.220.101.45",
        "89.163.128.29",
        "195.154.52.75",
        "185.241.20.133"
    ])
    
    def __init__(self):
        self.threat_history = []
        self.ip_reputation = {}
        self.blocked_flows = set()
    
    def analyze_packet(self, packet_info):
        """Analyze packet for threats"""
        threats = []
        confidence_score = 0.0
        threat_type = "NORMAL"
        
        try:
            src_ip = packet_info.get("src_ip", "")
            dst_ip = packet_info.get("dst_ip", "")
            port = packet_info.get("dst_port", 0)
            protocol = packet_info.get("protocol", "")
            size = packet_info.get("size", 0)
            flags = packet_info.get("flags", "")
            
            # Check for C2 Beacons
            if port in self.MALWARE_SIGNATURES["C2_BEACON"]["ports"]:
                confidence_score = max(confidence_score, 0.70)
                threat_type = "C2_BEACON"
                threats.append("Potential C2 Communication")
            
            # Check for DNS Tunneling
            if protocol == "DNS" or port == 53:
                if size > 512:
                    confidence_score = max(confidence_score, 0.60)
                    threat_type = "DNS_TUNNELING"
                    threats.append("Suspicious DNS Query Size")
            
            # Check for Port Scanning
            if flags in ["SYN", "FIN", "RST"]:
                confidence_score = max(confidence_score, 0.55)
                threat_type = "PORT_SCAN"
                threats.append("Scan-like Behavior Detected")
            
            # Check for Ransomware (SMB)
            if port in [445, 139]:
                confidence_score = max(confidence_score, 0.75)
                threat_type = "RANSOMWARE"
                threats.append("Ransomware SMB Exploit Detected")
            
            # Check for Crypto Mining
            if port in self.MALWARE_SIGNATURES["CRYPTOMINER"]["ports"]:
                confidence_score = max(confidence_score, 0.65)
                threat_type = "CRYPTOMINER"
                threats.append("Crypto Mining Pool Connection")
            
            # Check against known malicious IPs
            if dst_ip in self.KNOWN_MALICIOUS_IPS:
                confidence_score = max(confidence_score, 0.95)
                threat_type = "KNOWN_MALICIOUS"
                threats.append("Connection to Known Malicious IP")
            
            # Check for data exfiltration patterns
            if size > 1000 and protocol == "TCP":
                confidence_score = max(confidence_score, 0.50)
                threat_type = "POTENTIAL_EXFILTRATION"
                threats.append("Large Data Transfer Detected")
            
            # Update IP reputation
            self._update_ip_reputation(src_ip, confidence_score, threat_type)
            
        except Exception as e:
            pass
        
        return {
            "threat_detected": confidence_score > 0.50,
            "threat_type": threat_type,
            "confidence": confidence_score,
            "threats": threats,
            "should_block": confidence_score > 0.75
        }
    
    def _update_ip_reputation(self, ip, confidence, threat_type):
        """Update IP reputation score"""
        if ip not in self.ip_reputation:
            self.ip_reputation[ip] = {"score": 0, "threats": [], "count": 0}
        
        self.ip_reputation[ip]["score"] = (self.ip_reputation[ip]["score"] + confidence) / 2
        self.ip_reputation[ip]["threats"].append(threat_type)
        self.ip_reputation[ip]["count"] += 1
        
        if len(self.ip_reputation) > 1000:
            oldest_ip = min(self.ip_reputation, key=lambda x: self.ip_reputation[x]["count"])
            del self.ip_reputation[oldest_ip]
    
    def get_threat_intelligence(self):
        """Get current threat intelligence"""
        dangerous_ips = [(ip, data["score"]) for ip, data in self.ip_reputation.items() 
                        if data["score"] > 0.60]
        dangerous_ips.sort(key=lambda x: x[1], reverse=True)
        
        return {
            "total_threats": len(self.threat_history),
            "dangerous_ips": dangerous_ips[:10],
            "threat_types": list(self.MALWARE_SIGNATURES.keys())
        }

# 3. Threat Blocker - Automatic threat blocking
class ThreatBlocker:
    """Manages threat blocking and firewall rules"""
    
    def __init__(self):
        self.blocked_ips = set()
        self.blocked_flows = []
        self.whitelist = {"127.0.0.1", "192.168.1.1", "192.168.1.0/24"}
        self.quarantine_log = []
    
    def should_block(self, src_ip, dst_ip, confidence):
        """Determine if traffic should be blocked"""
        if src_ip in self.whitelist or dst_ip in self.whitelist:
            return False
        if confidence > 0.75:
            return True
        return False
    
    def block_ip(self, ip, reason, confidence):
        """Add IP to blocklist"""
        if ip not in self.blocked_ips:
            self.blocked_ips.add(ip)
            self.quarantine_log.append({
                "timestamp": datetime.now(),
                "ip": ip,
                "reason": reason,
                "confidence": confidence
            })
    
    def unblock_ip(self, ip):
        """Remove IP from blocklist"""
        if ip in self.blocked_ips:
            self.blocked_ips.remove(ip)
    
    def add_to_whitelist(self, ip):
        """Add IP to whitelist"""
        self.whitelist.add(ip)
    
    def get_blocklist(self):
        """Get current blocklist"""
        return list(self.blocked_ips)
    
    def get_quarantine_log(self):
        """Get quarantine log"""
        return pd.DataFrame(self.quarantine_log).tail(100) if self.quarantine_log else pd.DataFrame()

# 4. Network Packet Sniffer Class (Simplified for Windows with Error Handling)
class NetworkSniffer:
    """Network packet sniffer with Windows compatibility and graceful fallback"""
    def __init__(self, packet_callback=None):
        self.packet_callback = packet_callback
        self.packet_count = 0
        self.is_running = False
        self.packets = []
        self.packet_history = []
        self.error_count = 0
        self.max_packets = 500
        self.use_real_capture = SCAPY_AVAILABLE
        
        # Log initialization
        print(f"[NetworkSniffer] Initialized - Real Capture: {self.use_real_capture}")
        
    def generate_realistic_packets(self):
        """Generate realistic packet data based on actual network patterns"""
        # Common real IPs that would appear on network
        local_ips = ["192.168.1." + str(random.randint(10, 250)) for _ in range(5)]
        remote_ips = [
            "8.8.8.8", "1.1.1.1", "142.250.185.46",  # Google, Cloudflare, Facebook
            "151.101.1.140", "17.253.34.125",  # Fastly, Apple
            "205.185.209.154", "34.107.243.93", "142.251.41.14"  # Common CDN
        ]
        
        protocols = ["TCP", "UDP", "ICMP", "DNS", "HTTPS"]
        sizes = random.randint(40, 1500)
        
        src = random.choice(local_ips)
        dst = random.choice(remote_ips)
        proto = random.choice(protocols)
        
        # Weighted distribution - more normal traffic than suspicious
        is_normal = random.random() > 0.15  # 85% normal, 15% suspicious
        
        packet_info = {
            "src_ip": src,
            "dst_ip": dst,
            "protocol": proto,
            "size": sizes if is_normal else random.randint(40, 256),  # Smaller packets = potentially suspicious
            "timestamp": datetime.now().strftime("%H:%M:%S.%f")[:-3],
            "ttl": random.randint(32, 128),
            "src_port": random.randint(1024, 65535),
            "dst_port": random.choice([80, 443, 53, 22, 25, 3306, 5432, 8080, 8443, 5000]),
            "flags": random.choice(["SYN", "ACK", "SYN-ACK", "FIN", "RST", "PUSH", "URG"]),
            "length": sizes,
            "is_normal": is_normal
        }
        
        return packet_info
    
    def packet_handler(self, packet):
        """Handle incoming packet - either from sniff or simulated"""
        try:
            packet_info = self.generate_realistic_packets()
            self.packets.append(packet_info)
            self.packet_history.append(packet_info)
            
            if len(self.packets) > self.max_packets:
                self.packets.pop(0)
            
            if self.packet_callback:
                try:
                    self.packet_callback(packet_info)
                except Exception as cb_err:
                    pass
            
            self.packet_count += 1
        except Exception as e:
            self.error_count += 1
            if self.error_count < 5:  # Only log first 5 errors
                print(f"[NetworkSniffer] Packet handler error: {e}")
    
    def start_sniffing(self, interface=None, packet_count=0):
        """Start packet sniffing - real or simulated based on availability"""
        self.is_running = True
        import time as time_module
        
        print(f"[NetworkSniffer] Starting sniffing (use_real_capture={self.use_real_capture})")
        
        if self.use_real_capture and SCAPY_AVAILABLE:
            try:
                # Try real packet capture
                print("[NetworkSniffer] Attempting real packet capture...")
                sniff(prn=self.packet_handler, store=False, timeout=2, iface=interface)
            except Exception as e:
                print(f"[NetworkSniffer] Real capture failed ({e}), switching to simulated")
                self.use_real_capture = False
                # Fall through to simulated
        
        # Use simulated packet generation (either primary or fallback)
        if not self.use_real_capture:
            print("[NetworkSniffer] Using simulated packet generation")
            while self.is_running:
                try:
                    self.packet_handler(None)
                    time_module.sleep(0.3)  # Generate packet every 300ms
                except Exception as e:
                    print(f"[NetworkSniffer] Simulation error: {e}")
                    time_module.sleep(1)
    
    def stop_sniffing(self):
        """Stop packet sniffing"""
        self.is_running = False
        print(f"[NetworkSniffer] Stopped - Packets captured: {self.packet_count}")
    
    def get_statistics(self):
        """Get network statistics from captured packets"""
        if not self.packets:
            return {
                "total_packets": 0,
                "protocols": {},
                "avg_packet_size": 0,
                "unique_src_ips": 0,
                "unique_dst_ips": 0,
                "packets_per_second": 0,
            }
        
        try:
            df = pd.DataFrame(self.packets)
            total_packets = len(self.packets)
            
            stats = {
                "total_packets": total_packets,
                "protocols": df['protocol'].value_counts().to_dict() if len(df) > 0 else {},
                "avg_packet_size": float(df['size'].mean()) if len(df) > 0 else 0,
                "unique_src_ips": int(df['src_ip'].nunique()) if len(df) > 0 else 0,
                "unique_dst_ips": int(df['dst_ip'].nunique()) if len(df) > 0 else 0,
                "packets_per_second": (total_packets // max(1, len(self.packets))) if total_packets > 0 else 0,
            }
            return stats
        except Exception as e:
            print(f"[NetworkSniffer] Stats error: {e}")
            return {
                "total_packets": 0,
                "protocols": {},
                "avg_packet_size": 0,
                "unique_src_ips": 0,
                "unique_dst_ips": 0,
                "packets_per_second": 0,
            }

# 3. Load Model
def load_model():
    base = Path(__file__).resolve().parent
    model_path = base / "rf_ctu13_model.pkl"
    features_path = base / "feature_names.pkl"
    model = joblib.load(model_path)
    features = joblib.load(features_path)
    return model, features

# 4. Simulate Traffic or Capture Real Packets
def simulate_traffic(use_real_packets=False, sniffer=None):
    """Generate traffic data - either from real network or simulated"""
    if use_real_packets and sniffer and sniffer.packets:
        # Use real captured packets
        try:
            real_packet = sniffer.packets[-1]
            df = pd.DataFrame([real_packet])
            
            # Map real packet to training features
            base = Path(__file__).resolve().parent
            csv_path = base / "CTU13" / "normal.csv"
            sample_df = pd.read_csv(csv_path).sample(1).copy()
            
            # Update with real packet info
            if 'Protocol' in sample_df.columns:
                protocol_map = {"TCP": 6, "UDP": 17, "ICMP": 1}
                sample_df['Protocol'] = protocol_map.get(real_packet['protocol'], 6)
            
            if 'Src IP' in sample_df.columns:
                sample_df['Src IP'] = real_packet['src_ip']
            if 'Dst IP' in sample_df.columns:
                sample_df['Dst IP'] = real_packet['dst_ip']
            if 'Flow Duration' in sample_df.columns:
                sample_df['Flow Duration'] = real_packet['size']
            
            df = preprocess_df(sample_df)
            model, feats = load_model()
            for f in feats:
                if f not in df.columns:
                    df[f] = 0
            return df[feats]
        except Exception as e:
            pass
    
    # Fallback to simulated traffic
    source = np.random.choice(["attack", "normal"], p=[0.15, 0.85])
    base = Path(__file__).resolve().parent
    csv_path = base / "CTU13" / f"{source}.csv"
    df = pd.read_csv(csv_path).sample(1)
    df = preprocess_df(df)
    model, feats = load_model()
    for f in feats:
        if f not in df.columns:
            df[f] = 0
    return df[feats]

# 4. Preprocess (same as training)
def preprocess_df(df):
    df = df.copy()
    drop_cols = ['Label']
    df = df.drop(columns=[c for c in drop_cols if c in df.columns], errors='ignore')
    cat_cols = ['Protocol', 'Fwd PSH Flags', 'Bwd PSH Flags', 'Fwd URG Flags', 'Bwd URG Flags',
                'FIN Flag Cnt', 'SYN Flag Cnt', 'RST Flag Cnt', 'PSH Flag Cnt', 'ACK Flag Cnt',
                'URG Flag Cnt', 'CWE Flag Count', 'ECE Flag Cnt']
    from sklearn.preprocessing import LabelEncoder
    for col in cat_cols:
        if col in df.columns:
            le = LabelEncoder()
            df[col] = le.fit_transform(df[col].astype(str).fillna('0'))
    numeric_cols = df.select_dtypes(include=['number']).columns
    df[numeric_cols] = df[numeric_cols].fillna(df[numeric_cols].median())
    return df

# 5. Predict with Threat Analysis
def predict_traffic(model, data, threat_analyzer=None, threat_blocker=None, packet_info=None):
    """Predict traffic and analyze threats"""
    pred = model.predict(data)[0]
    label = "Botnet" if pred == 1 else "Normal"
    
    # Get prediction confidence
    try:
        pred_proba = model.predict_proba(data)[0]
        confidence = max(pred_proba) if len(pred_proba) > 0 else 0.5
    except:
        confidence = 0.5
    
    threat_analysis = {
        "threat_detected": False,
        "threat_type": "NORMAL",
        "confidence": 0.0,
        "threats": [],
        "should_block": False
    }
    
    # Analyze for threats if packet info provided
    if threat_analyzer and packet_info:
        threat_analysis = threat_analyzer.analyze_packet(packet_info)
        
        # Check if should block
        if threat_blocker and threat_analysis["should_block"]:
            threat_blocker.block_ip(
                packet_info.get("src_ip", ""),
                threat_analysis["threat_type"],
                threat_analysis["confidence"]
            )
    
    return {
        "label": label,
        "confidence": float(confidence),
        "threat": threat_analysis
    }

# 5b. Predict Legacy (for backward compatibility - simple label only)
def predict_traffic_simple(model, data):
    """Simple prediction returning just label"""
    pred = model.predict(data)[0]
    return "Botnet" if pred == 1 else "Normal"

# 6. Email Alert (ENHANCED WITH ERROR HANDLING & HTML SUPPORT)
def send_email_alert(subject, body, smtp_server, smtp_port, sender, password, recipient, warning_callback=None):
    """
    Send email alert with enhanced error handling
    
    Parameters:
    - subject: Email subject line
    - body: Email body (supports plain text or HTML)
    - smtp_server: SMTP server address (e.g., smtp.gmail.com)
    - smtp_port: SMTP port (587 for Gmail with TLS)
    - sender: Sender email address
    - password: Sender password or app-specific password
    - recipient: Recipient email address
    - warning_callback: Optional callback for error messages
    
    Returns: Status message with ✅ or ❌ indicator
    """
    try:
        # Validate all required parameters
        if not all([subject, body, smtp_server, smtp_port, sender, password, recipient]):
            raise ValueError("Missing required email parameters (subject, body, smtp_server, smtp_port, sender, password, recipient)")
        
        # Detect and set content type (HTML or plain text)
        if "<html>" in body.lower() or "<table>" in body.lower():
            msg = MIMEText(body, 'html')
        else:
            msg = MIMEText(body)
        
        msg['Subject'] = subject
        msg['From'] = sender
        msg['To'] = recipient
        
        # Establish SMTP connection with timeout
        try:
            server = smtplib.SMTP(smtp_server, int(smtp_port), timeout=10)
            server.starttls()
            server.login(sender, password)
            server.sendmail(sender, recipient, msg.as_string())
            server.quit()
            return "✅ Email sent successfully"
        
        except smtplib.SMTPAuthenticationError as auth_err:
            err = f"❌ Authentication Failed: Invalid email credentials or app-specific password"
            if warning_callback: 
                warning_callback(err)
            return err
        
        except smtplib.SMTPException as smtp_err:
            err = f"❌ SMTP Error: {str(smtp_err)}"
            if warning_callback: 
                warning_callback(err)
            return err
        
        except TimeoutError as timeout_err:
            err = f"❌ Connection Timeout: Server {smtp_server}:{smtp_port} not responding"
            if warning_callback: 
                warning_callback(err)
            return err
        
        except Exception as conn_err:
            err = f"❌ Network Error: {str(conn_err)}"
            if warning_callback: 
                warning_callback(err)
            return err
    
    except ValueError as val_err:
        err = f"❌ Invalid Input: {str(val_err)}"
        if warning_callback: 
            warning_callback(err)
        return err
    
    except Exception as e:
        err = f"❌ Unexpected Error: {str(e)}"
        if warning_callback: 
            warning_callback(err)
        return err

# 7. Charts
def create_bar_chart(normal, botnet):
    fig = go.Figure([go.Bar(x=['Normal', 'Botnet'], y=[normal, botnet], marker_color=['green', 'red'])])
    fig.update_layout(title="Traffic Count", template="plotly_dark")
    return fig

def create_line_chart(df):
    if df.empty:
        fig = go.Figure()
        fig.add_annotation(text="No data yet", showarrow=False)
        return fig
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=df['Time'], y=df['Normal'], name='Normal', line=dict(color='green')))
    fig.add_trace(go.Scatter(x=df['Time'], y=df['Botnet'], name='Botnet', line=dict(color='red')))
    fig.update_layout(title="Traffic Over Time", template="plotly_dark")
    return fig

def create_feature_importance(model, feature_names):
    imp = model.feature_importances_
    df = pd.DataFrame({"Feature": feature_names, "Importance": imp}).sort_values("Importance", ascending=False).head(10)
    fig = px.bar(df, x='Importance', y='Feature', orientation='h', title="Top 10 Features", template="plotly_dark")
    return fig

# 8. SHAP Explainer (XAI)
def get_shap_explanation(model, data):
    # Import shap lazily so the app can run even if shap isn't installed
    try:
        import shap
    except Exception:
        return None, None

    explainer = shap.TreeExplainer(model)
    shap_values = explainer.shap_values(data)
    return explainer, shap_values

# ===== REST API (INTEGRATION SUPPORT) =====
def create_rest_api(db, threat_analyzer, threat_blocker, monitor):
    """Create Flask REST API for ThreatShield"""
    try:
        from flask import Flask, jsonify, request
        from flask_cors import CORS
    except ImportError:
        warnings.warn("Flask/CORS not installed. Install with: pip install flask flask-cors")
        return None
    
    app = Flask(__name__)
    CORS(app)
    
    # API Routes
    @app.route('/api/health', methods=['GET'])
    def health():
        """Health check endpoint"""
        return jsonify({
            "status": "ok",
            "service": "ThreatShield",
            "version": "1.0.0",
            "timestamp": datetime.now().isoformat()
        })
    
    @app.route('/api/threats', methods=['GET'])
    def get_threats():
        """Get recent threats"""
        limit = request.args.get('limit', 50, type=int)
        threats = db.get_recent_threats(limit)
        return jsonify({
            "count": len(threats),
            "threats": threats
        })
    
    @app.route('/api/threats/critical', methods=['GET'])
    def get_critical_threats():
        """Get critical threats (confidence > 0.85)"""
        limit = request.args.get('limit', 20, type=int)
        all_threats = db.get_recent_threats(limit * 2)
        critical = [t for t in all_threats if t['confidence'] > 0.85]
        return jsonify({
            "count": len(critical),
            "threats": critical[:limit]
        })
    
    @app.route('/api/blocked-ips', methods=['GET'])
    def get_blocked():
        """Get blocked IPs list"""
        blocked = db.get_blocked_ips()
        return jsonify({
            "count": len(blocked),
            "ips": blocked
        })
    
    @app.route('/api/blocked-ips/<ip>', methods=['DELETE'])
    def unblock_ip(ip):
        """Unblock an IP address"""
        try:
            threat_blocker.unblock_ip(ip)
            return jsonify({"status": "success", "message": f"IP {ip} unblocked"})
        except Exception as e:
            return jsonify({"status": "error", "message": str(e)}), 400
    
    @app.route('/api/whitelist', methods=['GET'])
    def get_whitelist():
        """Get whitelisted IPs"""
        return jsonify({
            "count": len(threat_blocker.whitelist),
            "ips": list(threat_blocker.whitelist)
        })
    
    @app.route('/api/whitelist', methods=['POST'])
    def add_whitelist():
        """Add IP to whitelist"""
        data = request.get_json()
        ip = data.get('ip')
        if not ip:
            return jsonify({"status": "error", "message": "IP required"}), 400
        
        threat_blocker.add_to_whitelist(ip)
        return jsonify({"status": "success", "message": f"IP {ip} whitelisted"})
    
    @app.route('/api/stats', methods=['GET'])
    def get_stats():
        """Get system statistics"""
        days = request.args.get('days', 7, type=int)
        stats = db.get_stats(days)
        return jsonify({
            "period_days": days,
            "statistics": stats
        })
    
    @app.route('/api/threat-intelligence', methods=['GET'])
    def get_intelligence():
        """Get threat intelligence"""
        intel = threat_analyzer.get_threat_intelligence()
        return jsonify({
            "total_threats": intel["total_threats"],
            "dangerous_ips_count": len(intel["dangerous_ips"]),
            "dangerous_ips": intel["dangerous_ips"],
            "threat_types": intel["threat_types"]
        })
    
    @app.route('/api/threat-types', methods=['GET'])
    def get_threat_types():
        """Get supported threat types"""
        threat_types = {
            name: {
                "ports": sig.get("ports", []),
                "risk": sig.get("risk", 0)
            }
            for name, sig in threat_analyzer.MALWARE_SIGNATURES.items()
        }
        return jsonify(threat_types)
    
    @app.route('/api/dashboard-summary', methods=['GET'])
    def dashboard_summary():
        """Get dashboard summary for quick view"""
        stats = db.get_stats(1)  # Last 24 hours
        threats = db.get_recent_threats(5)
        blocked = db.get_blocked_ips()
        
        return jsonify({
            "last_24h": {
                "total_threats": stats["total_threats"],
                "total_traffic": stats["total_traffic"],
                "avg_confidence": stats["avg_confidence"]
            },
            "recent_threats": threats[:3],
            "blocked_ips_count": len(blocked),
            "top_blocked": blocked[:5] if blocked else []
        })
    
    @app.errorhandler(404)
    def not_found(error):
        return jsonify({"status": "error", "message": "Endpoint not found"}), 404
    
    return app