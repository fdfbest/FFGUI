# -*- coding: utf-8 -*-
"""FFGUI - FFmpeg 批量视频剪裁工具（去除开头/结尾，支持流复制或重新编码）"""
import os
import re
import sys
import time
import queue
import shutil
import threading
import subprocess
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

try:
    from tkinterdnd2 import DND_FILES, TkinterDnD
    DND_AVAILABLE = True
except ImportError:
    DND_AVAILABLE = False

VIDEO_EXTS = [("视频文件", "*.mp4 *.mkv *.avi *.mov *.flv *.wmv *.ts *.webm *.m4v *.mpg *.mpeg *.3gp"),
              ("所有文件", "*.*")]
VIDEO_EXT_SET = {".mp4", ".mkv", ".avi", ".mov", ".flv", ".wmv", ".ts", ".webm",
                 ".m4v", ".mpg", ".mpeg", ".3gp"}
CREATE_NO_WINDOW = 0x08000000 if os.name == "nt" else 0
RES_OPTS = ("原视频", "1080P", "720P", "480P", "360P")
RES_HEIGHTS = {"原视频": None, "1080P": 1080, "720P": 720, "480P": 480, "360P": 360}
FPS_OPTS = ("原视频", "60", "30", "24")
BR_DEFAULT = "默认(CRF 23)"
BR_OPTS = (BR_DEFAULT, "8000k", "5000k", "3000k", "2000k", "1000k", "500k")

TIME_RE = re.compile(r"^out_time=(\d+):(\d+):(\d+(?:\.\d+)?)")


def app_base_dir():
    """exe 所在目录（打包后）或脚本所在目录，同时兼顾进程工作目录。"""
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))


def find_tool(name):
    """优先 当前目录(及exe所在目录)的 ffmpeg/bin，其次系统 PATH。返回完整路径或 None。"""
    local_dirs = [
        os.path.join(app_base_dir(), "ffmpeg", "bin"),
        os.path.join(os.getcwd(), "ffmpeg", "bin"),
    ]
    for d in local_dirs:
        p = os.path.join(d, name)
        if os.path.isfile(p):
            return p
    return shutil.which(name)


def _nat_key(s):
    """自然排序键：数字段按数值比较（01, 02, ..., 10 顺序正确）。"""
    return [(1, int(t)) if t.isdigit() else (0, t.lower())
            for t in re.split(r"(\d+)", s)]


def parse_time(text):
    """解析秒数（最多3位小数，即精确到毫秒）或 HH:MM:SS(.ms) / MM:SS 格式，返回秒，无效返回 None。"""
    s = (text or "").strip()
    if not s:
        return None
    try:
        if ":" in s:
            parts = s.split(":")
            if not 1 <= len(parts) <= 3:
                return None
            for p in parts[:-1]:          # 时/分必须是整数
                if not re.fullmatch(r"\d{1,3}", p):
                    return None
            if not re.fullmatch(r"\d{1,2}(?:\.\d{1,3})?", parts[-1]):
                return None               # 秒最多3位小数
            nums = [float(p) for p in parts]
            while len(nums) < 3:
                nums.insert(0, 0.0)
            return nums[0] * 3600 + nums[1] * 60 + nums[2]
        if not re.fullmatch(r"\d{1,7}(?:\.\d{1,3})?", s):
            return None                   # 秒数最多3位小数
        return float(s)
    except ValueError:
        return None


