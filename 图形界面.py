#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""图种制作器 · 图形界面（tkinter，纯标准库）。

与 图种制作器.py 放在同一目录，运行 `python 图形界面.py` 即可打开窗口。
"""

from __future__ import annotations

import importlib.util
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, scrolledtext, ttk

# 同目录加载中文命名的核心模块
_spec = importlib.util.spec_from_file_location("tuzhong", Path(__file__).with_name("图种制作器.py"))
tz = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(tz)

TITLE = "图种制作器 · 把文件藏进图片"
DESCRIPTION = (
    "图片末尾追加的数据不会影响正常显示——本工具把任意文件接在图片后面做成「图种」，"
    "并能原样取回、用 SHA-256 校验完整性。纯标准库实现，不联网、不上传任何文件。"
)


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(TITLE)
        self.geometry("680x560")
        self.minsize(600, 520)
        self._build()

    def _build(self):
        pad = {"padx": 12, "pady": 4}
        head = ttk.Frame(self)
        head.pack(fill="x", **pad)
        ttk.Label(head, text="图种制作器", font=("Microsoft YaHei", 18, "bold")).pack(anchor="w")
        ttk.Label(head, text=DESCRIPTION, wraplength=640, foreground="#555").pack(anchor="w", pady=(2, 8))

        # -- 制作 --
        make_box = ttk.LabelFrame(self, text=" ① 制作图种 ")
        make_box.pack(fill="x", **pad)
        self.img_var, self.pay_var = tk.StringVar(), tk.StringVar()
        self._row(make_box, 0, "载体图片", self.img_var, self._pick_image)
        self._row(make_box, 1, "要藏的文件", self.pay_var, self._pick_payload)
        ttk.Button(make_box, text="生成图种", command=self._do_make).grid(
            row=2, column=0, columnspan=3, sticky="ew", padx=8, pady=8)

        # -- 提取 --
        ext_box = ttk.LabelFrame(self, text=" ② 查看 / 提取 ")
        ext_box.pack(fill="x", **pad)
        self.tz_var = tk.StringVar()
        self._row(ext_box, 0, "图种文件", self.tz_var, self._pick_tuzhong)
        btn_row = ttk.Frame(ext_box)
        btn_row.grid(row=1, column=0, columnspan=3, sticky="ew", padx=8, pady=8)
        ttk.Button(btn_row, text="查看信息", command=self._do_info).pack(side="left", expand=True, fill="x", padx=(0, 4))
        ttk.Button(btn_row, text="提取载荷", command=self._do_extract).pack(side="left", expand=True, fill="x", padx=(4, 0))

        # -- 输出 --
        out_box = ttk.LabelFrame(self, text=" 运行记录 ")
        out_box.pack(fill="both", expand=True, **pad)
        self.log = scrolledtext.ScrolledText(out_box, height=8, font=("Consolas", 10), state="disabled")
        self.log.pack(fill="both", expand=True, padx=6, pady=6)
        self._say("就绪。选择图片和文件即可开始。")

    def _row(self, parent, row, label, var, picker):
        ttk.Label(parent, text=label, width=12).grid(row=row, column=0, sticky="w", padx=8, pady=6)
        ttk.Entry(parent, textvariable=var).grid(row=row, column=1, sticky="ew", padx=4, pady=6)
        ttk.Button(parent, text="浏览…", width=8, command=picker).grid(row=row, column=2, padx=8)
        parent.columnconfigure(1, weight=1)

    # -- 选择文件 --
    def _pick_image(self):
        f = filedialog.askopenfilename(title="选择载体图片", filetypes=[
            ("图片", "*.jpg *.jpeg *.png *.gif *.webp *.bmp"), ("所有文件", "*.*")])
        if f:
            self.img_var.set(f)

    def _pick_payload(self):
        f = filedialog.askopenfilename(title="选择要藏进去的文件")
        if f:
            self.pay_var.set(f)

    def _pick_tuzhong(self):
        f = filedialog.askopenfilename(title="选择图种文件", filetypes=[
            ("图片", "*.jpg *.jpeg *.png *.gif *.webp *.bmp"), ("所有文件", "*.*")])
        if f:
            self.tz_var.set(f)

    # -- 操作 --
    def _say(self, text: str):
        self.log.configure(state="normal")
        self.log.insert("end", text + "\n")
        self.log.see("end")
        self.log.configure(state="disabled")

    def _human(self, n: int) -> str:
        for unit in ("B", "KB", "MB", "GB"):
            if n < 1024 or unit == "GB":
                return f"{n:.1f} {unit}" if unit != "B" else f"{n} B"
            n /= 1024
        return f"{n} B"

    def _do_make(self):
        if not self.img_var.get() or not self.pay_var.get():
            messagebox.showwarning("还差一步", "请先选择载体图片和要藏的文件")
            return
        try:
            info = tz.make(self.img_var.get(), self.pay_var.get())
        except (tz.TuZhongError, OSError) as exc:
            messagebox.showerror("制作失败", str(exc)); return
        self.tz_var.set(info["output"])
        self._say(f"✓ 生成：{info['output']}")
        self._say(f"  载荷 {info['payload_name']}（{self._human(info['payload_size'])}），"
                  f"合计 {self._human(info['total_size'])}")
        messagebox.showinfo("制作完成", f"图种已生成：\n{info['output']}")

    def _do_info(self):
        if not self.tz_var.get():
            messagebox.showwarning("还差一步", "请先选择图种文件")
            return
        try:
            info = tz.inspect(self.tz_var.get())
        except (tz.TuZhongError, OSError) as exc:
            messagebox.showerror("读取失败", str(exc)); return
        self._say(f"图种：{info['format']} 图片 {self._human(info['image_size'])}")
        self._say(f"  隐藏载荷：{info['payload_name']}（{self._human(info['payload_size'])}）")
        self._say(f"  SHA-256：{info['sha256']}")

    def _do_extract(self):
        if not self.tz_var.get():
            messagebox.showwarning("还差一步", "请先选择图种文件")
            return
        out = filedialog.askdirectory(title="选择保存目录（取消则存到图种所在目录）")
        try:
            info = tz.extract(self.tz_var.get(), out or None)
        except (tz.TuZhongError, OSError) as exc:
            messagebox.showerror("提取失败", str(exc)); return
        self._say(f"✓ 提取：{info['output']}（SHA-256 校验通过）")
        messagebox.showinfo("提取完成", f"载荷已保存到：\n{info['output']}")


if __name__ == "__main__":
    App().mainloop()
