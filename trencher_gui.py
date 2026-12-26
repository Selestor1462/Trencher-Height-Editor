"""Tkinter interface for the trencher height editor."""

from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk


class TrencherWindow:
    def __init__(self, root, load_trencher):
        self.root = root
        self.load_trencher = load_trencher
        self.trencher = None
        self.folder = None
        self.selection = None

        root.title("Trencher Height Editor")
        root.minsize(620, 500)
        root.columnconfigure(0, weight=1)
        root.rowconfigure(0, weight=1)
        style = ttk.Style(root)
        style.configure("Title.TLabel", font=("Segoe UI", 20, "bold"))
        style.configure("Height.TLabel", font=("Segoe UI", 16, "bold"))

        panel = ttk.Frame(root, padding=24)
        panel.grid(sticky="nsew")
        panel.columnconfigure(0, weight=1)
        panel.rowconfigure(5, weight=1)
        ttk.Label(panel, text="Trencher Height Editor", style="Title.TLabel").grid(sticky="w")

        self.source = tk.StringVar(value="Choose a .litematic file")
        files = ttk.Frame(panel)
        files.grid(row=1, sticky="ew", pady=(18, 12))
        files.columnconfigure(0, weight=1)
        ttk.Label(files, text="Source schematic").grid(sticky="w", pady=(0, 4))
        ttk.Entry(files, textvariable=self.source, state="readonly").grid(row=1, sticky="ew")
        ttk.Button(files, text="Browse…", command=self.browse).grid(row=1, column=1, padx=(8, 0))

        settings = ttk.Frame(panel)
        settings.grid(row=2, sticky="ew", pady=(0, 16))
        settings.columnconfigure((0, 1), weight=1, uniform="settings")
        self.target = tk.StringVar()
        self.placement = tk.StringVar()
        ttk.Label(settings, text="Target iron trapdoor Y").grid(sticky="w", pady=(0, 4))
        ttk.Label(settings, text="Schematic placement Y").grid(row=0, column=1, sticky="w", pady=(0, 4))
        self.target_entry = ttk.Entry(settings, textvariable=self.target)
        self.target_entry.grid(row=1, sticky="ew", padx=(0, 8))
        ttk.Entry(settings, textvariable=self.placement).grid(row=1, column=1, sticky="ew")
        self.range = tk.StringVar(value="Load a schematic to see its reachable heights.")
        ttk.Label(panel, textvariable=self.range).grid(row=3, sticky="w")

        output = ttk.Frame(panel)
        output.grid(row=4, sticky="ew", pady=(16, 12))
        output.columnconfigure(0, weight=1)
        ttk.Label(output, text="Output folder").grid(sticky="w", pady=(0, 4))
        self.destination = tk.StringVar(value="Same folder as source")
        ttk.Entry(output, textvariable=self.destination, state="readonly").grid(row=1, sticky="ew")
        ttk.Button(output, text="Choose…", command=self.choose_folder).grid(row=1, column=1, padx=(8, 0))
        ttk.Button(output, text="Reset", command=self.reset_folder).grid(row=1, column=2, padx=(8, 0))

        preview = ttk.LabelFrame(panel, text="Preview", padding=(12, 10))
        preview.grid(row=5, sticky="nsew", pady=(0, 12))
        preview.columnconfigure(0, weight=1)
        self.result = tk.StringVar(value="No schematic selected")
        self.details = tk.StringVar()
        self.output_name = tk.StringVar()
        ttk.Label(preview, textvariable=self.result, style="Height.TLabel").grid(sticky="w")
        for row, value in enumerate((self.details, self.output_name), start=1):
            label = ttk.Label(preview, textvariable=value, wraplength=510)
            label.grid(row=row, sticky="ew", pady=(4, 0))
            preview.bind("<Configure>", lambda event, item=label: item.configure(
                wraplength=max(1, event.width - 32)
            ), add="+")

        self.status = tk.StringVar()
        footer = ttk.Frame(panel)
        footer.grid(row=6, sticky="ew")
        footer.columnconfigure(0, weight=1)
        ttk.Label(footer, textvariable=self.status, wraplength=400).grid(sticky="w")
        self.save_button = ttk.Button(footer, text="Save shortened schematic", command=self.save)
        self.save_button.grid(row=0, column=1, sticky="e")
        self.save_button.state(["disabled"])
        self.placement.trace_add("write", self.refresh)
        self.target.trace_add("write", self.refresh)

    def browse(self):
        start = self.trencher.source.parent if self.trencher else Path(__file__).resolve().parent / "examples"
        selected = filedialog.askopenfilename(
            parent=self.root, title="Open trencher schematic", initialdir=start,
            filetypes=[("Litematica schematics", "*.litematic"), ("All files", "*.*")],
        )
        if selected:
            self.open_schematic(Path(selected))

    def open_schematic(self, path):
        try:
            trencher = self.load_trencher(path)
        except (OSError, ValueError, KeyError) as error:
            messagebox.showerror("Could not open schematic", str(error), parent=self.root)
            return
        self.trencher = trencher
        self.source.set(str(path))
        try:
            self.placement.set(str(trencher.placement_y()))
        except ValueError:
            self.placement.set("")
        self.target_entry.focus_set()
        self.target_entry.selection_range(0, "end")

    def choose_folder(self):
        start = self.folder or (self.trencher.source.parent if self.trencher else Path.cwd())
        selected = filedialog.askdirectory(parent=self.root, initialdir=start, title="Choose output folder")
        if selected:
            self.folder = Path(selected)
            self.destination.set(selected)
            self.refresh()

    def reset_folder(self):
        self.folder = None
        self.destination.set("Same folder as source")
        self.refresh()

    def refresh(self, *_):
        self.status.set("")
        self.details.set("")
        self.output_name.set("")
        self.selection = None
        self.save_button.state(["disabled"])
        if self.trencher is None:
            return
        try:
            placement = int(self.placement.get())
        except ValueError:
            self.range.set("Enter a whole-number placement Y.")
            self.result.set("Placement Y needed")
            return
        current = self.trencher.current_y(placement)
        minimum = self.trencher.minimum_y(placement)
        self.range.set(f"Current Y {current}   •   Reachable Y {minimum} to {current} in steps of 8")
        try:
            target = int(self.target.get().strip().lower().removeprefix("y"))
        except ValueError:
            self.result.set("Enter a whole-number target Y")
            return
        actual, count = self.trencher.closest_height(placement, target)
        self.result.set(f"Result Y {actual}")
        if not count:
            self.details.set("The closest reachable height is the current height.")
            return
        self.details.set(f"Remove {current - actual} blocks from each station.")
        folder = self.folder or self.trencher.source.parent
        path = self.trencher.output_path(folder, actual)
        self.output_name.set(path.name)
        self.selection = path, count
        self.save_button.state(["!disabled"])

    def save(self):
        if self.selection is None:
            return
        path, count = self.selection
        try:
            self.trencher.save(path, count)
        except FileExistsError:
            messagebox.showerror(
                "Output already exists", f"{path.name} already exists. Choose another output folder.",
                parent=self.root,
            )
            return
        except (OSError, ValueError, KeyError) as error:
            messagebox.showerror("Could not save schematic", str(error), parent=self.root)
            return
        self.status.set(f"Saved to {path.parent}")


def launch(load_trencher):
    root = tk.Tk()
    TrencherWindow(root, load_trencher)
    root.mainloop()
