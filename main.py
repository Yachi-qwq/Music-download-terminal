import os
import re
import sys
import shutil
import subprocess
import threading
import tkinter as tk
from tkinter import ttk, scrolledtext, messagebox
import pyfiglet
from yt_dlp import YoutubeDL
from spotify_scraper import SpotifyClient


class YDLLogger:
    """Forward yt-dlp messages to the log window."""

    def __init__(self, log_func):
        self.log = log_func

    def debug(self, msg):
        if msg.startswith("[debug]"):
            return
        self.log(msg)

    def info(self, msg):
        self.log(msg)

    def warning(self, msg):
        self.log(f"WARN: {msg}")

    def error(self, msg):
        self.log(f"ERROR: {msg}")


class MusicDownloaderApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Music Downloader & Playlist Scraper")
        self.root.geometry("900x740")
        self.root.minsize(750, 620)

        self.bg_color = "#f4f4f9"
        self.root.configure(bg=self.bg_color)

        style = ttk.Style()
        style.theme_use("clam")

        self.current_target_dir = "-"
        self.log_buffer = []
        self.create_widgets()
        self.check_environment()
        if self.needs_update():
            self.root.after(800, self.prompt_update)

    def create_widgets(self):
        banner_text = pyfiglet.figlet_format("Music Downloader", font="slant")
        self.banner_label = tk.Label(
            self.root,
            text=banner_text,
            font=("Consolas", 10, "bold"),
            bg="#1e1e1e",
            fg="#00ffcc",
            justify=tk.CENTER,
        )
        self.banner_label.pack(fill=tk.X, padx=10, pady=10)

        input_frame = tk.Frame(self.root, bg=self.bg_color)
        input_frame.pack(fill=tk.X, padx=15, pady=5)

        tk.Label(
            input_frame,
            text="Song Name, Spotify or YouTube Link:",
            bg=self.bg_color,
            font=("Arial", 10, "bold"),
        ).pack(anchor=tk.W, pady=2)

        entry_frame = tk.Frame(input_frame, bg=self.bg_color)
        entry_frame.pack(fill=tk.X, expand=True)

        self.entry_inp = tk.Entry(entry_frame, font=("Arial", 11))
        self.entry_inp.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 5), ipady=3)
        self.entry_inp.bind("<Return>", lambda event: self.start_download_thread())

        self.btn_download = tk.Button(
            entry_frame,
            text="Start Download",
            bg="#007acc",
            fg="white",
            font=("Arial", 10, "bold"),
            command=self.start_download_thread,
            padx=10,
        )
        self.btn_download.pack(side=tk.RIGHT)

        opt_frame = tk.Frame(input_frame, bg=self.bg_color)
        opt_frame.pack(fill=tk.X, pady=(6, 0))
        tk.Label(
            opt_frame,
            text="Browser-Cookies (nur bei 'Sign in to confirm you're not a bot'):",
            bg=self.bg_color,
            font=("Arial", 9),
        ).pack(side=tk.LEFT)
        self.cookie_var = tk.StringVar(value="keine")
        self.cookie_box = ttk.Combobox(
            opt_frame,
            textvariable=self.cookie_var,
            values=["keine", "firefox", "chrome", "edge", "brave", "opera"],
            state="readonly",
            width=10,
        )
        self.cookie_box.pack(side=tk.LEFT, padx=8)

        list_frame = tk.Frame(self.root, bg=self.bg_color)
        list_frame.pack(fill=tk.BOTH, expand=True, padx=15, pady=10)

        tk.Label(
            list_frame,
            text="Download Queue & Status:",
            bg=self.bg_color,
            font=("Arial", 10, "bold"),
        ).pack(anchor=tk.W, pady=2)

        columns = ("nr", "song", "status", "progress")
        self.tree = ttk.Treeview(list_frame, columns=columns, show="headings", selectmode="none")
        self.tree.heading("nr", text="No.")
        self.tree.heading("song", text="Title / Query")
        self.tree.heading("status", text="Status")
        self.tree.heading("progress", text="Progress Bar")

        self.tree.column("nr", width=40, anchor=tk.CENTER)
        self.tree.column("song", width=430, anchor=tk.W)
        self.tree.column("status", width=110, anchor=tk.CENTER)
        self.tree.column("progress", width=240, anchor=tk.W)

        scrollbar = ttk.Scrollbar(list_frame, orient=tk.VERTICAL, command=self.tree.yview)
        self.tree.configure(yscrollcommand=scrollbar.set)

        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)

        footer_frame = tk.Frame(self.root, bg=self.bg_color)
        footer_frame.pack(fill=tk.X, padx=15, pady=10)

        self.btn_terminal = tk.Button(
            footer_frame,
            text="Open Terminal Output",
            bg="#444",
            fg="white",
            font=("Arial", 9),
            command=self.open_terminal_window,
        )
        self.btn_terminal.pack(side=tk.LEFT)

        self.btn_update = tk.Button(
            footer_frame,
            text="yt-dlp aktualisieren",
            bg="#2e7d32",
            fg="white",
            font=("Arial", 9),
            command=self.update_ytdlp,
        )
        self.btn_update.pack(side=tk.LEFT, padx=8)

        self.lbl_folder = tk.Label(
            footer_frame,
            text="Saved in: -",
            bg=self.bg_color,
            font=("Arial", 9, "underline"),
            fg="#0066cc",
            cursor="hand2",
        )
        self.lbl_folder.pack(side=tk.RIGHT)
        self.lbl_folder.bind("<Button-1>", lambda e: self.open_folder_explorer())

    def call_in_main(self, func):
        """Run a function in the GUI thread and wait for its result."""
        result = {}
        done = threading.Event()

        def runner():
            try:
                result["value"] = func()
            except Exception as e:
                result["error"] = e
            finally:
                done.set()

        self.root.after(0, runner)
        done.wait()
        if "error" in result:
            raise result["error"]
        return result.get("value")

    def ui(self, func):
        """Run a function asynchronously in the GUI thread."""
        self.root.after(0, func)

    def check_environment(self):
        try:
            import importlib.util
            from yt_dlp.version import __version__ as ydl_version

            self.log_to_terminal(f"yt-dlp Version: {ydl_version}")
            self.log_to_terminal(
                "yt-dlp-ejs installiert: "
                + ("ja" if importlib.util.find_spec("yt_dlp_ejs") else "NEIN (pip install -U --pre \"yt-dlp[default]\")")
            )
            for rt in ("deno", "node", "bun"):
                self.log_to_terminal(f"{rt}: {shutil.which(rt) or 'nicht gefunden'}")
        except Exception as e:
            self.log_to_terminal(f"Diagnose fehlgeschlagen: {e}")
        if shutil.which("ffmpeg") is None:
            self.log_to_terminal("WARNUNG: FFmpeg wurde nicht gefunden. MP3-Konvertierung wird fehlschlagen.")
        if not any(shutil.which(r) for r in ("deno", "node", "bun", "qjs")):
            self.log_to_terminal(
                "WARNUNG: Keine JavaScript-Runtime gefunden (Deno empfohlen). "
                "YouTube-Downloads schlagen sonst oft fehl. Installation: winget install DenoLand.Deno"
            )

    def build_js_runtimes(self):
        runtimes = {}
        for name in ("deno", "node", "bun"):
            path = shutil.which(name)
            if path:
                runtimes[name] = {"path": path}
        return runtimes or {"deno": {}}

    def needs_update(self):
        """Return whether yt-dlp or yt-dlp-ejs needs updating."""
        try:
            import importlib.util
            from yt_dlp.version import __version__ as v

            parts = tuple(int(x) for x in v.split(".")[:3])
            too_old = parts < (2025, 11, 12)
            no_ejs = importlib.util.find_spec("yt_dlp_ejs") is None
            return too_old or no_ejs
        except Exception:
            return False

    def prompt_update(self):
        if messagebox.askyesno(
            "yt-dlp veraltet",
            "Deine yt-dlp-Version ist zu alt (oder yt-dlp-ejs fehlt). "
            "YouTube-Downloads funktionieren damit nicht mehr.\n\n"
            "Jetzt automatisch aktualisieren?",
        ):
            self.update_ytdlp()

    def update_ytdlp(self):
        """Update yt-dlp in the active Python environment."""
        self.btn_update.config(state=tk.DISABLED)
        self.btn_download.config(state=tk.DISABLED)

        def worker():
            self.log_to_terminal(f"Aktualisiere yt-dlp mit: {sys.executable}")
            cmd = [sys.executable, "-m", "pip", "install", "-U", "--pre", "yt-dlp[default]"]
            ok = False
            try:
                proc = subprocess.Popen(
                    cmd,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                )
                for line in proc.stdout:
                    self.log_to_terminal(line.rstrip())
                proc.wait()
                ok = proc.returncode == 0
            except Exception as e:
                self.log_to_terminal(f"Update fehlgeschlagen: {e}")

            def done():
                self.btn_update.config(state=tk.NORMAL)
                self.btn_download.config(state=tk.NORMAL)
                if ok:
                    messagebox.showinfo(
                        "Update fertig",
                        "yt-dlp wurde aktualisiert.\n\n"
                        "Bitte das Programm jetzt SCHLIESSEN und neu starten.",
                    )
                else:
                    messagebox.showerror(
                        "Update fehlgeschlagen",
                        "Das Update hat nicht geklappt. Details stehen im Terminal-Log.\n"
                        "Manuell: pip install -U --pre \"yt-dlp[default]\"",
                    )

            self.ui(done)

        threading.Thread(target=worker, daemon=True).start()

    def open_folder_explorer(self):
        if self.current_target_dir != "-" and os.path.exists(self.current_target_dir):
            if sys.platform == "win32":
                os.startfile(self.current_target_dir)
            elif sys.platform == "darwin":
                subprocess.run(["open", self.current_target_dir])
            else:
                subprocess.run(["xdg-open", self.current_target_dir])
        else:
            messagebox.showwarning("Notice", "No valid folder has been created yet.")

    def open_terminal_window(self):
        term_win = tk.Toplevel(self.root)
        term_win.title("Terminal Output (Log)")
        term_win.geometry("800x420")

        self.term_text = scrolledtext.ScrolledText(
            term_win, wrap=tk.WORD, bg="#1e1e1e", fg="#00ffcc", font=("Consolas", 9)
        )
        self.term_text.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)
        self.term_text.insert(tk.END, "--- Log output ready ---\n")
        for line in self.log_buffer:
            self.term_text.insert(tk.END, line + "\n")
        self.term_text.see(tk.END)

    def log_to_terminal(self, message):
        """Log safely from a background thread."""
        message = self.clean_ansi(str(message))
        print(message)
        self.log_buffer.append(message)
        if len(self.log_buffer) > 2000:
            self.log_buffer = self.log_buffer[-1000:]

        def append():
            if hasattr(self, "term_text") and self.term_text.winfo_exists():
                self.term_text.insert(tk.END, message + "\n")
                self.term_text.see(tk.END)

        try:
            self.root.after(0, append)
        except RuntimeError:
            pass

    def clean_ansi(self, text):
        ansi_escape = re.compile(r"\x1B(?:[@-Z\\-_]|\[[0-?]*[ -/]*[@-~])")
        return ansi_escape.sub("", text)

    def set_cell(self, item_id, column, value):
        def do():
            if self.tree.exists(item_id):
                self.tree.set(item_id, column, value)

        self.ui(do)

    def start_download_thread(self):
        inp = self.entry_inp.get().strip()
        if not inp:
            messagebox.showerror("Error", "Please enter a song name or link!")
            return

        if self.needs_update():
            self.prompt_update()
            return

        self.btn_download.config(state=tk.DISABLED)
        self.tree.delete(*self.tree.get_children())

        cookies_browser = self.cookie_var.get()
        threading.Thread(
            target=self.process_downloads, args=(inp, cookies_browser), daemon=True
        ).start()

    @staticmethod
    def spotify_kind(url):
        low = url.lower()
        if "/playlist/" in low or low.startswith("spotify:playlist:"):
            return "playlist"
        if "/album/" in low or low.startswith("spotify:album:"):
            return "album"
        if "/track/" in low or low.startswith("spotify:track:"):
            return "track"
        return None

    @staticmethod
    def artist_names(obj):
        names = []
        for a in (getattr(obj, "artists", None) or []):
            n = a if isinstance(a, str) else getattr(a, "name", None)
            if n:
                names.append(n)
        return names

    def track_to_query(self, item, fallback_artists=None):
        """Build a search query from a track and optional fallback artists."""
        track = getattr(item, "track", None) or item
        name = getattr(track, "name", None)
        if not name:
            return None
        artists = self.artist_names(track) or (fallback_artists or [])
        return f"{name} {', '.join(artists)}".strip()

    @staticmethod
    def get_with_limit(func, url):
        """Call a playlist or album loader, with or without max_tracks support."""
        try:
            return func(url, max_tracks=500)
        except TypeError:
            return func(url)

    def process_downloads(self, inp, cookies_browser):
        try:
            desktop_path = os.path.join(os.path.expanduser("~"), "Desktop")
            base_download_dir = os.path.join(desktop_path, "music downloads")
            os.makedirs(base_download_dir, exist_ok=True)
            target_dir = base_download_dir

            queries_to_download = []

            if "youtube.com" in inp or "youtu.be" in inp:
                self.log_to_terminal("[YouTube]: Link detected. Analyzing...")
                target_dir = os.path.join(base_download_dir, "YouTube Downloads")
                os.makedirs(target_dir, exist_ok=True)

                if "list=" in inp:
                    ydl_opts_extract = {
                        "extract_flat": True,
                        "quiet": True,
                        "js_runtimes": self.build_js_runtimes(),
                        "remote_components": ["ejs:github"],
                    }
                    if cookies_browser != "keine":
                        ydl_opts_extract["cookiesfrombrowser"] = (cookies_browser,)
                    try:
                        with YoutubeDL(ydl_opts_extract) as ydl:
                            info = ydl.extract_info(inp, download=False)
                            if info and "entries" in info:
                                for entry in info["entries"]:
                                    if not entry:
                                        continue
                                    title = entry.get("title") or "Unknown Title"
                                    url = entry.get("url") or f"https://www.youtube.com/watch?v={entry.get('id')}"
                                    queries_to_download.append((title, url))
                            else:
                                queries_to_download.append(((info or {}).get("title", inp), inp))
                    except Exception as e:
                        self.log_to_terminal(f"Playlist-Analyse fehlgeschlagen: {e}")
                        queries_to_download.append((inp, inp))
                else:
                    queries_to_download.append((inp, inp))

            elif "spotify.com" in inp or inp.startswith("spotify:"):
                kind = self.spotify_kind(inp)
                if kind is None:
                    self.log_to_terminal(
                        "x Spotify-Link nicht erkannt (unterstützt: Playlist, Album, Song/Track)."
                    )
                    return
                self.log_to_terminal(f"[SpotifyScraper]: Lade {kind}-Daten...")
                try:
                    with SpotifyClient() as client:
                        if kind == "track":
                            track = client.get_track(inp)
                            query = self.track_to_query(track)
                            if not query:
                                self.log_to_terminal("x Error: Song konnte nicht gelesen werden.")
                                return
                            queries_to_download.append((query, query))
                            self.log_to_terminal(f"v Song erkannt: '{query}'")

                        else:  # Album or playlist
                            if kind == "album":
                                container = self.get_with_limit(client.get_album, inp)
                            else:
                                container = self.get_with_limit(client.get_playlist, inp)

                            items = list(getattr(container, "tracks", None) or [])
                            if not container or not items:
                                self.log_to_terminal(
                                    f"x Error: Keine Songs gefunden oder {kind} ist privat."
                                )
                                return

                            default_name = "Spotify Album" if kind == "album" else "Spotify Playlist"
                            raw_name = getattr(container, "name", None) or default_name
                            safe_name = re.sub(r'[\\/*?:"<>|]', "", raw_name).strip() or default_name
                            target_dir = os.path.join(base_download_dir, safe_name)
                            os.makedirs(target_dir, exist_ok=True)

                            fallback_artists = self.artist_names(container)
                            for item in items:
                                query = self.track_to_query(item, fallback_artists)
                                if query:
                                    queries_to_download.append((query, query))

                            self.log_to_terminal(
                                f"v {kind.capitalize()} erkannt: '{raw_name}' ({len(queries_to_download)} Songs)"
                            )
                except Exception as e:
                    self.log_to_terminal(f"x Spotify Error: {e}")
                    return
            else:
                queries_to_download.append((inp, inp))

            self.current_target_dir = target_dir
            self.ui(lambda: self.lbl_folder.config(text=f"Saved in: {target_dir}"))

            def insert_rows():
                rows = []
                for idx, (title, query) in enumerate(queries_to_download, start=1):
                    item_id = self.tree.insert(
                        "", tk.END, values=(str(idx), title, "⏳ Pending", "[░░░░░░░░░░] 0%")
                    )
                    rows.append((item_id, title, query))
                return rows

            tree_items = self.call_in_main(insert_rows)

            def make_hook(item_id):
                def progress_hook(d):
                    if d["status"] == "downloading":
                        total = d.get("total_bytes") or d.get("total_bytes_estimate")
                        done = d.get("downloaded_bytes", 0)
                        p_val = (done / total * 100) if total else 0.0
                        p_val = max(0.0, min(100.0, p_val))

                        filled_blocks = int(p_val // 10)
                        bar = "█" * filled_blocks + "░" * (10 - filled_blocks)
                        speed = d.get("speed")
                        speed_str = f"{speed / 1024 / 1024:.2f} MB/s" if speed else "N/A"
                        self.set_cell(item_id, "progress", f"[{bar}] {p_val:.1f}% ({speed_str})")
                        self.set_cell(item_id, "status", "📥 Downloading...")
                    elif d["status"] == "finished":
                        self.set_cell(item_id, "progress", "[██████████] 100% (konvertiere...)")
                        self.set_cell(item_id, "status", "🔄 Converting")

                return progress_hook

            def build_options(item_id):
                opts = {
                    "format": "bestaudio/best",
                    "postprocessors": [
                        {
                            "key": "FFmpegExtractAudio",
                            "preferredcodec": "mp3",
                            "preferredquality": "192",
                        }
                    ],
                    "outtmpl": os.path.join(target_dir, "%(title)s.%(ext)s"),
                    "quiet": True,
                    "noplaylist": True,
                    "logger": YDLLogger(self.log_to_terminal),
                    "progress_hooks": [make_hook(item_id)],
                    "js_runtimes": self.build_js_runtimes(),
                    "remote_components": ["ejs:github"],
                    "retries": 5,
                    "fragment_retries": 5,
                    "sleep_interval": 1,
                    "max_sleep_interval": 4,
                }
                if cookies_browser != "keine":
                    opts["cookiesfrombrowser"] = (cookies_browser,)
                return opts

            use_cookies = {"on": cookies_browser != "keine"}

            player_client_attempts = [
                None,
                ["tv", "web_safari"],
                ["android_vr"],
                ["web_embedded", "mweb"],
            ]

            def attempt(item_id, target, clients):
                opts = build_options(item_id)
                if clients:
                    opts["extractor_args"] = {"youtube": {"player_client": clients}}
                if not use_cookies["on"]:
                    opts.pop("cookiesfrombrowser", None)

                def do(o):
                    with YoutubeDL(o) as ydl:
                        info = ydl.extract_info(target, download=True)
                    entries = info.get("entries") if info else None
                    if info is None or (entries is not None and not any(entries)):
                        raise RuntimeError("Keine Treffer bzw. nichts heruntergeladen")

                try:
                    do(opts)
                except Exception as e:
                    if use_cookies["on"] and "cookie" in str(e).lower():
                        use_cookies["on"] = False
                        self.log_to_terminal(
                            "Browser-Cookies nicht lesbar, mache ohne Cookies weiter..."
                        )
                        opts.pop("cookiesfrombrowser", None)
                        do(opts)
                    else:
                        raise

            def run_download(item_id, query):
                target = query if query.startswith("http") else f"ytsearch1:{query}"
                last_error = None
                for clients in player_client_attempts:
                    if clients:
                        self.log_to_terminal(f"Versuche Player-Client: {clients}")
                    try:
                        attempt(item_id, target, clients)
                        return
                    except Exception as e:
                        last_error = e
                        self.log_to_terminal(f"Fehlgeschlagen: {e}")
                raise last_error

            failed_items = []

            for item_id, title, query in tree_items:
                self.log_to_terminal(f"Starting download: {query}")
                try:
                    run_download(item_id, query)
                    self.set_cell(item_id, "status", "✅ Done")
                    self.set_cell(item_id, "progress", "[██████████] 100%")
                    self.log_to_terminal(f"-> Success: {query}")
                except Exception as e:
                    self.log_to_terminal(f"-> x Error with '{query}': {e}")
                    self.set_cell(item_id, "status", "❌ Error")
                    self.set_cell(item_id, "progress", "Failed")
                    failed_items.append((title, query))

            if failed_items:
                self.log_to_terminal(f"\n--- Retrying {len(failed_items)} failed download(s)... ---")

                def insert_retry_rows():
                    rows = []
                    for title, query in failed_items:
                        next_idx = len(self.tree.get_children()) + 1
                        item_id = self.tree.insert(
                            "",
                            tk.END,
                            values=(str(next_idx), f"{title} (Retry)", "⏳ Retrying", "[░░░░░░░░░░] 0%"),
                        )
                        rows.append((item_id, query))
                    return rows

                retry_items = self.call_in_main(insert_retry_rows)

                for item_id, query in retry_items:
                    self.log_to_terminal(f"Retrying download: {query}")
                    try:
                        run_download(item_id, query)
                        self.set_cell(item_id, "status", "✅ Done")
                        self.set_cell(item_id, "progress", "[██████████] 100%")
                        self.log_to_terminal(f"-> Retry Success: {query}")
                    except Exception as e:
                        self.set_cell(item_id, "status", "❌ Failed")
                        self.set_cell(item_id, "progress", "Failed permanently")
                        self.log_to_terminal(f"-> x Retry failed for '{query}': {e}")

            self.log_to_terminal(f"\nAll downloads completed! Folder: {target_dir}")
            self.ui(
                lambda: messagebox.showinfo(
                    "Finished", f"All downloads completed!\nSaved in:\n{target_dir}"
                )
            )

        except Exception as e:
            self.log_to_terminal(f"x System Error: {e}")
        finally:
            self.ui(lambda: self.btn_download.config(state=tk.NORMAL))


if __name__ == "__main__":
    root = tk.Tk()
    app = MusicDownloaderApp(root)
    root.mainloop()