def fmt_secs(sec):
    sec = max(0.0, sec)
    h = int(sec // 3600)
    m = int(sec % 3600 // 60)
    s = sec % 60
    return f"{h:02d}:{m:02d}:{s:06.3f}"


class App:
    def __init__(self, root):
        self.root = root
        self.files = []
        self.proc = None
        self.cancel_flag = False
        self.running = False
        self.ui_q = queue.Queue()   # ("log", msg) / ("progress", 0-100)
        self.ffmpeg = find_tool("ffmpeg.exe")
        self.ffprobe = find_tool("ffprobe.exe")

        root.title("FFGUI - FFmpeg 批量视频剪裁")
        root.geometry("780x640")
        root.minsize(700, 580)

        self._build_ui()
        self._poll_ui()
        root.protocol("WM_DELETE_WINDOW", self._on_close)
        root.after(200, self._startup_check)

    # ---------- UI ----------
    def _build_ui(self):
        pad = {"padx": 8, "pady": 4}
        frm = ttk.Frame(self.root)
        frm.pack(fill="both", expand=True)

        # 文件列表
        fb = ttk.LabelFrame(frm, text="视频文件列表")
        fb.pack(fill="both", expand=True, **pad)
        btns = ttk.Frame(fb)
        btns.pack(fill="x", padx=6, pady=4)
        ttk.Button(btns, text="添加视频文件", command=self.add_files).pack(side="left", padx=2)
        ttk.Button(btns, text="移除选中", command=self.remove_selected).pack(side="left", padx=2)
        ttk.Button(btns, text="清空列表", command=self.clear_files).pack(side="left", padx=2)
        listwrap = ttk.Frame(fb)
        listwrap.pack(fill="both", expand=True, padx=6, pady=(0, 6))
        self.listbox = tk.Listbox(listwrap, selectmode="extended")
        sb = ttk.Scrollbar(listwrap, orient="vertical", command=self.listbox.yview)
        self.listbox.config(yscrollcommand=sb.set)
        self.listbox.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")

        # 拖拽文件入列表
        if DND_AVAILABLE:
            try:
                self.listbox.drop_target_register(DND_FILES)
                self.listbox.dnd_bind("<<Drop>>", self._on_drop)
            except tk.TclError:   # root 未加载 tkdnd 扩展时跳过
                pass

        # 右键菜单 & Delete 键
        self.ctx_menu = tk.Menu(self.root, tearoff=0)
        self.ctx_menu.add_command(label="添加视频文件", command=self.add_files)
        self.ctx_menu.add_command(label="移除选中文件", command=self.remove_selected)
        self.listbox.bind("<Button-3>", self._show_context_menu)
        self.listbox.bind("<Delete>", lambda e: self.remove_selected())

        # 剪裁设置
        sf = ttk.LabelFrame(frm, text="剪裁设置（单位秒，精确到毫秒：如 5 / 3.521，或 00:00:05.25）")
        sf.pack(fill="x", **pad)
        row = ttk.Frame(sf)
        row.pack(fill="x", padx=6, pady=6)
        ttk.Label(row, text="去除开头:").pack(side="left")
        self.var_start = tk.StringVar()
        ttk.Entry(row, textvariable=self.var_start, width=12).pack(side="left", padx=(4, 16))
        ttk.Label(row, text="去除结尾:").pack(side="left")
        self.var_end = tk.StringVar()
        ttk.Entry(row, textvariable=self.var_end, width=12).pack(side="left", padx=(4, 16))
        ttk.Label(row, text="编码方式:").pack(side="left")
        self.var_mode = tk.StringVar(value="copy")
        ttk.Radiobutton(row, text="流复制（快，不损画质）", value="copy",
                        variable=self.var_mode).pack(side="left", padx=4)
        ttk.Radiobutton(row, text="重新编码（libx264，精确切割）", value="encode",
                        variable=self.var_mode).pack(side="left", padx=4)

        # 重新编码参数（选中"重新编码"时显示；音频不转码直接复制）
        self.ef = ttk.LabelFrame(frm, text="重新编码参数（音频不转码，直接复制）")
        erow = ttk.Frame(self.ef)
        erow.pack(fill="x", padx=6, pady=6)
        ttk.Label(erow, text="分辨率:").pack(side="left")
        self.var_res = tk.StringVar(value="原视频")
        ttk.Combobox(erow, textvariable=self.var_res, values=list(RES_OPTS),
                     state="readonly", width=8).pack(side="left", padx=(4, 12))
        ttk.Label(erow, text="帧率:").pack(side="left")
        self.var_fps = tk.StringVar(value="原视频")
        ttk.Combobox(erow, textvariable=self.var_fps, values=list(FPS_OPTS),
                     state="readonly", width=6).pack(side="left", padx=(4, 12))
        ttk.Label(erow, text="视频码率:").pack(side="left")
        self.var_bitrate = tk.StringVar(value=BR_DEFAULT)
        ttk.Combobox(erow, textvariable=self.var_bitrate, values=list(BR_OPTS),
                     state="readonly", width=12).pack(side="left", padx=4)

        # 输出目录
        self.of_frame = of = ttk.LabelFrame(frm, text="输出")
        of.pack(fill="x", **pad)
        row2 = ttk.Frame(of)
        row2.pack(fill="x", padx=6, pady=6)
        ttk.Label(row2, text="输出目录(留空=原文件目录):").pack(side="left")
        self.var_out = tk.StringVar(value="")
        ttk.Entry(row2, textvariable=self.var_out).pack(side="left", fill="x", expand=True, padx=4)
        ttk.Button(row2, text="浏览...", command=self.choose_out).pack(side="left")

        # 操作区
        ab = ttk.Frame(frm)
        ab.pack(fill="x", **pad)
        self.btn_start = ttk.Button(ab, text="开始处理", command=self.start)
        self.btn_start.pack(side="left", padx=2)
        self.btn_stop = ttk.Button(ab, text="停止", command=self.stop, state="disabled")
        self.btn_stop.pack(side="left", padx=2)
        self.progress = ttk.Progressbar(ab, mode="determinate", maximum=100)
        self.progress.pack(side="left", fill="x", expand=True, padx=8)

        # 日志
        lf = ttk.LabelFrame(frm, text="日志")
        lf.pack(fill="both", expand=True, **pad)
        self.log_text = tk.Text(lf, height=10, state="disabled", wrap="word")
        lsb = ttk.Scrollbar(lf, orient="vertical", command=self.log_text.yview)
        self.log_text.config(yscrollcommand=lsb.set)
        self.log_text.pack(side="left", fill="both", expand=True, padx=(6, 0), pady=4)
        lsb.pack(side="right", fill="y", padx=(0, 6), pady=4)

        # 状态栏
        self.var_status = tk.StringVar()
        ttk.Label(frm, textvariable=self.var_status, anchor="w",
                  relief="sunken", padding=(6, 2)).pack(fill="x", **pad)

        self.var_mode.trace_add("write", lambda *_: self._on_mode_change())
        self._on_mode_change()

    def _on_mode_change(self):
        """重新编码时显示参数区，流复制时隐藏，避免内容超出窗口。"""
        if self.var_mode.get() == "encode":
            self.ef.pack(fill="x", padx=8, pady=4, before=self.of_frame)
        else:
            self.ef.pack_forget()

    def _startup_check(self):
        if self.ffmpeg:
            self.var_status.set(f"ffmpeg: {self.ffmpeg}")
        else:
            self.var_status.set("ffmpeg 未找到")
            messagebox.showwarning(
                "未找到 FFmpeg",
                "未找到 ffmpeg.exe！\n\n"
                "请将 ffmpeg 放置于以下任一位置后重启程序：\n"
                f"1. {os.path.join(app_base_dir(), 'ffmpeg', 'bin', 'ffmpeg.exe')}\n"
                "2. 系统 PATH 环境变量中")

    # ---------- 文件管理 ----------
    def add_files(self, paths=None):
        if paths is None:
            paths = filedialog.askopenfilenames(title="选择视频文件（可多选）", filetypes=VIDEO_EXTS)
        added = 0
        # 系统拖拽/多选的交付顺序不固定，统一按名称自然排序后再入列表
        for p in sorted(set(paths) - set(self.files), key=_nat_key):
            self.files.append(p)
            self.listbox.insert("end", p)
            added += 1
        return added

    def _add_paths(self, paths):
        """拖拽加入：文件直接加入；文件夹则收集其中视频文件。拖拽会先清空现有列表
        （按钮/右键"添加视频文件"不受影响，仍为追加）。"""
        files = []
        for p in paths:
            if os.path.isfile(p):
                files.append(p)
            elif os.path.isdir(p):
                try:
                    for n in sorted(os.listdir(p)):
                        fp = os.path.join(p, n)
                        if os.path.isfile(fp) and os.path.splitext(n)[1].lower() in VIDEO_EXT_SET:
                            files.append(fp)
                except OSError:
                    pass
        if files:
            self.clear_files()
            added = self.add_files(files)
            if added:
                self._log(f">>> 拖拽添加 {added} 个文件，列表共 {len(self.files)} 个。")
        else:
            self._log(">>> 拖拽内容中没有找到有效的视频文件，列表保持不变。"
                      "若文件刚改名/移动，请先在文件窗口按 F5 刷新后再拖入。")

    def _on_drop(self, event):
        paths = self.root.tk.splitlist(event.data)
        self._add_paths(list(paths))

    def _show_context_menu(self, event):
        idx = self.listbox.nearest(event.y)
        if idx >= 0 and idx not in self.listbox.curselection():
            self.listbox.selection_clear(0, "end")
            self.listbox.selection_set(idx)
            self.listbox.activate(idx)
        try:
            self.ctx_menu.tk_popup(event.x_root, event.y_root)
        finally:
            self.ctx_menu.grab_release()

    def remove_selected(self):
        for i in reversed(self.listbox.curselection()):
            self.listbox.delete(i)
            del self.files[i]

    def clear_files(self):
        self.listbox.delete(0, "end")
        self.files.clear()

    def choose_out(self):
        d = filedialog.askdirectory(title="选择输出目录")
        if d:
            self.var_out.set(d)

    # ---------- UI 队列轮询（工作线程 -> 主线程） ----------
    def _poll_ui(self):
        try:
            while True:
                kind, val = self.ui_q.get_nowait()
                if kind == "log":
                    text, end = val
                    self.log_text.config(state="normal")
                    self.log_text.insert("end", text + end)
                    self.log_text.see("end")
                    self.log_text.config(state="disabled")
                elif kind == "progress":
                    self.progress.config(value=val)
                elif kind == "done":
                    self._finish_ui()
        except queue.Empty:
            pass
        self.root.after(100, self._poll_ui)

    # ---------- 处理 ----------
    def start(self):
        if self.running:
            return
        if not self.files:
            messagebox.showinfo("提示", "请先添加视频文件。")
            return
        self.ffmpeg = find_tool("ffmpeg.exe")
        self.ffprobe = find_tool("ffprobe.exe")
        if not self.ffmpeg:
            messagebox.showwarning("未找到 FFmpeg",
                                   "未找到 ffmpeg.exe，请检查 ffmpeg 文件夹或系统 PATH。")
            return
        try:
            start = parse_time(self.var_start.get())
            end = parse_time(self.var_end.get())
            if self.var_start.get().strip() and start is None:
                raise ValueError("“去除开头”时间格式无效（单位秒，最多3位小数，或 00:00:05.25 格式）")
            if self.var_end.get().strip() and end is None:
                raise ValueError("“去除结尾”时间格式无效（单位秒，最多3位小数，或 00:00:05.25 格式）")
            if not start and not end:
                raise ValueError("请至少填写“去除开头”或“去除结尾”的时间")
        except ValueError as e:
            messagebox.showerror("参数错误", str(e))
            return

        out_dir = self.var_out.get().strip()
        if out_dir:
            try:
                os.makedirs(out_dir, exist_ok=True)
            except OSError as e:
                messagebox.showerror("错误", f"无法创建输出目录：{e}")
                return

        self.running = True
        self.cancel_flag = False
        self.btn_start.config(state="disabled")
        self.btn_stop.config(state="normal")
        self.progress.config(value=0)
        mode = self.var_mode.get()
        res_h = fps = bitrate = None
        if mode == "encode":
            res_h = RES_HEIGHTS.get(self.var_res.get())
            fps = None if self.var_fps.get() == "原视频" else self.var_fps.get()
            bitrate = (None if self.var_bitrate.get() == BR_DEFAULT
                       else self.var_bitrate.get())
        threading.Thread(target=self._worker,
                         args=(list(self.files), start or 0.0, end or 0.0,
                               mode, out_dir, res_h, fps, bitrate),
                         daemon=True).start()

    def stop(self):
        self.cancel_flag = True
        if self.proc and self.proc.poll() is None:
            try:
                self.proc.terminate()
            except OSError:
                pass
        self._log(">>> 用户请求停止。")

    def _log(self, msg, end="\n"):
        self.ui_q.put(("log", (msg, end)))

    def _progress(self, value):
        self.ui_q.put(("progress", max(0, min(100, value))))

    def _unique_path(self, out_dir, name):
        """输出文件名 = 原文件名 + "-edit"，扩展名不变；已存在则直接覆盖（ffmpeg -y）。"""
        base, ext = os.path.splitext(name)
        return os.path.join(out_dir, f"{base}-edit{ext}")

    def _get_duration(self, path):
        if not self.ffprobe:
            return None
        try:
            r = subprocess.run(
                [self.ffprobe, "-v", "error", "-show_entries", "format=duration",
                 "-of", "default=noprint_wrappers=1:nokey=1", path],
                capture_output=True, text=True, encoding="utf-8", errors="replace",
                creationflags=CREATE_NO_WINDOW, timeout=30)
            return float(r.stdout.strip())
        except (ValueError, subprocess.SubprocessError, OSError):
            return None

    def _worker(self, files, start, end, mode, out_dir, res_h=None, fps=None, bitrate=None):
        total = len(files)
        self._log(f">>> 开始处理，共 {total} 个文件 | 模式: "
                  f"{'流复制' if mode == 'copy' else '重新编码'}")
        ok = fail = 0
        w = len(str(total))
        for idx, src in enumerate(files):
            if self.cancel_flag:
                break
            name = os.path.basename(src)
            if not os.path.isfile(src):
                self._log(f"[{idx + 1:0{w}d}/{total}] {name} × 文件不存在，已跳过。")
                print(f"[FFGUI] 文件不存在: {src}", flush=True)
                fail += 1
                continue
            dst_dir = out_dir or os.path.dirname(os.path.abspath(src))
            try:
                os.makedirs(dst_dir, exist_ok=True)
            except OSError as e:
                self._log(f"!! 无法创建输出目录 {dst_dir}: {e}")
                fail += 1
                continue
            dst = self._unique_path(dst_dir, name)

            duration = self._get_duration(src)
            if end > 0:
                if duration is None:
                    self._log("!! 无法获取视频时长（缺少 ffprobe 或读取失败），跳过该文件。")
                    fail += 1
                    continue
                remain = duration - start - end
                if remain <= 0.05:
                    self._log(f"!! 去除长度({fmt_secs(start)} + {fmt_secs(end)})超过视频时长"
                              f"({fmt_secs(duration)})，跳过该文件。")
                    fail += 1
                    continue

            cmd = [self.ffmpeg, "-y", "-hide_banner", "-nostats",
                   "-loglevel", "error", "-progress", "pipe:1"]
            if mode == "copy":
                # 流复制：输出侧 -ss 按包精确丢弃开头（输入侧 -ss 会退回关键帧，
                # 且配合 -avoid_negative_ts 会把开头移回来）
                cmd += ["-i", src]
                if start > 0:
                    cmd += ["-ss", f"{start:.3f}"]
                if end > 0:
                    cmd += ["-t", f"{remain:.3f}"]
                # -map 0 保留全部音轨/内嵌字幕（默认选择每类只留一条）
                cmd += ["-map", "0", "-dn", "-c", "copy"]
            else:
                # 重新编码：输入侧 -ss 快速定位（默认 accurate_seek 保证精确）
                if start > 0:
                    cmd += ["-ss", f"{start:.3f}"]
                cmd += ["-i", src]
                if end > 0:
                    cmd += ["-t", f"{remain:.3f}"]
                cmd += ["-map", "0", "-dn",
                        "-c:v", "libx264", "-preset", "medium"]
                if bitrate:
                    cmd += ["-b:v", bitrate]
                else:
                    cmd += ["-crf", "23"]
                if fps:
                    cmd += ["-r", fps]
                if res_h:
                    cmd += ["-vf", f"scale=-2:{res_h}"]
                cmd += ["-c:a", "copy"]   # 音频不转码
            cmd += [dst]
            self._log(f"[{idx + 1:0{w}d}/{total}] {name}正在处理... ", end="")

            t0 = time.monotonic()
            rc, err_tail = self._run_ffmpeg(cmd, duration)
            elapsed = time.monotonic() - t0
            if self.cancel_flag:
                self._log("\n!! 已停止。")
                self._safe_remove(dst)
                break
            if rc == 0:
                self._log(f"√ 处理完成，用时 {elapsed:.1f} 秒。")
                ok += 1
            else:
                self._log(f"× 处理失败，用时 {elapsed:.1f} 秒。")
                if err_tail:
                    for ln in err_tail:
                        self._log("  " + ln)
                print(f"\n[FFGUI] {name} 处理失败（ffmpeg 退出码 {rc}），错误信息：", flush=True)
                for ln in err_tail:
                    print("  " + ln, flush=True)
                self._safe_remove(dst)
                fail += 1
            self._progress((idx + 1) * 100 / total)

        self._log(f"\n>>> 处理结束：成功 {ok}，失败 {fail}，共 {total}。")
        self.running = False
        self.ui_q.put(("done", None))

    @staticmethod
    def _safe_remove(path):
        if os.path.exists(path):
            try:
                os.remove(path)
            except OSError:
                pass

    def _run_ffmpeg(self, cmd, duration):
        """运行 ffmpeg。-progress pipe:1 从 stdout 读取进度，stderr 交由后台线程收集。"""
        try:
            self.proc = subprocess.Popen(
                cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                text=True, encoding="utf-8", errors="replace",
                creationflags=CREATE_NO_WINDOW)
        except OSError as e:
            self._log(f"!! 无法启动 ffmpeg: {e}")
            return -1, []

        stderr_lines = []

        def drain_stderr():
            try:
                for ln in self.proc.stderr:
                    ln = ln.strip()
                    if ln:
                        stderr_lines.append(ln)
                        if len(stderr_lines) > 200:
                            del stderr_lines[:100]
            except (OSError, ValueError):
                pass

        t = threading.Thread(target=drain_stderr, daemon=True)
        t.start()
        try:
            for line in self.proc.stdout:
                m = TIME_RE.match(line.strip())
                if m and duration:
                    cur = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
                    self._progress(cur / max(duration, 0.001) * 100)
        except (OSError, ValueError):
            pass
        self.proc.wait()
        t.join(timeout=5)
        rc = self.proc.returncode
        self.proc = None
        return rc, stderr_lines[-15:]

    def _finish_ui(self):
        self.btn_start.config(state="normal")
        self.btn_stop.config(state="disabled")

    def _on_close(self):
        if self.running:
            if not messagebox.askokcancel("退出", "正在处理中，确定要退出吗？"):
                return
            self.cancel_flag = True
            if self.proc and self.proc.poll() is None:
                try:
                    self.proc.terminate()
                except OSError:
                    pass
        self.root.destroy()


def icon_path():
    """logo.ico：打包后位于解包临时目录，开发时位于脚本目录。"""
    if getattr(sys, "frozen", False):
        return os.path.join(getattr(sys, "_MEIPASS", ""), "logo.ico")
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "logo.ico")


def _attach_console():
    """从控制台启动 exe 时附加到父控制台，ffmpeg 错误信息可打印到该控制台。"""
    if os.name != "nt" or not getattr(sys, "frozen", False):
        return
    import ctypes
    ATTACH_PARENT_PROCESS = -1
    if ctypes.windll.kernel32.AttachConsole(ATTACH_PARENT_PROCESS):
        try:
            sys.stdout = open("CONOUT$", "w", encoding="utf-8", errors="replace")
            sys.stderr = open("CONOUT$", "w", encoding="utf-8", errors="replace")
        except OSError:
            pass


def main():
    _attach_console()
    root = TkinterDnD.Tk() if DND_AVAILABLE else tk.Tk()
    App(root)
    ico = icon_path()
    try:
        if os.path.isfile(ico):
            root.iconbitmap(ico)
    except tk.TclError:
        pass
    root.mainloop()


if __name__ == "__main__":
    main()
