from io import BytesIO

from PIL import Image, ImageDraw, ImageFont


# Fictional records used by the classroom demonstration.
FAULTS = [
    ("Flickering ceiling light", "Electrical", "Academic Block", 229, 373, "First floor", "Room B-102",
     "The second ceiling light from the door flickers during lectures.", "low", "verified", 1),
    ("Lab workstation won’t boot", "IT & Network", "Labs", 518, 380, "Ground floor", "Lab L-03",
     "The workstation next to the door stops at the boot screen after being powered on.", "normal", "verified", 0),
    ("Air conditioner blowing warm air", "Cooling & Ventilation", "Academic Block", 301, 417, "First floor", "Seminar Room",
     "The wall-mounted unit runs continuously but blows warm air during afternoon classes.", "high", "returned", 1),
    ("Reading-room desk leg is loose", "Furniture", "Library", 404, 151, "First floor", "Reading Room",
     "The front leg on the third desk near the window shifts when someone leans on it.", "normal", "awaiting_verification", 1),
    ("Water leaking under sink", "Plumbing", "Services", 816, 140, "Ground floor", "Washroom",
     "Water collects beneath the left sink and spreads across the floor after use.", "urgent", "in_progress", 1),
    ("Library access point offline", "IT & Network", "Library", 501, 120, "Ground floor", "Study Area",
     "The access point above the study area has no status light. Nearby devices cannot connect.", None, "flagged", 0),
    ("Lab Wi-Fi drops during practicals", "IT & Network", "Labs", 558, 397, "Ground floor", "Lab L-02",
     "Connections drop repeatedly near the back row. Other parts of the lab stay connected.", "high", "assigned", 0),
    ("Projector won’t turn on", "Electrical", "Academic Block", 313, 411, "Second floor", "Room B-204",
     "The projector shows no power light when switched on. It is mounted above the second row.", None, "submitted", 0),
]

REPAIR_NOTES = {
    "Electrical": "Replaced the failing fitting and tested the light at the wall switch.",
    "IT & Network": "Reseated the storage connector and completed three successful test boots.",
    "Cooling & Ventilation": "Cleaned the filter and restarted the unit to check cooling.",
    "Furniture": "Tightened both front brackets and checked the desk for movement under load.",
}


def example_image(title, category, after=False):
    image = Image.new("RGB", (920, 530), "#dce3e9")
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 0, 920, 375), fill="#e8e9e4")
    draw.rectangle((0, 375, 920, 530), fill="#c3cdd6")
    for x in range(-200, 1200, 130):
        draw.line((x, 530, (x + 450) // 2, 375), fill="#b1bfcb", width=2)
    draw.ellipse((235, 334, 680, 385), fill="#b3bcc1")
    ink = "#2e4355"
    if category == "Furniture":
        draw.polygon(((279, 198), (590, 198), (640, 242), (251, 242)), fill="#a67d55")
        draw.rectangle((251, 242, 640, 258), fill="#886343")
        draw.rectangle((280, 257, 299, 360), fill=ink)
        draw.line((596, 255, 596 if after else 626, 356), fill=ink, width=19)
    elif category == "Plumbing":
        draw.rounded_rectangle((287, 151, 640, 204), radius=17, fill="#f8faf9", outline=ink, width=4)
        draw.line((457, 206, 457, 302, 511, 302, 511, 269), fill="#768b99", width=16, joint="curve")
        draw.ellipse((412, 337, 533, 363), fill="#92bdcc")
    elif category == "Cooling & Ventilation":
        draw.rounded_rectangle((277, 153, 646, 268), radius=17, fill="#f9faf8", outline=ink, width=4)
        for y in range(232, 256, 7):
            draw.line((311, y, 610, y), fill="#a0abb0", width=3)
        draw.ellipse((594, 184, 603, 193), fill="#388571" if after else "#9b5848")
    elif category == "IT & Network" and "workstation" in title:
        draw.rounded_rectangle((274, 126, 640, 294), radius=13, fill=ink)
        draw.rectangle((292, 144, 622, 272), fill="#3e7393" if after else "#222f3b")
        draw.rectangle((445, 295, 470, 336), fill=ink)
        draw.rounded_rectangle((396, 336, 518, 349), radius=4, fill=ink)
    else:
        draw.rounded_rectangle((278, 166, 636, 264), radius=15, fill="#f6f7f4", outline=ink, width=4)
        draw.rounded_rectangle((319, 193, 595, 232), radius=7, fill="#fff4c9" if after else "#b2bfc4")
        draw.ellipse((596, 240, 609, 253), fill="#388571" if after else "#9b5848")

    draw.rounded_rectangle((29, 27, 212, 60), radius=8, fill="#fff")
    draw.text((42, 34), "SAMPLE EVIDENCE", font=ImageFont.load_default(size=16), fill=ink)
    draw.rounded_rectangle((29, 413, 891, 501), radius=12, fill="#fff")
    draw.text((50, 429), title, font=ImageFont.load_default(size=22), fill=ink)
    draw.text((50, 464), "AFTER REPAIR" if after else "ORIGINAL REPORT",
              font=ImageFont.load_default(size=15), fill="#4d6980")
    output = BytesIO()
    image.save(output, "JPEG", quality=84, optimize=True)
    return output.getvalue()
