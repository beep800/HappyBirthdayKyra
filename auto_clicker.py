import tkinter as tk
from tkinter import ttk, messagebox
import threading
import time
import random
import json
import os
import sys
from pathlib import Path

from PIL import Image, ImageChops, ImageFilter, ImageTk

from pynput.mouse import Button, Controller as MouseController
from pynput.keyboard import Key, KeyCode, Controller as KeyboardController, Listener as KeyboardListener

# When packaged as an .exe (PyInstaller), bundled files are unpacked to sys._MEIPASS
ASSETS_DIR = Path(getattr(sys, "_MEIPASS", Path(__file__).parent)) / "assets"
# Remembered settings live in the user's AppData folder, e.g. C:\Users\<you>\AppData\Roaming
SETTINGS_FILE = Path(os.environ.get("APPDATA", Path.home())) / "AutoClicker" / "settings.json"
BG_IMAGE_PATH = ASSETS_DIR / "Bg.png"
ICON_ICO_PATH = ASSETS_DIR / "icon.ico"  # app icon, made from the mouse tab drawing
ICON_PNG_PATH = ASSETS_DIR / "icon.png"
TAB_IMAGE_PATHS = {                      # each image = the panel with that tab selected
    "mouse": ASSETS_DIR / "MouseTab.png",
    "keyboard": ASSETS_DIR / "KeyboardTab.png",
}
MOUSE_BODY_PATH = ASSETS_DIR / "MouseBody.png"
MOUSE_BUTTON_PATHS = {                   # whole mouse with that button filled in (selected)
    "left": ASSETS_DIR / "MouseLeft.png",
    "right": ASSETS_DIR / "MouseRight.png",
    "middle": ASSETS_DIR / "MouseMiddle.png",
}
HOVER_TINT_COLOR = "#94317F"  # the mouse outline's purple; shades a button under the pointer
HOVER_TINT_STRENGTH = 0.25    # 0 = no shading, 1 = solid purple
KEYBOARD_DRAWING_PATH = ASSETS_DIR / "KeyboardDrawing.png"
KEYBOARD_DRAWING_HEIGHT = 430          # keyboard drawing height on the keyboard tab, in pixels
KEYBOARD_DRAWING_CENTER = (230, 350)   # centre of the keyboard drawing, in the window
GEAR_IMAGE_PATH = ASSETS_DIR / "Settings.png"
SETTINGS_MENU_PATH = ASSETS_DIR / "SettingsMenu.png"
SETTINGS_HEIGHT = 590                  # settings menu height, in screen pixels
CLOSE_IMAGE_PATH = ASSETS_DIR / "CloseButton.png"  # drawn on the same canvas as the menu
CHECKBOX_EMPTY_PATH = ASSETS_DIR / "CheckBoxEmpty.png"
CHECKBOX_CHECKED_PATH = ASSETS_DIR / "CheckBoxChecked.png"
CHECKBOX_SCALE = 0.3                   # checkbox artwork scale (it's drawn at full canvas size)
JITTER_PERCENT = 20                    # random jitter varies each wait/hold by up to this much
OVERLAY_COLOR = (40, 0, 35, 120)       # shadow over everything behind the settings menu (RGBA)
INPUT_IMAGE_PATH = ASSETS_DIR / "TextInput.png"
START_IMAGE_PATH = ASSETS_DIR / "StartButton.png"
STOP_IMAGE_PATH = ASSETS_DIR / "StopButton.png"  # shown (pressed in) while running
START_WIDTH = 230                      # Start button width, in screen pixels
START_CENTER = (640, 450)              # where the Start button sits, in the window
START_SHADOW_COLOR = "#7A4A73"         # drop shadow behind the Start button
START_SHADOW_OFFSET = 8                # how far the shadow sticks out (down and right)
START_PRESS_DEPTH = 6                  # how far the button sinks while running
INPUT_CENTER_X = 680                   # x of the centre of the text input boxes, in the window
TEXT_COLOR = "#94317F"                 # labels and typed text (the mouse outline's purple)
LABEL_FONT = ("Segoe Print", 17, "bold")
LABEL_THICKEN = 1                      # labels are drawn again this many px to the right: extra-bold
INPUT_FONT = ("Segoe Print", 12, "bold")
HINT_FONT = ("Segoe Print", 9, "bold")  # small hints in the settings menu
GEAR_SIZE = 52            # settings gear height, in screen pixels
GEAR_RAISE = 8            # how far above the tab row's centre the gear sits, in pixels
PANEL_COLOR = "#F4B7E7"  # sampled from the tab images so widgets blend with the panel
ASSET_SCALE = 0.25        # artwork is drawn at 3508x2480; shown at a quarter size
OUTLINE_THICKNESS = 6     # white outline around the panel and tabs, in screen pixels
SHADOW_BRIGHTNESS = 0.82  # unselected tab is darkened to this fraction of its brightness
MARGIN_TOP = 16           # background visible above the tabs
MARGIN_SIDES = 6          # background visible left, right and below the panel


def load_art(path: Path, scale: float) -> Image.Image:
    art = Image.open(path).convert("RGBA")
    return art.resize((round(art.width * scale), round(art.height * scale)), Image.LANCZOS)


