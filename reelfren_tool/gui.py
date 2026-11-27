from __future__ import annotations

import queue
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, scrolledtext, ttk

from reelfren_tool.config import default_output_dir
from reelfren_tool.downloader import DownloadCancelled
from reelfren_tool.pipeline import run_download
from reelfren_tool.url_parser import normalize_reelfren_url


class ReelFrenApp(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title("ReelFren Downloader")
        self.geometry("760x620")
        self.minsize(640, 520)
        self._cancel = threading.Event()
        self._worker: threading.Thread | None = None
        self._events: queue.Queue = queue.Queue()
        self._build()
        self.after(150, self._drain)

    def _build(self) -> None:
        pad = {"padx": 12, "pady": 4}
        frame = ttk.Frame(self)
        frame.pack(fill="both", expand=True, padx=8, pady=8)
        frame.columnconfigure(1, weight=1)

        ttk.Label(frame, text="Watch URL").grid(row=0, column=0, sticky="w", **pad)
        self.url = ttk.Entry(frame)
        self.url.grid(row=0, column=1, columnspan=2, sticky="ew", **pad)

        ttk.Label(frame, text="Episodes").grid(row=1, column=0, sticky="w", **pad)
        self.episodes = ttk.Entry(frame)
        self.episodes.insert(0, "all")
        self.episodes.grid(row=1, column=1, sticky="ew", **pad)
        ttk.Label(frame, text="all, 1, or 1-10").grid(row=1, column=2, sticky="w", **pad)

        ttk.Label(frame, text="Output").grid(row=2, column=0, sticky="w", **pad)
        self.output = ttk.Entry(frame)
        self.output.insert(0, str(default_output_dir()))
        self.output.grid(row=2, column=1, sticky="ew", **pad)
        ttk.Button(frame, text="Browse", command=self._browse).grid(row=2, column=2, sticky="ew", **pad)

        ttk.Label(frame, text="Quality").grid(row=3, column=0, sticky="w", **pad)
        self.quality = ttk.Combobox(
            frame,
            values=["best available", "auto", "mp4 only"],
            state="readonly",
        )
        self.quality.set("best available")
        self.quality.grid(row=3, column=1, sticky="ew", **pad)

        buttons = ttk.Frame(frame)
        buttons.grid(row=4, column=0, columnspan=3, sticky="w", **pad)
        self.start_button = ttk.Button(buttons, text="Start", command=self._start)
        self.start_button.pack(side="left", padx=(0, 8))
        self.cancel_button = ttk.Button(buttons, text="Cancel", command=self._cancel_run, state="disabled")
        self.cancel_button.pack(side="left")

        self.progress_label = ttk.Label(frame, text="Idle")
        self.progress_label.grid(row=5, column=0, columnspan=3, sticky="w", **pad)
        self.bar = ttk.Progressbar(frame, mode="determinate")
        self.bar.grid(row=6, column=0, columnspan=3, sticky="ew", **pad)

        ttk.Label(frame, text="Log").grid(row=7, column=0, sticky="w", **pad)
        self.log = scrolledtext.ScrolledText(frame, height=18, wrap="word")
        self.log.grid(row=8, column=0, columnspan=3, sticky="nsew", **pad)
        frame.rowconfigure(8, weight=1)

    def _browse(self) -> None:
        current = self.output.get().strip() or str(Path.home())
        chosen = filedialog.askdirectory(initialdir=current)
        if chosen:
            self.output.delete(0, "end")
            self.output.insert(0, chosen)

    def _start(self) -> None:
        url = normalize_reelfren_url(self.url.get())
        if not url:
            messagebox.showerror("ReelFren", "Enter a ReelFren watch or drama URL.")
            return
        if self._worker and self._worker.is_alive():
            return
        episodes = self.episodes.get().strip() or "all"
        quality = {
            "best available": "best",
            "auto": "auto",
            "mp4 only": "mp4-only",
        }.get(self.quality.get(), "best")
        output = self.output.get().strip() or str(default_output_dir())
        self._cancel.clear()
        self.start_button.configure(state="disabled")
        self.cancel_button.configure(state="normal")
        self.bar.configure(mode="indeterminate")
        self.bar.start(12)
        self._write(f"Using {url}")
        self._write("Starting download.")
        self._worker = threading.Thread(
            target=self._run,
            args=(url, episodes, quality, output),
            daemon=True,
        )
        self._worker.start()

    def _cancel_run(self) -> None:
        self._cancel.set()
        self._write("Cancel requested.")

    def _run(self, url: str, episodes: str, quality: str, output: str) -> None:
        try:
            summary = run_download(
                url,
                episodes=episodes,
                quality=quality,
                output=Path(output),
                log=lambda message: self._events.put(("log", message)),
                progress=lambda done, total: self._events.put(("progress", done, total)),
                cancel_check=self._cancel.is_set,
            )
            self._events.put(("done", summary))
        except DownloadCancelled:
            self._events.put(("log", "Cancelled."))
            self._events.put(("idle", None))
        except Exception as exc:
            self._events.put(("log", f"Error: {exc}"))
            self._events.put(("idle", None))

    def _drain(self) -> None:
        try:
            while True:
                event = self._events.get_nowait()
                kind = event[0]
                if kind == "log":
                    self._write(event[1])
                elif kind == "progress":
                    done, total = event[1], event[2]
                    self._show_progress(done, total)
                elif kind == "done":
                    summary = event[1]
                    self._write(
                        f"Finished. downloaded={summary.successful_downloads} "
                        f"skipped={summary.skipped_existing} "
                        f"failed={summary.failed_episodes} missing={summary.missing_episodes}"
                    )
                    self._write(f"Folder: {summary.output_folder}")
                    self._idle()
                elif kind == "idle":
                    self._idle()
        except queue.Empty:
            pass
        self.after(150, self._drain)

    def _show_progress(self, done: int, total: int | None) -> None:
        self.bar.stop()
        self.bar.configure(mode="determinate")
        if total:
            self.bar.configure(maximum=total, value=min(done, total))
            self.progress_label.configure(text=f"{done // 1024} KB / {total // 1024} KB")
        else:
            self.bar.configure(maximum=100, value=0)
            self.progress_label.configure(text=f"{done // 1024} KB")

    def _write(self, message: str) -> None:
        self.log.insert("end", message + "\n")
        self.log.see("end")

    def _idle(self) -> None:
        self.bar.stop()
        self.start_button.configure(state="normal")
        self.cancel_button.configure(state="disabled")
        self.progress_label.configure(text="Idle")


def main() -> None:
    app = ReelFrenApp()
    app.mainloop()


if __name__ == "__main__":
    main()
