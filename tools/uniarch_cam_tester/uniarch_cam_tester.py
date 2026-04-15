#!/usr/bin/env python3
import os, asyncio, ipaddress, re, threading, time, tkinter as tk
from tkinter import ttk, messagebox
from urllib.parse import quote

import cv2
import numpy as np
from PIL import Image, ImageTk

# Help OpenCV/FFmpeg be stable on RTSP
os.environ.setdefault(
    "OPENCV_FFMPEG_CAPTURE_OPTIONS",
    "rtsp_transport;tcp|stimeout;5000000|max_delay;500000"
)

try:
    from wsdiscovery.discovery import ThreadedWSDiscovery
except Exception:
    ThreadedWSDiscovery = None

try:
    import onvif
    from onvif import ONVIFCamera
except Exception:
    onvif = None
    ONVIFCamera = None

APP_VERSION = "v3.0 (continuous PTZ hold + controls beside video)"
APP_TITLE = f"Uniarch IP Cam Test (Discover + RTSP + PTZ) — {APP_VERSION}"

DEFAULT_RTSP_MAIN = "/media/video1"
DEFAULT_RTSP_SUB  = "/media/video2"

# Fixed video box (prevents resize/grow loops)
VIDEO_W = 700
VIDEO_H = 394

# UI redraw rate (keeps CPU reasonable and avoids “flashing”)
UI_FPS = 12
UI_DT_MS = int(1000 / UI_FPS)

# PTZ hold-repeat interval (ms) — keeps movement alive for picky cameras
PTZ_HOLD_REPEAT_MS = 250

def get_local_subnets():
    return ["192.168.1.0/24", "192.168.0.0/24", "10.0.0.0/24"]

def extract_ip_from_xaddr(xaddr: str):
    m = re.search(r"//(\d+\.\d+\.\d+\.\d+)", xaddr)
    return m.group(1) if m else None

def find_wsdl_dir():
    """
    Prefer project-local wsdl first:
      ~/uniarch_cam_test/wsdl/devicemgmt.wsdl  (flat)
    Fallback to site-packages if it exists.
    """
    candidates = []
    candidates.append(os.path.join(os.path.dirname(__file__), "wsdl"))
    if onvif is not None:
        candidates.append(os.path.join(os.path.dirname(onvif.__file__), "wsdl"))

    for d in candidates:
        flat = os.path.join(d, "devicemgmt.wsdl")
        tree = os.path.join(d, "ver10", "device", "wsdl", "devicemgmt.wsdl")
        if os.path.isdir(d) and (os.path.exists(flat) or os.path.exists(tree)):
            mode = "flat" if os.path.exists(flat) else "tree"
            return d, True, f"WSDL ok ({mode}) at {d}"
    return candidates[0], False, f"WSDL missing. Expected devicemgmt.wsdl under: {candidates}"

async def tcp_port_open(ip: str, port: int, timeout_s: float = 0.25) -> bool:
    try:
        fut = asyncio.open_connection(ip, port)
        reader, writer = await asyncio.wait_for(fut, timeout=timeout_s)
        writer.close()
        try:
            await writer.wait_closed()
        except Exception:
            pass
        return True
    except Exception:
        return False

async def scan_subnet_for_camera_ips(cidr: str, ports=(80, 554), concurrency=250):
    net = ipaddress.ip_network(cidr, strict=False)
    sem = asyncio.Semaphore(concurrency)
    found = []
    async def check(ip):
        async with sem:
            ip_s = str(ip)
            for p in ports:
                if await tcp_port_open(ip_s, p):
                    found.append(ip_s); return
    tasks = [asyncio.create_task(check(ip)) for ip in net.hosts()]
    await asyncio.gather(*tasks, return_exceptions=True)
    return sorted(set(found), key=lambda s: tuple(int(x) for x in s.split(".")))

def onvif_discover(timeout_s=3.0):
    if ThreadedWSDiscovery is None:
        return []
    wsd = ThreadedWSDiscovery()
    wsd.start()
    try:
        services = wsd.searchServices(timeout=timeout_s)
        results = []
        for s in services:
            xaddrs = getattr(s, "getXAddrs", None)
            if callable(xaddrs):
                for x in s.getXAddrs():
                    ip = extract_ip_from_xaddr(x)
                    if ip:
                        results.append((ip, x))
        return sorted(list(set(results)), key=lambda t: tuple(int(x) for x in t[0].split(".")))
    finally:
        try: wsd.stop()
        except Exception: pass