def find_panel_top(art: Image.Image) -> int:
    """The y where the main panel begins (below the tabs): first opaque pixel right of the tabs."""
    alpha = art.getchannel("A")
    col_x = int(art.width * 0.7)
    return next((y for y in range(art.height) if alpha.getpixel((col_x, y)) > 128), 0)


def find_tab_x_range(art: Image.Image, panel_top: int) -> tuple[int, int]:
    """Left and right x of the tab drawn in this image (the opaque part above the panel)."""
    alpha = art.getchannel("A")
    y = panel_top // 2
    xs = [x for x in range(art.width) if alpha.getpixel((x, y)) > 128]
    return (xs[0], xs[-1]) if xs else (0, 0)


def outline_pad(thickness: int) -> int:
    """Transparent border added around artwork to make room for its outline."""
    return int(thickness / 1.5 * 3) + 1


def add_outline(art: Image.Image, thickness: int) -> Image.Image:
    """Add a white outline that follows the artwork's shape (padded by outline_pad)."""
    blur = thickness / 1.5
    pad = outline_pad(thickness)
    padded = Image.new("RGBA", (art.width + 2 * pad, art.height + 2 * pad), (0, 0, 0, 0))
    padded.paste(art, (pad, pad))
    # Grow the silhouette with a blur + steep ramp -> smooth, rounded outline
    grown = padded.getchannel("A").filter(ImageFilter.GaussianBlur(blur)).point(
        lambda a: 0 if a < 12 else min(255, (a - 12) * 40))
    outline = Image.new("RGBA", padded.size, (255, 255, 255, 255))
    outline.putalpha(grown)
    return Image.alpha_composite(outline, padded)


def build_tab_view(selected: Image.Image, others: list[Image.Image], panel_top: int) -> Image.Image:
    """The selected panel+tab on top, with the other tabs shaded and tucked behind it."""
    view = None
    for other in others:
        tab_only = other.copy()
        tab_only.paste((0, 0, 0, 0), (0, panel_top, other.width, other.height))  # keep only the tab
        r, g, b, a = add_outline(tab_only, OUTLINE_THICKNESS).split()
        shade = lambda v: int(v * SHADOW_BRIGHTNESS)
        shaded = Image.merge("RGBA", (r.point(shade), g.point(shade), b.point(shade), a))
        view = shaded if view is None else Image.alpha_composite(view, shaded)
    front = add_outline(selected, OUTLINE_THICKNESS)
    return front if view is None else Image.alpha_composite(view, front)

KEY_MAP = {
    "space": Key.space, "enter": Key.enter, "return": Key.enter,
    "tab": Key.tab, "backspace": Key.backspace, "delete": Key.delete,
    "esc": Key.esc, "escape": Key.esc,
    "up": Key.up, "down": Key.down, "left": Key.left, "right": Key.right,
    "home": Key.home, "end": Key.end,
    "page_up": Key.page_up, "page_down": Key.page_down,
    "insert": Key.insert, "caps_lock": Key.caps_lock,
    "f1": Key.f1, "f2": Key.f2, "f3": Key.f3, "f4": Key.f4,
    "f5": Key.f5, "f6": Key.f6, "f7": Key.f7, "f8": Key.f8,
    "f9": Key.f9, "f10": Key.f10, "f11": Key.f11, "f12": Key.f12,
    "ctrl": Key.ctrl, "shift": Key.shift, "alt": Key.alt,
    "ctrl_l": Key.ctrl_l, "ctrl_r": Key.ctrl_r,
    "shift_l": Key.shift_l, "shift_r": Key.shift_r,
    "alt_l": Key.alt_l, "alt_r": Key.alt_gr,
}


def key_name(key) -> str:
    """Readable name for a pynput key, e.g. F6, Space, Ctrl, A."""
    if isinstance(key, Key):
        name = key.name.removesuffix("_l").removesuffix("_r").replace("_", " ")
        return name.upper() if len(name) <= 3 else name.title()  # F6, ESC / Space, Page Up
    if getattr(key, "char", None):
        return key.char.upper()
    return f"Key {getattr(key, 'vk', '?')}"


def key_to_json(key):
    """A pynput key as something JSON can store."""
    if isinstance(key, Key):
        return {"special": key.name}
    if getattr(key, "char", None):
        return {"char": key.char}
    return {"vk": key.vk}


def key_from_json(data):
    """The reverse of key_to_json; None if the data isn't a valid key."""
    try:
        if "special" in data:
            return Key[data["special"]]
        if "char" in data and isinstance(data["char"], str) and len(data["char"]) == 1:
            return KeyCode.from_char(data["char"])
        if "vk" in data and isinstance(data["vk"], int):
            return KeyCode.from_vk(data["vk"])
    except (KeyError, TypeError):
        pass
    return None


def resolve_key(key_str: str):
    """Return a pynput key object or single character, or None if unrecognised."""
    s = key_str.strip().lower()
    if s in KEY_MAP:
        return KEY_MAP[s]
    if len(s) == 1:
        return s
    return None


