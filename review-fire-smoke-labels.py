import csv
import json
import tkinter as tk
from tkinter import ttk, messagebox
from datetime import datetime
from pathlib import Path
from PIL import Image, ImageTk

DATA = Path(__file__).resolve().parent / "data"
NAMES = ("Smoke", "Fire")
COLORS = ("#22e7ff", "#ff872d")
FIELDS = ["time", "image", "decision", "reason", "before", "after"]


def corners(row):
    # YOLO stores the centre and size as fractions of the image dimensions.
    _, x, y, w, h = row
    return x-w/2, y-h/2, x+w/2, y+h/2


def box(cls, x, y, X, Y):
    return [cls, (x+X)/2, (y+Y)/2, abs(X-x), abs(Y-y)]


def log_path(split):
    # Preserve reviews made with the original validation editor.
    return DATA / {"train": "annotation_changes_train.csv", "val": "annotation_changes.csv"}[split]


def history(split):
    log = log_path(split)
    if not log.exists():
        return {}
    with log.open(encoding="utf8", newline="") as file:
        reader = csv.DictReader(file)
        if reader.fieldnames != FIELDS:
            raise ValueError("Unexpected review log columns. Check annotation_changes.csv.")
        return {r["image"]: r for r in reader}


def save(split, stem, previous, rows, decision, note, expected):
    if history(split).get(stem) != expected:
        raise ValueError("Another review has been saved. Reopen this image before saving.")
    if len(set(map(tuple, rows))) != len(rows):
        raise ValueError("Remove the duplicate box first.")
    for row in rows:
        x, y, X, Y = corners(row)
        if row[0] not in (0, 1) or not (-1e-6 <= x < X <= 1.000001 and -1e-6 <= y < Y <= 1.000001):
            raise ValueError("Check that all boxes have positive area and are inside the image.")
    folder = DATA / "dfire_relabelled" / split / "labels"
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / (stem + ".txt")
    text = "".join(f"{int(c)} {x} {y} {w} {h}\n" for c, x, y, w, h in rows)
    # Keep the original labels untouched. The notebook reads the latest CSV entry.
    temp = target.with_suffix(".tmp")
    temp.write_text(text, encoding="utf8")
    try:
        with log_path(split).open("a+", encoding="utf8", newline="") as f:
            position = f.tell()
            try:
                writer = csv.writer(f)
                if position == 0:
                    writer.writerow(FIELDS)
                writer.writerow([datetime.now().isoformat(), stem, decision, note,
                                 json.dumps(previous), json.dumps(rows)])
                f.flush()
                temp.replace(target)
            except OSError:
                f.seek(position)
                f.truncate()
                raise
    finally:
        temp.unlink(missing_ok=True)


