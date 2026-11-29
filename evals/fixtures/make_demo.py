"""Create a demo folder of ~60 files with Hebrew/English names and fixed modification dates.

Usage: python evals/fixtures/make_demo.py <empty-or-new-folder>
"""
import os
import sys
from datetime import datetime

DEMO_FILES = [
    # invoices
    ("חשבונית חשמל מרץ.pdf", "2025-03-14"), ("invoice_2024_0412.pdf", "2024-04-12"),
    ("receipt-amazon.pdf", "2024-11-20"), ("קבלה סופר.jpg", "2025-01-05"),
    ("חשבונית ארנונה.pdf", "2023-07-30"), ("bill water feb.pdf", "2025-02-11"),
    # work
    ("ישיבת צוות סיכום.docx", "2025-02-10"), ("Q3 report final.xlsx", "2024-10-01"),
    ("project plan v2.pptx", "2024-06-15"), ("client contract signed.pdf", "2023-12-03"),
    ("מצגת לקוח.pptx", "2025-04-22"), ("work schedule.xlsx", "2025-05-02"),
    ("דוח רבעוני.xlsx", "2024-07-08"), ("meeting notes 2024-09.docx", "2024-09-17"),
    ("פרויקט אלפא אפיון.docx", "2023-11-25"), ("budget presentation.pptx", "2025-03-03"),
    # home
    ("מתכון עוגת שוקולד.docx", "2023-08-19"), ("family trip 001.jpg", "2024-08-02"),
    ("family trip 002.jpg", "2024-08-02"), ("חופשה באילת.jpg", "2025-04-10"),
    ("birthday party invite.pdf", "2024-05-21"), ("יום הולדת לסבתא.mp4", "2023-10-14"),
    ("רשימת קניות לבית.txt", "2025-05-12"), ("kids school list.docx", "2024-08-28"),
    ("home insurance.pdf", "2023-09-09"), ("recipe lasagna.pdf", "2024-12-24"),
    # studies
    ("סיכום הרצאה 3.docx", "2024-11-05"), ("homework calculus.pdf", "2025-01-14"),
    ("מבחן בסטטיסטיקה.pdf", "2024-02-20"), ("course syllabus.pdf", "2023-10-22"),
    # owners
    ("דנה - תעודה.pdf", "2024-06-30"), ("דנה ציור.jpg", "2025-01-19"),
    ("dana_cv.docx", "2024-03-07"), ("יוסי צילום מסך.png", "2025-02-27"),
    # ambiguous
    ("scan0001.pdf", "2024-02-14"), ("scan0002.pdf", "2024-02-14"),
    ("document.docx", "2023-06-01"), ("IMG_2041.jpg", "2024-07-19"),
    ("IMG_2042.jpg", "2024-07-19"), ("notes.txt", "2025-01-30"),
    ("untitled.xlsx", "2023-05-15"), ("מסמך חדש.docx", "2025-03-22"),
    ("final.pdf", "2024-10-31"), ("photo.heic", "2025-04-01"),
    # other types
    ("song.mp3", "2023-04-18"), ("voice memo.m4a", "2025-02-02"),
    ("clip.mp4", "2024-01-09"), ("screen recording.mov", "2025-05-06"),
    ("backup.zip", "2024-09-01"), ("photos archive.rar", "2023-12-30"),
    ("script.py", "2025-03-29"), ("data.json", "2024-11-11"),
    ("index.html", "2023-08-08"), ("setup.exe", "2024-04-04"),
    ("font.ttf", "2023-03-03"), ("logo.svg", "2024-12-12"),
    ("wallpaper.png", "2023-01-20"), ("טופס הרשמה.pdf", "2025-05-15"),
    ("readme.md", "2024-02-29"), ("schedule.csv", "2025-01-01"),
    # must be ignored by scan
    ("~$draft.docx", "2025-05-01"), ("temp.tmp", "2025-05-01"), ("desktop.ini", "2025-05-01"),
]


def make_demo(folder: str) -> None:
    if os.path.isdir(folder) and os.listdir(folder):
        sys.exit(f"Folder is not empty: {folder}")
    os.makedirs(folder, exist_ok=True)
    for name, date in DEMO_FILES:
        path = os.path.join(folder, name)
        with open(path, "w", encoding="utf-8") as f:
            f.write(f"demo file: {name}\n")
        ts = datetime.strptime(date, "%Y-%m-%d").replace(hour=12).timestamp()
        os.utime(path, (ts, ts))
    print(f"Created {len(DEMO_FILES)} files in {folder}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    make_demo(sys.argv[1])