class AutoClicker:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("Kyra's Auto-Clicker")
        self.root.resizable(False, False)

        self.running = False
        self.hotkey = Key.f6               # start/stop hotkey, changeable in settings
        self._capturing_hotkey = False     # True while waiting for the new hotkey to be pressed
        self._capture_ended = 0.0
        self._thread: threading.Thread | None = None
        self._mouse = MouseController()
        self._keyboard = KeyboardController()

        self._build_ui()
        self._load_settings()

        # Global hotkey listener — works even when the window is out of focus
        self._hotkey_listener = KeyboardListener(on_press=self._on_global_key)
        self._hotkey_listener.daemon = True
        self._hotkey_listener.start()

        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

    # ------------------------------------------------------------------ UI --

    def _build_ui(self):
        pad = {"padx": 12, "pady": 6}

        # --- tabbed panel (white outline, unselected tab shaded) on the background ---
        arts = {name: load_art(path, ASSET_SCALE) for name, path in TAB_IMAGE_PATHS.items()}
        panel_top = find_panel_top(arts["mouse"])
        views = {name: build_tab_view(art, [a for n, a in arts.items() if n != name], panel_top)
                 for name, art in arts.items()}

        # Trim empty transparent space so the margins below are exactly what's visible
        boxes = [v.getbbox() for v in views.values()]
        bbox = (min(b[0] for b in boxes), min(b[1] for b in boxes),
                max(b[2] for b in boxes), max(b[3] for b in boxes))
        views = {name: v.crop(bbox) for name, v in views.items()}
        view_w, view_h = bbox[2] - bbox[0], bbox[3] - bbox[1]
        win_w = view_w + 2 * MARGIN_SIDES
        win_h = view_h + MARGIN_TOP + MARGIN_SIDES
        self.root.geometry(f"{win_w}x{win_h}")

        # Converts a position in the artwork to a position in the window
        outline_px = outline_pad(OUTLINE_THICKNESS)
        off_x = MARGIN_SIDES + outline_px - bbox[0]
        off_y = MARGIN_TOP + outline_px - bbox[1]

        # Clickable area of each tab, in window coordinates
        self._tab_hitboxes = {}
        for name, art in arts.items():
            x0, x1 = find_tab_x_range(art, panel_top)
            self._tab_hitboxes[name] = (x0 + off_x, off_y, x1 + off_x, panel_top + off_y)

        bg_img = Image.open(BG_IMAGE_PATH).convert("RGB").resize((win_w, win_h), Image.LANCZOS)
        # Keep references so Tk doesn't garbage-collect the images
        self._bg_photo = ImageTk.PhotoImage(bg_img)
        self._tab_photos = {name: ImageTk.PhotoImage(v) for name, v in views.items()}

        self.canvas = tk.Canvas(self.root, width=win_w, height=win_h,
                                highlightthickness=0, borderwidth=0)
        self.canvas.pack(fill="both", expand=True)
        self.canvas.create_image(0, 0, image=self._bg_photo, anchor="nw")
        self._panel_item = self.canvas.create_image(
            MARGIN_SIDES, MARGIN_TOP, image=self._tab_photos["mouse"], anchor="nw")

        # --- big mouse drawing (mouse tab only); drawn on the same canvas as the tabs ---
        # Each button has a full-mouse image with that button filled in. The click area of
        # a button is wherever its image differs from the plain mouse.
        self._art_offset = (off_x, off_y)
        body = load_art(MOUSE_BODY_PATH, ASSET_SCALE)
        self._mouse_arts = {None: body}
        self._shade_masks = {}   # the button's filled area, darkened on hover
        self._button_masks = {}  # slightly larger, so clicks on the button's outline count too
        for btn, path in MOUSE_BUTTON_PATHS.items():
            if not path.exists():
                continue  # artwork not supplied yet
            art = load_art(path, ASSET_SCALE)
            self._mouse_arts[btn] = art
            # Compare as seen on the panel, so near-invisible stray pixels don't count
            panel = Image.new("RGBA", body.size, PANEL_COLOR)
            self._shade_masks[btn] = (
                ImageChops.difference(Image.alpha_composite(panel, body),
                                      Image.alpha_composite(panel, art)).convert("L")
                .point(lambda v: 255 if v > 40 else 0)
                .filter(ImageFilter.MedianFilter(5)))  # drop edge-smoothing noise
            self._button_masks[btn] = self._shade_masks[btn].filter(ImageFilter.MaxFilter(7))
        self._hover_btn = None
        self._mouse_photo_cache = {}  # (selected, hovered) -> PhotoImage
        self._mouse_body_item = self.canvas.create_image(off_x, off_y, anchor="nw")

        # --- keyboard drawing (keyboard tab only), in the same spot as the mouse drawing ---
        kb = Image.open(KEYBOARD_DRAWING_PATH).convert("RGBA")
        kb = kb.crop(kb.getchannel("A").point(lambda v: 255 if v > 128 else 0).getbbox())
        kb = kb.resize((round(kb.width * KEYBOARD_DRAWING_HEIGHT / kb.height), KEYBOARD_DRAWING_HEIGHT),
                       Image.LANCZOS)
        self._keyboard_drawing_photo = ImageTk.PhotoImage(kb)
        self.canvas.create_image(*KEYBOARD_DRAWING_CENTER, image=self._keyboard_drawing_photo,
                                 tags=("only_keyboard",))

        # --- settings gear, top right in the tab row ---
        gear = Image.open(GEAR_IMAGE_PATH).convert("RGBA")
        solid = gear.getchannel("A").point(lambda v: 255 if v > 128 else 0)
        gear = gear.crop(solid.getbbox())  # trim empty space (and faint stray pixels)
        gear = gear.resize((round(gear.width * GEAR_SIZE / gear.height), GEAR_SIZE), Image.LANCZOS)
        self._gear_photo = ImageTk.PhotoImage(add_outline(gear, OUTLINE_THICKNESS))
        tab_row_center_y = (MARGIN_TOP + off_y + panel_top) // 2
        gear_item = self.canvas.create_image(win_w - MARGIN_SIDES - 8, tab_row_center_y - GEAR_RAISE,
                                             image=self._gear_photo, anchor="e")
        self._gear_hitbox = self.canvas.bbox(gear_item)

        self.canvas.bind("<Button-1>", self._on_canvas_click)
        self.canvas.bind("<Motion>", self._on_canvas_motion)
        self.canvas.bind("<Leave>", lambda e: (self._set_hover(None), self._set_start_hover(False)))

        # Match widget backgrounds to the panel so they blend in
        style = ttk.Style(self.root)
        style.theme_use("clam")
        for name in ("TFrame", "TLabelframe", "TLabelframe.Label", "TLabel", "TRadiobutton"):
            style.configure(name, background=PANEL_COLOR)
        style.map("TRadiobutton", background=[("active", PANEL_COLOR)])

        # Which tab is selected: "mouse" or "keyboard"
        self.input_type = tk.StringVar(value="mouse")

        # --- mouse button: chosen by clicking the mouse drawing ---
        self.mouse_button = tk.StringVar(value="")  # nothing selected until the user clicks one
        self.mouse_button.trace_add("write", lambda *_: self._refresh_mouse_drawing())

        # --- text inputs: hand-drawn box, each a little different, with a text field on top ---
        self.interval_var = tk.StringVar(value="100")
        self.hold_var = tk.StringVar(value="0")
        self.key_var = tk.StringVar(value="space")
        numbers_only = (self.root.register(lambda s: s == "" or (s.isdigit() and len(s) <= 6)), "%P")
        input_art = Image.open(INPUT_IMAGE_PATH).convert("RGBA")
        input_art = input_art.crop(input_art.getchannel("A").point(
            lambda v: 255 if v > 128 else 0).getbbox())
        self._input_photos = []
        self._entry_windows = []  # (canvas item, Entry) for each text field
        for label, var, y, width, angle, unit, tab in (
            #  label        variable           y   width  tilt  unit  shown on
            ("Interval:", self.interval_var, 190, 190, -1.5, "ms", None),
            ("Duration:", self.hold_var,     272, 176,  1.2, "ms", None),
            ("Key:",      self.key_var,      354, 184, -0.8, "",   "keyboard"),
        ):
            tags = (f"only_{tab}",) if tab else ()
            box = input_art.resize((width, round(width * input_art.height / input_art.width)),
                                   Image.LANCZOS).rotate(angle, resample=Image.BICUBIC, expand=True)
            photo = ImageTk.PhotoImage(box)
            self._input_photos.append(photo)  # keep a reference
            self.canvas.create_image(INPUT_CENTER_X, y, image=photo, tags=tags)
            self._create_label(INPUT_CENTER_X - 105, y, text=label, anchor="e",
                               font=LABEL_FONT, fill=TEXT_COLOR, tags=tags)
            if unit:
                self.canvas.create_text(INPUT_CENTER_X + width // 2 + 8, y, text=unit, anchor="w",
                                        font=INPUT_FONT, fill=TEXT_COLOR, tags=tags)
            entry = tk.Entry(self.canvas, textvariable=var, width=round(width / 19),
                             font=INPUT_FONT, fg=TEXT_COLOR, bg="white", relief="flat", bd=0,
                             highlightthickness=0, justify="center", insertbackground=TEXT_COLOR)
            if unit:  # number fields
                entry.configure(validate="key", validatecommand=numbers_only)
            item = self.canvas.create_window(INPUT_CENTER_X, y, window=entry, tags=tags)
            self._entry_windows.append((item, entry))

        # --- Start button: hand-drawn, on a drop shadow; sinks onto the shadow while running ---
        # Start and Stop are drawn in the same spot, so both are cropped to the Start button's box
        start_art = Image.open(START_IMAGE_PATH).convert("RGBA")
        crop_box = start_art.getchannel("A").point(lambda v: 255 if v > 128 else 0).getbbox()
        self._start_photos = {}  # (running, hovered) -> PhotoImage
        for running, path in ((False, START_IMAGE_PATH), (True, STOP_IMAGE_PATH)):
            art = Image.open(path).convert("RGBA").crop(crop_box)
            art = art.resize((START_WIDTH, round(START_WIDTH * art.height / art.width)), Image.LANCZOS)
            hover = Image.blend(art, Image.new("RGBA", art.size, "black"), 0.12)
            hover.putalpha(art.getchannel("A"))
            self._start_photos[(running, False)] = ImageTk.PhotoImage(art)
            self._start_photos[(running, True)] = ImageTk.PhotoImage(hover)
        shadow = Image.new("RGBA", art.size, START_SHADOW_COLOR)
        shadow.putalpha(art.getchannel("A"))
        self._start_shadow_photo = ImageTk.PhotoImage(shadow)
        cx, cy = START_CENTER
        self.canvas.create_image(cx + START_SHADOW_OFFSET, cy + START_SHADOW_OFFSET,
                                 image=self._start_shadow_photo)
        self._start_item = self.canvas.create_image(cx, cy, image=self._start_photos[(False, False)])
        self._start_hovered = False
        self._status_item = self.canvas.create_text(
            cx + START_SHADOW_OFFSET // 2, cy + art.height // 2 + 32,
            font=INPUT_FONT, fill=TEXT_COLOR)
        self._update_start_button()

        # --- settings menu: centred on top, with everything behind it in shadow ---
        menu = Image.open(SETTINGS_MENU_PATH).convert("RGBA")
        menu_box = menu.getchannel("A").point(lambda v: 255 if v > 128 else 0).getbbox()
        menu = menu.crop(menu_box)
        menu_scale = SETTINGS_HEIGHT / menu.height
        menu = menu.resize((round(menu.width * menu_scale), SETTINGS_HEIGHT), Image.LANCZOS)
        outlined_menu = add_outline(menu, OUTLINE_THICKNESS)
        self._overlay_photo = ImageTk.PhotoImage(Image.new("RGBA", (win_w, win_h), OVERLAY_COLOR))
        self._settings_photo = ImageTk.PhotoImage(outlined_menu)
        self.canvas.create_image(0, 0, image=self._overlay_photo, anchor="nw",
                                 tags=("settings",), state="hidden")
        mx = (win_w - outlined_menu.width) // 2
        my = (win_h - outlined_menu.height) // 2
        menu_item = self.canvas.create_image(mx, my, image=self._settings_photo, anchor="nw",
                                             tags=("settings",), state="hidden")
        self._settings_bbox = (mx, my, mx + outlined_menu.width, my + outlined_menu.height)
        mx += outline_pad(OUTLINE_THICKNESS)  # (mx, my) = top-left of the menu drawing itself
        my += outline_pad(OUTLINE_THICKNESS)

        # Close button: drawn on the same canvas as the menu, so it keeps its drawn position
        close = Image.open(CLOSE_IMAGE_PATH).convert("RGBA")
        close_box = close.getchannel("A").point(lambda v: 255 if v > 128 else 0).getbbox()
        close = close.crop(close_box)
        close = close.resize((round(close.width * menu_scale), round(close.height * menu_scale)),
                             Image.LANCZOS)
        close_hover = Image.blend(close, Image.new("RGBA", close.size, TEXT_COLOR), 0.6)
        close_hover.putalpha(close.getchannel("A"))
        self._close_photos = {False: ImageTk.PhotoImage(close), True: ImageTk.PhotoImage(close_hover)}
        self._close_item = self.canvas.create_image(
            mx + round((close_box[0] - menu_box[0]) * menu_scale),
            my + round((close_box[1] - menu_box[1]) * menu_scale),
            image=self._close_photos[False], anchor="nw", tags=("settings",), state="hidden")

        # Start/stop hotkey: click the box, then press any key
        row_y = my + round(menu.height * 0.22)
        self._create_label(mx + 28, row_y, text="Start/Stop key:", anchor="w",
                           font=LABEL_FONT, fill=TEXT_COLOR, tags=("settings",), state="hidden")
        box_w = 140
        box = input_art.resize((box_w, round(box_w * input_art.height / input_art.width)),
                               Image.LANCZOS).rotate(1.0, resample=Image.BICUBIC, expand=True)
        self._hotkey_box_photo = ImageTk.PhotoImage(box)
        box_x = mx + menu.width - 28 - box_w // 2
        self._hotkey_box_item = self.canvas.create_image(box_x, row_y, image=self._hotkey_box_photo,
                                                         tags=("settings",), state="hidden")
        self._hotkey_text_item = self.canvas.create_text(box_x, row_y, font=INPUT_FONT,
                                                         fill=TEXT_COLOR, tags=("settings",),
                                                         state="hidden")
        self._hotkey_hint_item = self.canvas.create_text(
            box_x, row_y + 40, font=HINT_FONT, fill=TEXT_COLOR,
            tags=("settings",), state="hidden")
        self._update_hotkey_display()

        # Random jitter: a hand-drawn checkbox (both images cropped to the same area so they line up)
        jitter_y = row_y + 92
        self._jitter_label_item = self._create_label(
            mx + 28, jitter_y, text="Random jitter:", anchor="w", font=LABEL_FONT,
            fill=TEXT_COLOR, tags=("settings",), state="hidden")
        boxes = {checked: Image.open(path).convert("RGBA")
                 for checked, path in ((False, CHECKBOX_EMPTY_PATH), (True, CHECKBOX_CHECKED_PATH))}
        bbs = [b.getchannel("A").point(lambda v: 255 if v > 128 else 0).getbbox() for b in boxes.values()]
        union = (min(b[0] for b in bbs), min(b[1] for b in bbs), max(b[2] for b in bbs), max(b[3] for b in bbs))
        self._checkbox_photos = {}  # (checked, hovered) -> PhotoImage
        for checked, img in boxes.items():
            img = img.crop(union)
            img = img.resize((round(img.width * CHECKBOX_SCALE), round(img.height * CHECKBOX_SCALE)),
                             Image.LANCZOS)
            hover = Image.blend(img, Image.new("RGBA", img.size, TEXT_COLOR), 0.6)
            hover.putalpha(img.getchannel("A"))
            self._checkbox_photos[(checked, False)] = ImageTk.PhotoImage(img)
            self._checkbox_photos[(checked, True)] = ImageTk.PhotoImage(hover)
        # anchor "s" keeps the box itself in place; the tick sticks up above it
        self._jitter_box_item = self.canvas.create_image(
            box_x, jitter_y + img.height // 2 - 4, anchor="s", tags=("settings",), state="hidden")
        self.canvas.create_text(box_x, jitter_y + 36, font=HINT_FONT, fill=TEXT_COLOR,
                                text=f"timing varies ±{JITTER_PERCENT}%",
                                tags=("settings",), state="hidden")
        self.jitter_enabled = False
        self._jitter_hovered = False
        self._update_jitter_checkbox()

        self._settings_open = False
        self._close_hovered = False
        self.root.bind("<Escape>", self._on_escape)

        self._on_type_change()

    def _on_type_change(self):
        """Show the controls for the selected tab and hide the other tab's."""
        is_mouse = self.input_type.get() == "mouse"
        self.canvas.itemconfigure("only_keyboard", state="hidden" if is_mouse else "normal")
        self.canvas.itemconfigure(self._mouse_body_item, state="normal" if is_mouse else "hidden")
        self._refresh_mouse_drawing()

    def _refresh_mouse_drawing(self):
        """Show the mouse with the selected button filled in and the hovered button shaded."""
        selected = self.mouse_button.get()
        if selected not in self._mouse_arts:
            selected = None  # no art for this button yet -> plain mouse
        key = (selected, self._hover_btn)
        if key not in self._mouse_photo_cache:
            img = self._mouse_arts[selected]
            if self._hover_btn:
                tint = Image.new("RGBA", img.size, HOVER_TINT_COLOR)
                tinted = Image.blend(img, tint, HOVER_TINT_STRENGTH)
                tinted.putalpha(img.getchannel("A"))
                img = Image.composite(tinted, img, self._shade_masks[self._hover_btn])
            self._mouse_photo_cache[key] = ImageTk.PhotoImage(img)
        self.canvas.itemconfigure(self._mouse_body_item, image=self._mouse_photo_cache[key])

    def _set_hover(self, btn):
        if btn != self._hover_btn:
            self._hover_btn = btn
            self._refresh_mouse_drawing()

    def _mouse_button_at(self, x, y):
        if self.input_type.get() != "mouse":
            return None
        ax, ay = x - self._art_offset[0], y - self._art_offset[1]
        for btn, mask in self._button_masks.items():
            if 0 <= ax < mask.width and 0 <= ay < mask.height and mask.getpixel((ax, ay)):
                return btn
        return None

    def _tab_at(self, x, y):
        for name, (x0, y0, x1, y1) in self._tab_hitboxes.items():
            if x0 <= x <= x1 and y0 <= y <= y1:
                return name
        return None

    def _create_label(self, x, y, **options):
        """Canvas text drawn extra-thick: copies shifted right by 1px under the main text.
        Returns the main text item (the copies share its tags, so they show/hide with it)."""
        for dx in range(1, LABEL_THICKEN + 1):
            self.canvas.create_text(x + dx, y, **options)
        return self.canvas.create_text(x, y, **options)

    def _update_start_button(self):
        """Start, or Stop pressed in (sunk onto its shadow) while running; darker while hovered."""
        cx, cy = START_CENTER
        sink = START_PRESS_DEPTH if self.running else 0
        self.canvas.coords(self._start_item, cx + sink, cy + sink)
        self.canvas.itemconfigure(self._start_item,
                                  image=self._start_photos[(self.running, self._start_hovered)])
        self.canvas.itemconfigure(self._status_item,
                                  text=f"Running… ({key_name(self.hotkey)} to stop)" if self.running
                                  else f"{key_name(self.hotkey)} to start")

    def _on_start_button(self, x, y):
        x0, y0, x1, y1 = self.canvas.bbox(self._start_item)
        return x0 <= x <= x1 and y0 <= y <= y1

    def _set_start_hover(self, hovered):
        if hovered != self._start_hovered:
            self._start_hovered = hovered
            self._update_start_button()

    def _on_gear(self, x, y):
        x0, y0, x1, y1 = self._gear_hitbox
        return x0 <= x <= x1 and y0 <= y <= y1

    def _on_canvas_click(self, event):
        if self._settings_open:
            if self._on_item(self._close_item, event.x, event.y) \
                    or not self._in_settings_menu(event.x, event.y):
                self.close_settings()  # the close button, or clicking the shadow
            elif self._on_item(self._hotkey_box_item, event.x, event.y):
                self._start_hotkey_capture()
            elif self._on_jitter_row(event.x, event.y):
                self.jitter_enabled = not self.jitter_enabled
                self._update_jitter_checkbox()
            return
        if self._on_gear(event.x, event.y):
            self.open_settings()
            return
        if self._on_start_button(event.x, event.y):
            self.toggle()
            return
        btn = self._mouse_button_at(event.x, event.y)
        if btn:
            self.mouse_button.set(btn)
            return
        tab = self._tab_at(event.x, event.y)
        if tab and tab != self.input_type.get():
            self.select_tab(tab)

    def _on_canvas_motion(self, event):
        if self._settings_open:  # nothing behind the menu reacts while it's open
            on_close = self._on_item(self._close_item, event.x, event.y)
            if on_close != self._close_hovered:
                self._close_hovered = on_close
                self.canvas.itemconfigure(self._close_item, image=self._close_photos[on_close])
            on_jitter = self._on_jitter_row(event.x, event.y)
            if on_jitter != self._jitter_hovered:
                self._jitter_hovered = on_jitter
                self._update_jitter_checkbox()
            on_box = self._on_item(self._hotkey_box_item, event.x, event.y)
            self.canvas.configure(cursor="hand2" if on_close or on_box or on_jitter else "")
            return
        hovered_btn = self._mouse_button_at(event.x, event.y)
        self._set_hover(hovered_btn)
        on_start = self._on_start_button(event.x, event.y)
        self._set_start_hover(on_start)
        clickable = (self._tab_at(event.x, event.y) or self._on_gear(event.x, event.y)
                     or hovered_btn or on_start)
        self.canvas.configure(cursor="hand2" if clickable else "")

    def open_settings(self):
        if self._settings_open:
            return
        self._settings_open = True
        self._set_hover(None)
        self._set_start_hover(False)
        self.canvas.configure(cursor="")
        # Text fields always draw on top of the canvas, so the shadow can't cover them.
        # Swap each visible one for plain text (which the shadow does cover) while open.
        for item, entry in self._entry_windows:
            if self.canvas.itemcget(item, "state") != "hidden":
                x, y = self.canvas.coords(item)
                self.canvas.create_text(x, y, text=entry.get(), font=INPUT_FONT,
                                        fill=TEXT_COLOR, tags=("entry_stand_in",))
                self.canvas.itemconfigure(item, state="hidden")
        self.canvas.tag_raise("settings")
        self.canvas.itemconfigure("settings", state="normal")

    def close_settings(self):
        if not self._settings_open:
            return
        self._settings_open = False
        self._capturing_hotkey = False  # closing cancels picking a new hotkey
        self._update_hotkey_display()
        self.canvas.itemconfigure("settings", state="hidden")
        self.canvas.delete("entry_stand_in")
        for item, _ in self._entry_windows:
            self.canvas.itemconfigure(item, state="normal")
        self._on_type_change()  # re-hides the fields that belong to the other tab
        self._save_settings()

    def _on_item(self, item, x, y):
        x0, y0, x1, y1 = self.canvas.bbox(item)
        return x0 <= x <= x1 and y0 <= y <= y1

    def _in_settings_menu(self, x, y):
        x0, y0, x1, y1 = self._settings_bbox
        return x0 <= x <= x1 and y0 <= y <= y1

    def select_tab(self, name):
        self.input_type.set(name)
        self.canvas.itemconfigure(self._panel_item, image=self._tab_photos[name])
        self._on_type_change()

    # ----------------------------------------------------------- core logic --

    @staticmethod
    def _read_ms(var, minimum):
        """Milliseconds typed in a box; an empty box counts as the minimum."""
        try:
            return max(minimum, int(var.get()))
        except ValueError:
            return minimum

    def _perform_action(self):
        hold_sec = self._jittered(self._read_ms(self.hold_var, minimum=0)) / 1000.0

        if self.input_type.get() == "mouse":
            btn = {"left": Button.left, "right": Button.right,
                   "middle": Button.middle}[self.mouse_button.get()]
            self._mouse.press(btn)
            if hold_sec > 0:
                time.sleep(hold_sec)
            self._mouse.release(btn)
        else:
            key = resolve_key(self.key_var.get())
            if key is None:
                return
            self._keyboard.press(key)
            if hold_sec > 0:
                time.sleep(hold_sec)
            self._keyboard.release(key)

    def _run_loop(self):
        while self.running:
            self._perform_action()
            # Sleep in small chunks so stopping is responsive
            wait_ms = max(1.0, self._jittered(self._read_ms(self.interval_var, minimum=1)))
            deadline = time.monotonic() + wait_ms / 1000.0
            while self.running and time.monotonic() < deadline:
                time.sleep(0.01)

    # --------------------------------------------------- global hotkey --

    def _on_global_key(self, key):
        # Runs on pynput's thread: schedule work on the tkinter thread to avoid cross-thread UI updates
        if self._capturing_hotkey:
            self.root.after(0, self._finish_hotkey_capture, key)
        elif key == self.hotkey:
            self.root.after(0, self.toggle)

    # ------------------------------------------------- hotkey setting --

    def _update_hotkey_display(self):
        if self._capturing_hotkey:
            text, hint = "press a key…", "Esc to cancel"
        else:
            text, hint = key_name(self.hotkey), "click to change"
        self.canvas.itemconfigure(self._hotkey_text_item, text=text)
        self.canvas.itemconfigure(self._hotkey_hint_item, text=hint)

    def _update_jitter_checkbox(self):
        self.canvas.itemconfigure(
            self._jitter_box_item, image=self._checkbox_photos[(self.jitter_enabled, self._jitter_hovered)])

    def _on_jitter_row(self, x, y):
        return self._on_item(self._jitter_box_item, x, y) or self._on_item(self._jitter_label_item, x, y)

    def _jittered(self, ms):
        """ms, randomly varied by up to ±JITTER_PERCENT when jitter is on."""
        if not self.jitter_enabled or ms == 0:
            return ms
        return max(0.0, ms * (1 + random.uniform(-JITTER_PERCENT, JITTER_PERCENT) / 100))

    def _start_hotkey_capture(self):
        self._capturing_hotkey = True
        self._update_hotkey_display()

    def _finish_hotkey_capture(self, key):
        if not self._capturing_hotkey:
            return
        self._capturing_hotkey = False
        self._capture_ended = time.monotonic()
        if key != Key.esc:  # Esc cancels and keeps the old key
            self.hotkey = key
        self._update_hotkey_display()
        self._update_start_button()  # "<key> to start" text

    def _on_escape(self, event):
        # Esc while picking a hotkey only cancels the picking (handled by the key listener)
        if self._capturing_hotkey or time.monotonic() - self._capture_ended < 0.5:
            return
        self.close_settings()

    def _on_close(self):
        self.running = False
        self._save_settings()
        self._hotkey_listener.stop()
        self.root.destroy()

    # ------------------------------------------------- saved settings --

    def _save_settings(self):
        data = {
            "tab": self.input_type.get(),
            "mouse_button": self.mouse_button.get(),
            "interval_ms": self.interval_var.get(),
            "hold_ms": self.hold_var.get(),
            "key": self.key_var.get(),
            "hotkey": key_to_json(self.hotkey),
            "jitter": self.jitter_enabled,
        }
        try:
            SETTINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
            SETTINGS_FILE.write_text(json.dumps(data, indent=2), encoding="utf-8")
        except OSError:
            pass  # not being able to save shouldn't stop the app

    def _load_settings(self):
        try:
            data = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return  # first launch, or an unreadable file: keep the defaults
        if not isinstance(data, dict):
            return
        # Each value is checked, so a hand-edited or outdated file can't break anything
        if str(data.get("interval_ms", "")).isdigit():
            self.interval_var.set(str(data["interval_ms"]))
        if str(data.get("hold_ms", "")).isdigit():
            self.hold_var.set(str(data["hold_ms"]))
        if isinstance(data.get("key"), str):
            self.key_var.set(data["key"])
        if data.get("mouse_button") in ("", "left", "right", "middle"):
            self.mouse_button.set(data["mouse_button"])
        if isinstance(data.get("jitter"), bool):
            self.jitter_enabled = data["jitter"]
            self._update_jitter_checkbox()
        hotkey = key_from_json(data.get("hotkey"))
        if hotkey is not None:
            self.hotkey = hotkey
            self._update_hotkey_display()
            self._update_start_button()
        if data.get("tab") in ("mouse", "keyboard"):
            self.select_tab(data["tab"])

    # ------------------------------------------------------- start / stop --

    def toggle(self):
        if self.running:
            self.stop()
        else:
            self.start()

    def start(self):
        if self.input_type.get() == "mouse" and not self.mouse_button.get():
            messagebox.showinfo("Pick a Button",
                                "Click a button on the mouse drawing to choose which one to auto-click.")
            return
        if self.input_type.get() == "keyboard":
            if resolve_key(self.key_var.get()) is None:
                messagebox.showerror(
                    "Invalid Key",
                    f"'{self.key_var.get()}' is not a recognised key.\n"
                    "Use a single character or a name like: space, enter, f1, …"
                )
                return

        self.running = True
        self._update_start_button()
        self._thread = threading.Thread(target=self._run_loop, daemon=True)
        self._thread.start()

    def stop(self):
        self.running = False
        self._update_start_button()


def main():
    # Give the app its own taskbar identity, so Windows shows our icon instead of Python's
    try:
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("BeepInc.AutoClicker")
    except (AttributeError, OSError):
        pass  # not on Windows
    root = tk.Tk()
    try:
        root.iconbitmap(default=str(ICON_ICO_PATH))  # window corner + taskbar (all sizes)
    except tk.TclError:
        root.iconphoto(True, tk.PhotoImage(file=str(ICON_PNG_PATH)))
    AutoClicker(root)
    root.mainloop()


if __name__ == "__main__":
    main()