class Editor:
    def __init__(self, root):
        self.root = root
        root.title("Fire & smoke   /   Label review")
        root.geometry("1180x780")
        root.minsize(960, 685)
        root.protocol("WM_DELETE_WINDOW", self.close)
        # Use the exact sample exported by the notebook. Do not resample on launch.
        path = DATA / "review-fire-smoke-500.csv"
        with path.open(encoding="utf8", newline="") as file:
            rows = list(csv.DictReader(file))
        self.sample = {row["image"]:row for row in rows}
        self.photos = {}
        self.groups = {"All 500": list(self.sample), "Training": [], "Validation": []}
        for stem, row in self.sample.items():
            split = row["split"]
            if split not in ("train","val") or Path(stem).name != stem:
                raise ValueError("Unexpected split or image name in the sample.")
            self.photos[stem] = DATA / "dfire_cleaned" / split / "images" / (stem+".jpg")
            self.groups["Training" if split=="train" else "Validation"].append(stem)
            self.groups.setdefault(row["category"], []).append(stem)
        if len(rows)!=500 or len(self.sample)!=500 or len(self.groups["Training"])!=400:
            raise ValueError("Rerun the notebook sampling cells to generate 400 training and 100 validation images.")
        self.overlays = json.loads(path.with_suffix(".json").read_text(encoding="utf8"))
        self.state = DATA / "dfire_relabelled" / "review_500_position.json"
        pos = json.loads(self.state.read_text()) if self.state.exists() else {}
        self.group = pos.get("group", "All 500")
        if self.group not in self.groups:
            self.group = "All 500"
        self.mode = tk.StringVar(value="Edit")
        self.overlay = tk.BooleanVar(value=True)
        self.build()
        self.load(pos.get("stem"))
        root.bind("<Control-z>", lambda e: self.undo() if e.widget != self.note else None)
        root.bind("<Control-s>", lambda e: self.commit())
        root.bind("<Escape>", lambda e: self.cancel())
        root.bind("<Delete>", lambda e: self.remove() if e.widget != self.note and e.widget != self.jump else None)

    def build(self):
        style = ttk.Style()
        style.theme_use("clam")
        style.configure(".", font=("Segoe UI", 10))
        style.configure("TButton", padding=6)
        style.configure("Save.TButton", background="#08685b", foreground="white", font=("Segoe UI", 11, "bold"))
        style.map("Save.TButton", background=[("active", "#095649")])
        bar = ttk.Frame(self.root, padding=10)
        bar.pack(fill="x")
        self.filter = ttk.Combobox(bar, values=list(self.groups), state="readonly", width=23)
        self.filter.set(self.group)
        self.filter.pack(side="left")
        self.filter.bind("<<ComboboxSelected>>", self.change_group)
        for title, step in [("Previous", -1), ("Next", 1)]:
            ttk.Button(bar, text=title, command=lambda d=step:self.move(d)).pack(side="left", padx=4)
        self.heading = ttk.Label(bar, font=("Segoe UI", 12, "bold"))
        self.heading.pack(side="left", padx=5)
        ttk.Button(bar, text="Find", command=self.find).pack(side="right")
        self.jump = ttk.Entry(bar, width=19)
        self.jump.pack(side="right", padx=4)
        self.jump.bind("<Return>", self.find)
        self.status = ttk.Label(self.root, padding=6)
        self.status.pack(side="bottom", fill="x")
        panel = ttk.Frame(self.root, padding=10, width=260)
        panel.pack(side="right", fill="y")
        def label(text):
            item = ttk.Label(panel, text=text, font=("Segoe UI", 10, "bold"), wraplength=255)
            item.pack(anchor="w", pady=3)
            return item
        def buttons(*actions):
            row = ttk.Frame(panel)
            row.pack(fill="x", pady=2)
            for title, action in actions:
                ttk.Button(row, text=title, command=action).pack(side="left", fill="x", expand=True)
        self.progress = label("")
        self.reason = ttk.Label(panel, wraplength=250, justify="left")
        self.reason.pack(anchor="w", pady=3)
        self.details = ttk.Label(panel, wraplength=252)
        self.details.pack(anchor="w")
        label("Select a box to edit")
        self.list = tk.Listbox(panel, height=3, width=29, exportselection=False, font=("Segoe UI", 10))
        self.list.pack(fill="x")
        self.list.bind("<<ListboxSelect>>", self.select)
        buttons(("Smoke",lambda:self.relabel(0)), ("Fire",lambda:self.relabel(1)))
        buttons(("Remove",self.remove), ("Undo",self.undo))
        label("Mouse tool")
        for tool in ["Edit", "Draw smoke", "Draw fire"]:
            ttk.Radiobutton(panel, text=tool, value=tool, variable=self.mode).pack(anchor="w")
        self.prediction_toggle = ttk.Checkbutton(panel, text="Dashed predictions", variable=self.overlay,
                                                 command=self.paint)
        self.prediction_toggle.pack(anchor="w", pady=4)
        buttons(("Fit image",self.fit), ("Restore original",self.restore))
        label("Review note (optional)")
        self.note = ttk.Entry(panel)
        self.note.pack(fill="x", pady=3)
        ttk.Button(panel, text="Save & next    Ctrl+S", style="Save.TButton",
                   command=self.commit).pack(fill="x", pady=4)
        buttons(("Flag for later",lambda:self.commit(True)), ("Skip",lambda:self.move(1)))
        self.canvas = tk.Canvas(self.root, bg="#111923", highlightthickness=0)
        self.canvas.pack(fill="both", expand=True)
        for event, fn in [("<Configure>",self.fit),("<Button-1>",self.press),
                          ("<B1-Motion>",self.drag),("<ButtonRelease-1>",self.release),
                          ("<MouseWheel>",self.zoom),("<Button-3>",self.pan_start),
                          ("<B3-Motion>",self.pan)]:
            self.canvas.bind(event, fn)

    def load(self, stem):
        self.order = self.groups[self.group]
        self.stem = stem if stem in self.order else self.order[0]
        self.index = self.order.index(self.stem)
        with Image.open(self.photos[self.stem]) as photo:
            self.image = photo.convert("RGB")
        item = self.sample[self.stem]
        self.split = item["split"]
        path = DATA / "dfire_cleaned" / self.split / "labels" / (self.stem+".txt")
        self.original = [list(map(float,l.split())) for l in path.read_text().splitlines() if l.strip()] if path.exists() else []
        logs = {split:history(split) for split in ("train", "val")}
        self.record = logs[self.split].get(self.stem)
        self.completed = {name for name, row in self.sample.items()
                          if logs[row["split"]].get(name, {}).get("decision") not in (None, "flag", "Provisional")}
        self.progress.config(text=f"{len(self.completed)} / 500 reviewed\n"
                                  f"{'Training' if self.split == 'train' else 'Validation'}  /  {item['category']}")
        self.saved = json.loads(self.record["after"]) if self.record else self.original
        self.rows = self.saved.copy()
        self.selected = 0 if self.rows else None
        self.stack = []
        self.action = None
        self.mode.set("Edit")
        self.note.delete(0, "end")
        training = self.split == "train"
        self.prediction_toggle.config(state="disabled" if training else "normal")
        self.reason.config(text=item["reason"])
        state = self.record["decision"] if self.record else "Pending"
        orig = ", ".join(NAMES[int(r[0])] for r in self.original) or "None"
        self.details.config(text=f"{state}  |  Original: {orig[:30]}")
        self.status.config(text="Cyan = smoke    Orange = fire    |    Drag corners to resize. Scroll to zoom. Right-drag to pan.")
        self.fit()
        self.refresh()

    def refresh(self):
        mark = " *" if self.rows != self.saved else ""
        self.heading.config(text=f"{self.index+1}/{len(self.order)}   {self.stem}{mark}")
        self.list.delete(0, "end")
        for i,(c,x,y,w,h) in enumerate(self.rows):
            self.list.insert("end", f" {i+1}   {NAMES[int(c)]}     {w*h:.2%} of image")
        if self.selected is not None:
            self.list.selection_set(self.selected)
            self.list.see(self.selected)
        self.paint()

    def select(self, event):
        choice = self.list.curselection()
        if choice:
            self.selected = choice[0]
            self.mode.set("Edit")
            self.paint()

    def fit(self, event=None):
        self.scale = 1
        self.cx = self.cy = .5
        self.render()

    def render(self):
        # Resize only the visible part of a zoomed photo.
        w, h = self.canvas.winfo_width(), self.canvas.winfo_height()
        iw, ih = self.image.size
        ratio = min(w/iw, h/ih)*self.scale
        self.w, self.h = max(1, round(iw*ratio)), max(1, round(ih*ratio))
        def offset(size, span, center):
            return (size-span)//2 if span <= size else round(min(0, max(size-span, size/2-center*span)))
        self.x, self.y = offset(w,self.w,self.cx), offset(h,self.h,self.cy)
        self.cx, self.cy = (w/2-self.x)/self.w, (h/2-self.y)/self.h
        a,b = max(0,self.x),max(0,self.y)
        W,H = min(w,self.w),min(h,self.h)
        left,top = a-self.x,b-self.y
        crop = (left*iw/self.w,top*ih/self.h,(left+W)*iw/self.w,(top+H)*ih/self.h)
        self.photo = ImageTk.PhotoImage(self.image.resize((W,H),Image.Resampling.BILINEAR,box=crop))
        self.canvas.delete("all")
        self.canvas.create_image(a,b,image=self.photo,anchor="nw")
        self.paint()

    def coords(self, rect):
        x,y,X,Y = rect
        return self.x+x*self.w,self.y+y*self.h,self.x+X*self.w,self.y+Y*self.h

    def paint(self):
        c = self.canvas
        c.delete("box")
        if self.split == "val" and self.overlay.get():
            for cls, score, *rect in self.overlays.get(self.stem, []):
                x,y,X,Y = self.coords(rect)
                c.create_rectangle(x,y,X,Y,outline=COLORS[cls],dash=(7,5),width=2,tags="box")
                self.tag(x,Y-20,f"{NAMES[cls]} {score:.0%}",cls)
        for i,row in enumerate(self.rows):
            cls = int(row[0])
            x,y,X,Y = self.coords(corners(row))
            c.create_rectangle(x,y,X,Y,outline=COLORS[cls],width=3 if i==self.selected else 2,tags="box")
            self.tag(x,y,f"{i+1} {NAMES[cls]}",cls)
        if self.selected is not None:
            x,y,X,Y = self.coords(corners(self.rows[self.selected]))
            for a in (x,X):
                for b in (y,Y):
                    c.create_rectangle(a-5,b-5,a+5,b+5,fill="white",outline="black",tags="box")

    def tag(self,x,y,text,cls):
        c=self.canvas
        t=c.create_text(x+4,y+2,anchor="nw",text=text,fill=COLORS[cls],font=("Segoe UI",10,"bold"),tags="box")
        bg=c.create_rectangle(c.bbox(t),fill="#101620",outline="",tags="box")
        c.tag_lower(bg,t)

    def zoom(self, e):
        u,v = (e.x-self.x)/self.w,(e.y-self.y)/self.h
        old = self.scale
        self.scale = min(16, max(1, old*(1.35 if e.delta>0 else 1/1.35)))
        self.cx = u+(self.cx-u)*old/self.scale
        self.cy = v+(self.cy-v)*old/self.scale
        self.render()

    def pan_start(self,e):
        self.pan_origin = e.x,e.y,self.cx,self.cy

    def pan(self,e):
        x,y,cx,cy = self.pan_origin
        self.cx,self.cy = cx-(e.x-x)/self.w,cy-(e.y-y)/self.h
        self.render()

    def point(self,e):
        # Clip the mouse to the photograph, excluding the dark margins.
        return min(1,max(0,(e.x-self.x)/self.w)), min(1,max(0,(e.y-self.y)/self.h))

    def press(self,e):
        self.action = None
        self.start = self.point(e)
        self.before = self.rows.copy(), self.selected
        if self.mode.get() != "Edit":
            if self.x <= e.x <= self.x+self.w and self.y <= e.y <= self.y+self.h:
                self.selected = len(self.rows)
                self.rows.append(box(int(self.mode.get()=="Draw fire"),*self.start,*self.start))
                self.action = "draw"
            return
        if self.selected is not None:
            x,y,X,Y = corners(self.rows[self.selected])
            for a,b in [(x,y),(X,y),(X,Y),(x,Y)]:
                if abs(self.x+a*self.w-e.x)<=9 and abs(self.y+b*self.h-e.y)<=9:
                    self.anchor = (X if a==x else x, Y if b==y else y)
                    self.action = "resize"
                    return
        # Select the smallest enclosing box when several objects overlap.
        hits = []
        for i,row in enumerate(self.rows):
            x,y,X,Y = self.coords(corners(row))
            if x<=e.x<=X and y<=e.y<=Y:
                hits.append(((X-x)*(Y-y),i))
        self.selected = min(hits)[1] if hits else None
        if hits:
            self.action = "move"
        self.refresh()

    def drag(self,e):
        if not self.action:
            return
        i = self.selected
        u,v = self.point(e)
        cls = self.rows[i][0]
        if self.action == "move":
            _, x,y,w,h = self.before[0][i]
            x = min(1-w/2,max(w/2,x+u-self.start[0]))
            y = min(1-h/2,max(h/2,y+v-self.start[1]))
            self.rows[i] = [cls,x,y,w,h]
        else:
            anchor = self.start if self.action=="draw" else self.anchor
            self.rows[i] = box(cls,*anchor,u,v)
        self.paint()

    def release(self,e):
        if not self.action:
            return
        if self.action != "move" or self.rows != self.before[0]:
            self.drag(e)
        w,h = self.rows[self.selected][3:]
        if w*self.image.width < 1 or h*self.image.height < 1:
            self.rows,self.selected = self.before
        elif self.rows != self.before[0]:
            self.stack.append(self.before)
            self.mode.set("Edit")
        self.action = None
        self.refresh()

    def cancel(self):
        if self.action:
            self.rows,self.selected = self.before
        self.action = None
        self.mode.set("Edit")
        self.refresh()

    def checkpoint(self):
        self.stack.append((self.rows.copy(),self.selected))

    def relabel(self,cls):
        if self.selected is None:
            self.mode.set("Draw "+NAMES[cls])
            self.status.config(text="Drag across the photograph to draw a new box.")
            return
        self.checkpoint()
        self.rows[self.selected] = [cls,*self.rows[self.selected][1:]]
        self.mode.set("Edit")
        self.refresh()

    def remove(self):
        if self.selected is not None:
            self.checkpoint()
            self.rows.pop(self.selected)
            self.selected = None
            self.refresh()

    def restore(self):
        self.checkpoint()
        self.rows = self.original.copy()
        self.selected = 0 if self.rows else None
        self.refresh()

    def undo(self):
        if self.stack:
            self.rows,self.selected = self.stack.pop()
            self.refresh()

    def can_leave(self):
        if self.rows==self.saved and not self.note.get().strip():
            return True
        return messagebox.askyesno("Unsaved review","Discard unsaved changes and leave this image?")

    def change_group(self,event):
        if not self.can_leave():
            self.filter.set(self.group)
            return
        self.group = self.filter.get()
        self.load(self.stem)

    def move(self,step):
        target = self.index+step
        if not 0<=target<len(self.order):
            self.status.config(text="End of this list. Choose another list or use Find.")
        elif self.can_leave():
            self.load(self.order[target])

    def find(self,event=None):
        query = Path(self.jump.get().strip()).stem.lower()
        stem = next((s for s in self.photos if s.lower()==query),None)
        if not stem:
            self.status.config(text="Image outside the selected 500. Try WEB06147.")
        elif self.can_leave():
            if stem not in self.order:
                self.group = "All 500"
                self.filter.set(self.group)
            self.load(stem)

    def remember(self):
        self.state.parent.mkdir(parents=True,exist_ok=True)
        self.state.write_text(json.dumps(dict(group=self.group,stem=self.stem)))

    def commit(self,flag=False):
        if self.action:
            return
        if not flag and not self.rows and self.saved:
            if not messagebox.askyesno("No labels","Save this image with no labelled hazards?"):
                return
        decision = "flag" if flag else ("keep" if self.rows==self.saved else "edited")
        note = self.note.get().strip() or ("Needs further review" if flag else "Visual review in desktop editor")
        try:
            save(self.split,self.stem,self.saved,self.rows,decision,note,self.record)
        except (ValueError,OSError) as err:
            messagebox.showerror("Cannot save",str(err))
            return
        saved = self.stem
        # Go to the next outstanding review, wrapping around at the end.
        remaining = self.order[self.index+1:] + self.order[:self.index]
        target = next((s for s in remaining if s not in self.completed), saved)
        self.load(target)
        self.remember()
        self.status.config(text=f"Saved {saved}   -   {decision}" + ("   -   End of list" if saved==self.stem else ""))

    def close(self):
        if self.can_leave():
            self.remember()
            self.root.destroy()


if __name__ == "__main__":
    root = tk.Tk()
    try:
        editor = Editor(root)
    except (OSError, ValueError) as exc:
        messagebox.showerror("Unable to open label editor",str(exc))
        root.destroy()
    else:
        root.mainloop()