class App(tk.Tk):
    def __init__(self):
        super().__init__()
        print(APP_TITLE, flush=True)

        # XRDP tends to misbehave with scaling; keep it stable
        try: self.tk.call("tk", "scaling", 1.0)
        except Exception: pass

        self.title(APP_TITLE)
        self.geometry("1240x680")
        self.update_idletasks()
        w, h = self.winfo_width(), self.winfo_height()
        self.minsize(w, h); self.maxsize(w, h)
        self.resizable(False, False)

        self.cap = None
        self.stream_running = False
        self.stream_thread = None
        self.frame_lock = threading.Lock()
        self.latest_frame_rgb = None
        self._imgtk = None
        self._canvas_img_id = None

        self.onvif_ptz = None
        self.onvif_profile = None
        self.onvif_status = tk.StringVar(value="PTZ: not connected")

        self.scan_cidr = tk.StringVar(value="192.168.1.0/24")
        self.cam_ip = tk.StringVar(value="")
        self.rtsp_path = tk.StringVar(value=DEFAULT_RTSP_MAIN)
        self.username = tk.StringVar(value="admin")
        self.password = tk.StringVar(value="")
        self.onvif_port = tk.IntVar(value=80)

        self.ptz_speed = tk.DoubleVar(value=0.6)
        self.status = tk.StringVar(value="Ready.")

        # PTZ continuous hold state
        self._ptz_hold_active = False
        self._ptz_hold_vec = (0.0, 0.0, 0.0)  # pan, tilt, zoom
        self._ptz_hold_job = None

        self.build_ui()
        self.after(UI_DT_MS, self.ui_draw_loop)

    def log(self, msg): self.status.set(msg); self.update_idletasks()

    def build_ui(self):
        root = ttk.Frame(self, padding=10); root.pack(fill=tk.BOTH, expand=True)

        top = ttk.Frame(root); top.pack(fill=tk.X)
        ttk.Label(top, text="Scan subnet (CIDR):").grid(row=0, column=0, sticky="w")
        ttk.Combobox(top, textvariable=self.scan_cidr, width=18, values=get_local_subnets()).grid(row=0, column=1, padx=6, sticky="w")
        ttk.Button(top, text="Discover (ONVIF)", command=self.discover_onvif).grid(row=0, column=2, padx=6)
        ttk.Button(top, text="Scan (fallback)", command=self.scan_fallback).grid(row=0, column=3, padx=6)

        ttk.Label(top, text="Camera IP:").grid(row=0, column=4, padx=(20,0), sticky="e")
        ttk.Entry(top, textvariable=self.cam_ip, width=16).grid(row=0, column=5, padx=6, sticky="w")

        ttk.Label(top, text="User:").grid(row=1, column=0, sticky="w", pady=(8,0))
        ttk.Entry(top, textvariable=self.username, width=16).grid(row=1, column=1, sticky="w", pady=(8,0))

        ttk.Label(top, text="Pass:").grid(row=1, column=2, sticky="e", pady=(8,0))
        ttk.Entry(top, textvariable=self.password, show="*", width=16).grid(row=1, column=3, sticky="w", pady=(8,0))

        ttk.Label(top, text="RTSP path:").grid(row=1, column=4, sticky="e", pady=(8,0))
        ttk.Combobox(top, textvariable=self.rtsp_path, width=18, values=[DEFAULT_RTSP_MAIN, DEFAULT_RTSP_SUB]).grid(row=1, column=5, sticky="w", pady=(8,0))

        ttk.Button(top, text="Connect Stream", command=self.connect_stream).grid(row=1, column=6, padx=10, pady=(8,0))
        ttk.Button(top, text="Disconnect", command=self.disconnect_stream).grid(row=1, column=7, padx=6, pady=(8,0))

        main = ttk.Frame(root); main.pack(fill=tk.BOTH, expand=True, pady=(10,0))

        left = ttk.Frame(main, width=280); left.grid(row=0, column=0, sticky="ns"); left.grid_propagate(False)
        ttk.Label(left, text="Found devices (click to set IP):").pack(anchor="w")
        self.listbox = tk.Listbox(left); self.listbox.pack(fill=tk.BOTH, expand=True, pady=6)
        self.listbox.bind("<<ListboxSelect>>", self.on_select_device)

        center = ttk.Frame(main, width=VIDEO_W, height=VIDEO_H); center.grid(row=0, column=1, padx=(10,10), sticky="n"); center.grid_propagate(False)
        self.video_canvas = tk.Canvas(center, width=VIDEO_W, height=VIDEO_H, bg="black", highlightthickness=0)
        self.video_canvas.pack()
        self._canvas_img_id = self.video_canvas.create_image(VIDEO_W//2, VIDEO_H//2, anchor="center")

        right = ttk.LabelFrame(main, text="Camera Controls (ONVIF PTZ)")
        right.grid(row=0, column=2, sticky="nsew"); right.configure(width=320); right.grid_propagate(False)

        ttk.Label(right, textvariable=self.onvif_status, wraplength=300).grid(row=0, column=0, columnspan=3, sticky="w", padx=8, pady=(8,4))
        ttk.Label(right, text="ONVIF Port:").grid(row=1, column=0, sticky="e", padx=8, pady=4)
        ttk.Entry(right, textvariable=self.onvif_port, width=6).grid(row=1, column=1, sticky="w", pady=4)
        ttk.Button(right, text="Connect", command=self.connect_onvif).grid(row=1, column=2, padx=8, pady=4, sticky="e")

        ttk.Button(right, text="STOP", command=self.ptz_stop_all).grid(row=2, column=2, padx=8, pady=(2,8), sticky="e")
        ttk.Label(right, text="Speed:").grid(row=2, column=0, sticky="e", padx=8, pady=(2,8))
        ttk.Scale(right, from_=0.1, to=1.0, orient="horizontal", variable=self.ptz_speed).grid(row=2, column=1, sticky="we", pady=(2,8))

        ttk.Label(right, text="Tip: Hold a button to move continuously. Release to stop.", wraplength=300)\
            .grid(row=3, column=0, columnspan=3, sticky="w", padx=8, pady=(0,6))

        pad = ttk.LabelFrame(right, text="Move (hold = continuous)")
        pad.grid(row=4, column=0, columnspan=3, padx=8, pady=(6,6), sticky="we")

        up_btn    = ttk.Button(pad, text="▲ Up", width=10)
        left_btn  = ttk.Button(pad, text="◀ Left", width=10)
        right_btn = ttk.Button(pad, text="▶ Right", width=10)
        down_btn  = ttk.Button(pad, text="▼ Down", width=10)

        up_btn.grid(row=0, column=1, padx=5, pady=5)
        left_btn.grid(row=1, column=0, padx=5, pady=5)
        right_btn.grid(row=1, column=2, padx=5, pady=5)
        down_btn.grid(row=2, column=1, padx=5, pady=5)

        self.bind_hold_button(up_btn,    pan=0,  tilt=+1, zoom=0)
        self.bind_hold_button(down_btn,  pan=0,  tilt=-1, zoom=0)
        self.bind_hold_button(left_btn,  pan=-1, tilt=0,  zoom=0)
        self.bind_hold_button(right_btn, pan=+1, tilt=0,  zoom=0)

        zoom = ttk.LabelFrame(right, text="Zoom (hold = continuous)")
        zoom.grid(row=5, column=0, columnspan=3, padx=8, pady=(6,6), sticky="we")

        zplus = ttk.Button(zoom, text="Zoom +", width=10)
        zmin  = ttk.Button(zoom, text="Zoom -", width=10)
        zplus.grid(row=0, column=0, padx=5, pady=5)
        zmin.grid(row=0, column=1, padx=5, pady=5)

        self.bind_hold_button(zplus, pan=0, tilt=0, zoom=+1)
        self.bind_hold_button(zmin,  pan=0, tilt=0, zoom=-1)

        ttk.Label(root, textvariable=self.status).pack(anchor="w", pady=(8,0))
        right.columnconfigure(1, weight=1)

    def bind_hold_button(self, btn, pan=0.0, tilt=0.0, zoom=0.0):
        # press = start continuous move; release = stop
        btn.bind("<ButtonPress-1>",  lambda e: self.ptz_hold_start(pan, tilt, zoom))
        btn.bind("<ButtonRelease-1>",lambda e: self.ptz_hold_stop())
        # safety: if cursor leaves while still pressed, stop
        btn.bind("<Leave>", lambda e: self.ptz_hold_stop())

    def on_select_device(self, _):
        sel = self.listbox.curselection()
        if not sel: return
        ip = self.listbox.get(sel[0]).split()[0].strip()
        self.cam_ip.set(ip)
        self.log(f"Selected camera IP: {ip}")

    def discover_onvif(self):
        def worker():
            self.log("Discovering ONVIF devices...")
            self.listbox.delete(0, tk.END)
            found = onvif_discover(timeout_s=3.0)
            if not found:
                self.log("No ONVIF devices found. Try Scan (fallback).")
                return
            for ip, xaddr in found:
                self.listbox.insert(tk.END, f"{ip}  (ONVIF: {xaddr})")
            self.log(f"Found {len(found)} ONVIF device(s). Click one to set Camera IP.")
        threading.Thread(target=worker, daemon=True).start()

    def scan_fallback(self):
        def worker():
            cidr = self.scan_cidr.get().strip()
            self.log(f"Scanning {cidr} for open ports (80/554)...")
            self.listbox.delete(0, tk.END)
            async def run(): return await scan_subnet_for_camera_ips(cidr, ports=(80,554), concurrency=300)
            try:
                ips = asyncio.run(run())
            except Exception as e:
                messagebox.showerror("Scan failed", str(e))
                return
            if not ips:
                self.log("No devices found on that subnet.")
                return
            for ip in ips:
                self.listbox.insert(tk.END, f"{ip}  (ports open)")
            self.log(f"Found {len(ips)} candidate IP(s). Click one to set Camera IP.")
        threading.Thread(target=worker, daemon=True).start()

    def build_rtsp_url(self):
        ip = self.cam_ip.get().strip()
        user = self.username.get().strip()
        pw = self.password.get()
        path = self.rtsp_path.get().strip()
        if not ip:
            raise ValueError("Camera IP is empty.")
        if not path.startswith("/"):
            path = "/" + path
        if user and pw:
            return f"rtsp://{quote(user,'')}:{quote(pw,'')}@{ip}{path}"
        return f"rtsp://{ip}{path}"

    def connect_stream(self):
        try:
            rtsp = self.build_rtsp_url()
        except Exception as e:
            messagebox.showerror("RTSP", str(e))
            return

        self.disconnect_stream()
        self.cap = cv2.VideoCapture(rtsp, cv2.CAP_FFMPEG)
        try: self.cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        except Exception: pass

        if not self.cap.isOpened():
            self.cap = None
            messagebox.showerror("Stream error", "Failed to open RTSP stream (check user/pass, RTSP enabled, path).")
            return

        self.stream_running = True
        with self.frame_lock:
            self.latest_frame_rgb = None

        self.stream_thread = threading.Thread(target=self.reader_loop, daemon=True)
        self.stream_thread.start()
        self.log("Streaming...")

    def disconnect_stream(self):
        self.stream_running = False
        if self.cap is not None:
            try: self.cap.release()
            except Exception: pass
        self.cap = None

    def reader_loop(self):
        while self.stream_running and self.cap is not None:
            ok, frame = self.cap.read()
            if not ok or frame is None:
                time.sleep(0.05)
                continue
            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            with self.frame_lock:
                self.latest_frame_rgb = rgb

    def ui_draw_loop(self):
        try:
            with self.frame_lock:
                frame = self.latest_frame_rgb
            if frame is not None:
                cw, ch = VIDEO_W, VIDEO_H
                h, w = frame.shape[:2]
                s = min(cw/w, ch/h)
                nw, nh = int(w*s), int(h*s)
                resized = frame if (nw,nh)==(w,h) else cv2.resize(frame, (nw,nh), interpolation=cv2.INTER_AREA)
                canvas = np.zeros((ch,cw,3), dtype=np.uint8)
                x, y = (cw-nw)//2, (ch-nh)//2
                canvas[y:y+nh, x:x+nw] = resized
                img = Image.fromarray(canvas)
                self._imgtk = ImageTk.PhotoImage(img)
                self.video_canvas.itemconfig(self._canvas_img_id, image=self._imgtk)
        except Exception:
            pass
        self.after(UI_DT_MS, self.ui_draw_loop)

    def connect_onvif(self):
        if ONVIFCamera is None or onvif is None:
            self.onvif_status.set("PTZ: ONVIF libs missing (pip install onvif-zeep)")
            return

        wsdl_dir, ok, detail = find_wsdl_dir()
        if not ok:
            self.onvif_status.set(detail + "\nFix: ensure ~/uniarch_cam_test/wsdl/devicemgmt.wsdl exists")
            return

        ip = self.cam_ip.get().strip()
        user = self.username.get().strip()
        pw = self.password.get()
        port = int(self.onvif_port.get())

        if not ip:
            self.onvif_status.set("PTZ: camera IP is empty")
            return

        self.onvif_status.set("PTZ: connecting... " + detail)
        self.update_idletasks()

        try:
            cam = ONVIFCamera(ip, port, user, pw, wsdl_dir)
            media = cam.create_media_service()
            profiles = media.GetProfiles()
            if not profiles:
                raise RuntimeError("No ONVIF profiles returned by camera")
            self.onvif_profile = profiles[0]
            self.onvif_ptz = cam.create_ptz_service()

            # Check whether camera actually supports PTZ
            try:
                nodes = self.onvif_ptz.GetNodes()
                if not nodes:
                    self.onvif_status.set("PTZ: connected but camera reports NO PTZ nodes (likely fixed camera)")
                    return
            except Exception:
                pass

            self.onvif_status.set("PTZ: connected — hold buttons to move, release to stop")
        except Exception as e:
            self.onvif_ptz = None
            self.onvif_profile = None
            self.onvif_status.set(f"PTZ: failed — {e}")

    def ptz_move(self, pan=0.0, tilt=0.0, zoom=0.0):
        if self.onvif_ptz is None or self.onvif_profile is None:
            return
        token = self.onvif_profile.token
        req = self.onvif_ptz.create_type("ContinuousMove")
        req.ProfileToken = token
        req.Velocity = {"PanTilt": {"x": float(pan), "y": float(tilt)}, "Zoom": {"x": float(zoom)}}
        try:
            self.onvif_ptz.ContinuousMove(req)
        except Exception as e:
            self.onvif_status.set(f"PTZ: move failed — {e}")

    def ptz_stop(self):
        if self.onvif_ptz is None or self.onvif_profile is None:
            return
        token = self.onvif_profile.token
        req = self.onvif_ptz.create_type("Stop")
        req.ProfileToken = token
        req.PanTilt = True
        req.Zoom = True
        try:
            self.onvif_ptz.Stop(req)
        except Exception as e:
            self.onvif_status.set(f"PTZ: stop failed — {e}")

    def ptz_stop_all(self):
        # stops any hold loop + sends stop to camera
        self.ptz_hold_stop()
        self.ptz_stop()

    def ptz_hold_start(self, pan, tilt, zoom):
        if self.onvif_ptz is None or self.onvif_profile is None:
            self.log("PTZ not connected. Click Connect in PTZ panel.")
            return

        # cancel previous hold (if any)
        self.ptz_hold_stop(send_stop=False)

        self._ptz_hold_active = True
        self._ptz_hold_vec = (float(pan), float(tilt), float(zoom))
        self._ptz_hold_tick()  # start immediately

    def _ptz_hold_tick(self):
        if not self._ptz_hold_active:
            return
        pan, tilt, zoom = self._ptz_hold_vec
        spd = float(self.ptz_speed.get())
        self.ptz_move(pan=pan*spd, tilt=tilt*spd, zoom=zoom*spd)

        # repeat (keeps some cameras moving continuously)
        self._ptz_hold_job = self.after(PTZ_HOLD_REPEAT_MS, self._ptz_hold_tick)

    def ptz_hold_stop(self, send_stop=True):
        if self._ptz_hold_job is not None:
            try: self.after_cancel(self._ptz_hold_job)
            except Exception: pass
        self._ptz_hold_job = None
        was_active = self._ptz_hold_active
        self._ptz_hold_active = False
        if send_stop and was_active:
            self.ptz_stop()

def main():
    app = App()
    app.protocol("WM_DELETE_WINDOW", lambda: (app.disconnect_stream(), app.destroy()))
    app.mainloop()

if __name__ == "__main__":
    main()
