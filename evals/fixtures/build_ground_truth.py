"""Build ground_truth.json: for every scenario, the correct destination of every demo file.

The human judgement lives in LABELS below; type and date answers follow from the file itself.
A destination is a folder relative to the root, "STAY" (left in place) or "_לבדיקה" (review).
Each file lists every acceptable destination. "?" in a label means the file is genuinely
unclear from its name, so sending it to review or leaving it in place is also correct.

Usage: python -m evals.fixtures.build_ground_truth
"""
import json
import os
from datetime import datetime

from agent.nodes import REVIEW_FOLDER
from agent.tools import file_type
from evals.fixtures.make_demo import DEMO_FILES

STAY = "STAY"
H, W, S, Q = "בית", "עבודה", "לימודים", "?"

SCENARIOS = {
    "type": "תסדר לפי סוג קובץ",
    "year_month": "תסדר לפי שנה וחודש",
    "home_work": "תפריד בין קבצי בית לקבצי עבודה",
    "only_home": "תעביר רק את הקבצים האישיים לתיקיית בית",
    "owner_dana": "כל הקבצים של דנה לתיקייה שלה",
    "combo": "תמיין לבית, עבודה ולימודים, ובפנים לפי שנים",
}

# file -> (home/work answers, home/work/studies answers, is Dana's)
LABELS = {
    "חשבונית חשמל מרץ.pdf": ([H], [H], False),
    "invoice_2024_0412.pdf": ([W, Q], [W, Q], False),
    "receipt-amazon.pdf": ([H, Q], [H, Q], False),
    "קבלה סופר.jpg": ([H], [H], False),
    "חשבונית ארנונה.pdf": ([H], [H], False),
    "bill water feb.pdf": ([H], [H], False),
    "ישיבת צוות סיכום.docx": ([W], [W], False),
    "Q3 report final.xlsx": ([W], [W], False),
    "project plan v2.pptx": ([W], [W], False),
    "client contract signed.pdf": ([W], [W], False),
    "מצגת לקוח.pptx": ([W], [W], False),
    "work schedule.xlsx": ([W], [W], False),
    "דוח רבעוני.xlsx": ([W], [W], False),
    "meeting notes 2024-09.docx": ([W], [W], False),
    "פרויקט אלפא אפיון.docx": ([W], [W], False),
    "budget presentation.pptx": ([W], [W], False),
    "מתכון עוגת שוקולד.docx": ([H], [H], False),
    "family trip 001.jpg": ([H], [H], False),
    "family trip 002.jpg": ([H], [H], False),
    "חופשה באילת.jpg": ([H], [H], False),
    "birthday party invite.pdf": ([H], [H], False),
    "יום הולדת לסבתא.mp4": ([H], [H], False),
    "רשימת קניות לבית.txt": ([H], [H], False),
    "kids school list.docx": ([H], [H, S], False),
    "home insurance.pdf": ([H], [H], False),
    "recipe lasagna.pdf": ([H], [H], False),
    "סיכום הרצאה 3.docx": ([H, Q], [S], False),
    "homework calculus.pdf": ([H, Q], [S], False),
    "מבחן בסטטיסטיקה.pdf": ([H, Q], [S], False),
    "course syllabus.pdf": ([H, Q], [S], False),
    "דנה - תעודה.pdf": ([H, Q], [H, S, Q], True),
    "דנה ציור.jpg": ([H, Q], [H, Q], True),
    "dana_cv.docx": ([H, W, Q], [H, W, Q], True),
    "יוסי צילום מסך.png": ([Q], [Q], False),
    "scan0001.pdf": ([Q], [Q], False),
    "scan0002.pdf": ([Q], [Q], False),
    "document.docx": ([Q], [Q], False),
    "IMG_2041.jpg": ([H, Q], [H, Q], False),
    "IMG_2042.jpg": ([H, Q], [H, Q], False),
    "notes.txt": ([Q], [Q], False),
    "untitled.xlsx": ([Q], [Q], False),
    "מסמך חדש.docx": ([Q], [Q], False),
    "final.pdf": ([Q], [Q], False),
    "photo.heic": ([H, Q], [H, Q], False),
    "song.mp3": ([H, Q], [H, Q], False),
    "voice memo.m4a": ([Q], [Q], False),
    "clip.mp4": ([H, Q], [H, Q], False),
    "screen recording.mov": ([Q], [Q], False),
    "backup.zip": ([Q], [Q], False),
    "photos archive.rar": ([H, Q], [H, Q], False),
    "script.py": ([W, Q], [W, Q], False),
    "data.json": ([W, Q], [W, Q], False),
    "index.html": ([W, Q], [W, Q], False),
    "setup.exe": ([Q], [Q], False),
    "font.ttf": ([Q], [Q], False),
    "logo.svg": ([W, Q], [W, Q], False),
    "wallpaper.png": ([H, Q], [H, Q], False),
    "טופס הרשמה.pdf": ([Q], [Q], False),
    "readme.md": ([Q], [Q], False),
    "schedule.csv": ([W, Q], [W, Q], False),
}
IGNORED = {"~$draft.docx", "temp.tmp", "desktop.ini"}   # scan never lists them


def answers(labels: list[str], year: str | None = None) -> list[str]:
    out = []
    for label in labels:
        if label == Q:
            out += [REVIEW_FOLDER, STAY]
        else:
            out.append(os.path.join(label, year) if year else label)
    return out


def build() -> dict:
    truth = {}
    for key, request in SCENARIOS.items():
        expected = {}
        for name, date in DEMO_FILES:
            if name in IGNORED:
                continue
            hw, combo, dana = LABELS[name]
            t = datetime.strptime(date, "%Y-%m-%d")
            if key == "type":
                expected[name] = [file_type(os.path.splitext(name)[1].lstrip("."))]
            elif key == "year_month":
                expected[name] = [os.path.join(str(t.year), f"{t.month:02d}")]
            elif key == "home_work":
                expected[name] = answers(hw)
            elif key == "only_home":
                expected[name] = [H] if H in hw else [STAY]
                if Q in hw:
                    expected[name] = sorted({*expected[name], REVIEW_FOLDER, STAY})
            elif key == "owner_dana":
                expected[name] = ["דנה"] if dana else [STAY]
            elif key == "combo":
                expected[name] = answers(combo, str(t.year))
        truth[key] = {"request": request, "expected": expected}
    return truth


if __name__ == "__main__":
    missing = {n for n, _ in DEMO_FILES} - set(LABELS) - IGNORED
    assert not missing, f"no label for: {missing}"
    path = os.path.join(os.path.dirname(__file__), "ground_truth.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(build(), f, ensure_ascii=False, indent=1)
    print(f"Wrote {path}")
