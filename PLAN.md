# File Organizer Agent — תוכנית ביצוע

פרויקט סיום, קורס פיתוח מערכות מבוססות LLMs · LangGraph + OpenRouter + LangSmith · מסלול CLI

> **משפט המשימה:** אייג'נט שמקבל תיקייה מקומית ובקשת מיון בשפה חופשית (עברית או אנגלית), מציג תוכנית העברה מוסברת, ומבצע אותה רק אחרי אישור המשתמש, עם אפשרות ביטול מלא.

---

## 1. תחום (Scope)

### בתחום
- מיון קבצים בתיקייה אחת (כולל תתי-תיקיות, לפי בחירה)
- מיון לפי סוג, תאריך, או קטגוריות תוכן לפי שם הקובץ
- קטגוריות דינמיות מתוך הבקשה; ברירת מחדל: עבודה, בית, חשבוניות, תמונות, אחר
- שאלות על התוכנית ("למה הקובץ הזה הולך לחשבוניות?")
- ביטול הריצה האחרונה (`undo`)

### מחוץ לתחום (סירוב מנומק)
- כל שאלה שאינה מיון קבצים (מתכונים, ידע כללי, קוד)
- **מחיקת קבצים**: האייג'נט לא מוחק לעולם, רק יוצר תיקיות ומעביר
- עריכת תוכן קבצים או שינוי שמות לפי תוכן
- תיקיות מערכת (`C:\Windows`, `Program Files` וכו')
- קריאת תוכן הקבצים: הסיווג לפי שם, סיומת ומטא-דאטה בלבד (קריאת תוכן מתוכננת כבונוס, סעיף 12)

### מודל המיון: רשימת רמות (`levels`)

כל בקשה מתורגמת לרשימה מסודרת של רמות תיקיות. כל רמה היא אחת מ-`type`, `category`, `year` או `month`. נתיב היעד נבנה מחיבור הרמות, כך שאפשר לשלב ביניהן בלי קוד נוסף לכל תרחיש.

| תרחיש | `levels` | פרמטרים | דוגמת בקשה ← יעד |
|---|---|---|---|
| מיון לפי סוג | `[type]` | — | "תסדר לפי סוג קובץ" ← `תמונות\` |
| מיון לפי תאריך | `[year, month]` | — | "לפי שנה וחודש" ← `2025\03\` |
| בית / עבודה | `[category]` | `categories: [בית, עבודה]` | "תפריד בין בית לעבודה" ← `עבודה\` |
| רק אישי לבית | `[category]` | `only: [בית]` · השאר נשארים במקום | "רק את האישיים לתיקיית בית" ← `בית\` |
| לפי בעלים | `[category]` | `keyword_rules: {"דנה": "דנה"}` | "של דנה לתיקייה שלה" ← `דנה\` |
| **שילוב** | `[category, year]` | `categories: [בית, עבודה, לימודים]` | "בית, עבודה ולימודים, ובפנים לפי שנים" ← `לימודים\2024\` |

- מקסימום 3 רמות. הקטגוריות דינמיות לפי הבקשה; קובץ שלא שייך לאף אחת מהן מטופל לפי מדיניות ה-fallback.
- השורות בטבלה הן דוגמאות בלבד. כל קטגוריה שהמשתמש מציין (טיולים, לימודים, מסיבות וכו') נתמכת, וגם `only` עובד עם כל קטגוריה.
- לקטגוריה שאין לה מילות מפתח מובנות, `scope_intent` מחזיר גם מילות מפתח בעברית ובאנגלית (למשל "טיול" ← `טיול, trip, vacation, חופשה`) בתוך `keyword_rules`, כך ששכבת הכללים ב-`classify` תופסת את הקבצים הברורים בלי קריאת LLM נוספת.
- "בעלים" מזוהה לפי מילות מפתח בשם הקובץ שהמשתמש מגדיר. שדה ה-Owner של Windows אינו אמין למטרה זו, כי כמעט תמיד מופיע בו המשתמש המקומי.

---

## 2. ארכיטקטורה: גרף LangGraph

מקרא: **[DET]** דטרמיניסטי · **[LLM]** · **[HITL]** `interrupt()` · **[MCP]** כלי MCP. עד 3 קריאות LLM בריצה רגילה.

```
intake → scope_intent → scan → classify → plan → safety_gate → evaluator → approval → execute → report
              │                    ▲                               │            │
              ├─ out_of_scope → END│                               │            └─ N → END
              └─ needs_clarification (interrupt) ↺                 └─ issues → classify (פעם אחת)
```

| # | נוד | סוג | תפקיד |
|---|---|---|---|
| 1 | `intake` | DET | אימות שהנתיב קיים, שהוא תיקייה ושאינו תיקיית מערכת. כישלון ← הודעת שגיאה ← END |
| 2 | `scope_intent` | LLM (structured output) + HITL | **GuardRail + Intent Parser** בקריאה אחת: מחזיר JSON לפי סכמת Pydantic (סעיף 4). `out_of_scope` ← refuse ← END · `needs_clarification` ← interrupt (שאלה למשתמש) ← חזרה לנוד · JSON לא תקין ← ניסיון חוזר אחד, ואז סירוב בטוח |
| 3 | `scan` | MCP: `list_files` | שם, סיומת, נתיב, גודל, תאריך שינוי. החרגה של קבצים מוסתרים, זמניים (`~$*`, `*.tmp`) ו-`desktop.ini`. תקרה: 1,000 קבצים |
| 4 | `classify` | כללים + LLM לעמומים בלבד | שכבה 1: סיומת ← סוג (מסמכים, תמונות, אודיו, וידאו, ארכיונים, קוד, אחר). שכבה 2 (רק כש-`category` ב-`levels`): מילות מפתח בעברית ובאנגלית, ואחריהן **קריאת LLM אחת מקובצת (batch)** לכל הקבצים שנשארו עמומים. לכל קובץ: `category, confidence, reason, source(rule\|llm)` |
| 5 | `plan` | DET + HITL | בונה פעולות `MOVE \| NOOP` עם `from, to, reason, confidence`. היעד: `root\<level1>\<level2>\...` (שנה/חודש מ-mtime). קבצים עם confidence < 0.6 ← מדיניות fallback. אם המשתמש לא ציין מדיניות, interrupt שואל: `REVIEW` (לתיקיית `_לבדיקה`) / `KEEP` (להשאיר במקום) / `TARGET` (נתיב ידני שמאומת) |
| 6 | `safety_gate` | DET (Gate) | כל יעד בתוך תיקיית השורש (חסימת `..`) · אין דריסה: התנגשות שם ← סיומת `(1)` · אין פעולת מחיקה · קובץ נעול ← מסומן כדילוג. כשל ← END עם הסבר |
| 7 | `evaluator` | LLM | בודק את התוכנית מול הבקשה המקורית (למשל: ב"רק אישי לבית" אף קובץ עבודה לא זז). מחזיר `pass \| issues[]`. issues ← חזרה ל-`classify` עם המשוב (**פעם אחת לכל היותר**), אחר כך ממשיכים ומציגים את האזהרות למשתמש |
| 8 | `approval` | HITL | תצוגה מקדימה: טבלת סיכום לפי תיקיית יעד, 10 פעולות לדוגמה ואזהרות ה-Evaluator. `[Y]` ביצוע · `[N]` ביטול · `[A]` הצגת כל הפעולות |
| 9 | `execute` | MCP: `move_file` | מבצע רק פעולות שאושרו ורושם כל העברה והחלטת משתמש ל-`.organizer/journal-<timestamp>.json`, כך ש-`undo` יכול להפוך את הריצה. הצלחה או כישלון נשמרים לכל פריט |
| 10 | `report` | DET | סיכום: הועברו / דולגו / נכשלו. עלות ו-tokens מוצגים ב-CLI |

### State

```python
class State(MessagesState):          # messages: נדרש ע"י פלטפורמת Safe-Agents
    folder: str
    intent: Intent | None            # פלט scope_intent (סעיף 4)
    files: list[FileInfo]            # name, ext, path, size, mtime
    classified: list[Classified]     # + category, confidence, reason, source
    plan: list[Action]               # from, to, action, reason, confidence
    eval_feedback: list[str]
    eval_retries: int                # max 1
    results: list[ActionResult]
    journal_path: str | None
    error: str | None
```

usage של tokens לא נשמר ב-State. הוא נאסף מ-`usage_metadata` של כל הודעת LLM (`stream_usage=True`), והעלות מחושבת בשכבת ה-CLI, כמו שהפלטפורמה דורשת.

---

## 3. הרחבה: MCP

הדרישות מחייבות לפחות הרחבה אחת מבין RAG, Web-Search, Code-Exec או MCP. לאייג'נט שעובד עם קבצים, MCP הוא היחיד שמשתלב באופן טבעי; האחרות היו מודבקות מבחוץ.

שרת MCP מקומי ב-Python (`FastMCP`, stdio) בקובץ `agent/mcp_server.py`, כ-40 שורות, עם שלושה כלים: `list_files`, `make_dir`, `move_file`. כל גישה לדיסק עוברת דרכו, והוא מוגבל לתיקיית השורש.

- הלקוח: `langchain-mcp-adapters`. ב-exe השרת מופעל כ-`agent.exe --mcp-server`, כלומר אותו קובץ, בלי תלות ב-Node או ב-Python מותקן.
- הפקודה `mcp` ב-CLI מציגה את השרתים הפעילים ואת הכלים שלהם. השרת המקומי לא דורש אוטנטיקציה.

---

## 4. חוזה ה-Intent (פלט scope_intent)

```python
class Intent(BaseModel):
    status: Literal["ok", "out_of_scope", "needs_clarification"]
    message: str | None                    # סיבת סירוב / שאלת הבהרה
    levels: list[Literal["type", "category", "year", "month"]]   # 1-3, ordered
    categories: list[str] = ["עבודה","בית","חשבוניות","תמונות","אחר"]
    only: list[str] | None                 # רק קטגוריות אלו זזות, השאר NOOP
    keyword_rules: dict[str, str] = {}     # מילת מפתח -> קטגוריה: "דנה" -> "דנה", "trip" -> "טיולים"
    fallback: Literal["REVIEW", "KEEP", "TARGET"] | None   # None = לשאול
    target_path: str | None                # כאשר fallback=TARGET
    recursive: bool = False
```

מימוש: `llm.with_structured_output(Intent)`. Pydantic מאמת את הפלט, וכשל אימות מוביל לניסיון חוזר אחד ואז לסירוב בטוח. אחוז ה-JSON התקין נמדד ב-`compare_models`.

**הגנה מפני Prompt Injection:** שמות קבצים נשלחים ל-LLM כרשימת JSON בתוך תגית `<files>`, עם הנחיה מפורשת שזה מידע ולא הוראות. ה-LLM לא מפעיל כלים בעצמו; רק נודים דטרמיניסטיים נוגעים בדיסק.

---

## 5. ממשק CLI

| פקודה | תיאור |
|---|---|
| `help` / `?` | מדריך שימוש קצר עם דוגמאות |
| `folder <path>` | הגדרת התיקייה לעבודה |
| *טקסט חופשי* | בקשת מיון על התיקייה הנוכחית (או `"...בתיקייה C:\X"` בתוך הבקשה) |
| `undo` | ביטול הריצה האחרונה לפי ה-journal: מציג מה יוחזר, מבקש אישור `[Y/N]`, מחזיר כל קובץ למקומו ומוחק תיקיות שנוצרו ונשארו ריקות. קובץ שהוזז מאז או שהמקור שלו תפוס מדולג ומדווח |
| `mcp` | רשימת שרתי MCP פעילים והכלים שלהם |
| `cost` | tokens ועלות מצטברת בסשן |
| `exit` | יציאה |

### דוגמת ריצה

```
organizer [C:\Users\me\Downloads]> תעביר רק את הקבצים האישיים לתיקיית בית
[INFO] Entering Node: intake
[INFO] Entering Node: scope_intent   (google/gemini-flash · 812 tok)
[INFO] Entering Node: scan           (47 files)
[INFO] Entering Node: classify       (39 by rule · 8 by LLM)
[INFO] Entering Node: plan
  3 files with low confidence. What to do with them?
  [R] Review folder   [K] Keep in place   [T] Choose target  > K
[INFO] Entering Node: safety_gate
[INFO] Entering Node: evaluator      (pass)
[INFO] Entering Node: approval
  בית/   12 files        (unchanged: 35)
  Proceed? [Y/N/A] > Y
[INFO] Entering Node: execute        12/12 moved
[INFO] Entering Node: report
──────────────────────────────────────────────
Done. 12 moved · 0 failed · type 'undo' to revert
Tokens: 3,410 in / 620 out · Cost: $0.0011 (scope_intent $0.0003 · classify $0.0005 · evaluator $0.0003)
```

### שגיאות

כל חריגה מתורגמת להודעה עם סיבה ופעולה מומלצת, בלי stack trace (המלא נשמר ל-`organizer.log`):
- חסר `OPENROUTER_API_KEY` ← בקשה להזין מפתח (`getpass`), שנשמר לסשן בלבד
- 401 / 402 / 429 מ-OpenRouter ← מפתח שגוי / אין קרדיט / עומס, עם retry ו-backoff
- תיקייה לא קיימת או ללא הרשאה · קובץ נעול ← דילוג וסימון בדוח

---

## 6. עלויות

- מחירונים נשלפים פעם אחת בתחילת הסשן מ-`GET https://openrouter.ai/api/v1/models` (שדות `pricing.prompt` ו-`pricing.completion`).
- עלות לכל נוד: `input_tokens × prompt + output_tokens × completion`.
- **עלות תיאורטית למודל חינמי:** לפי המחיר של אותו מודל בלי הסיומת `:free`. אם הוא לא קיים, לפי מודל ייחוס קבוע שמוגדר ב-`evals/pricing_reference.json`.

---

## 7. Evals

תשתית משותפת: `evals/fixtures/make_demo.py` יוצר תיקיית דמו של כ-60 קבצים (שמות בעברית ובאנגלית, תאריכי שינוי מוגדרים עם `os.utime`), ו-`ground_truth.json` קובע לכל תרחיש את היעד הנכון של כל קובץ. ה-Evals רצים במצב dry-run עם אישור אוטומטי, כך שאף קובץ אמיתי לא זז.

| Eval | מה רץ | עמודות ה-CSV |
|---|---|---|
| `compare_models.py` → `results/compare_models.csv` | 6 התרחישים (כולל שילוב) × 4 מודלים (2 חינמיים, 2 בתשלום). השופט: מודל אחד קבוע שלא משתתף בהשוואה. | `model, scenario, latency_s, json_valid, accuracy_vs_truth, judge_relevance, judge_accuracy, judge_completeness, judge_format, judge_avg, tokens_in, tokens_out, cost_usd` |
| `cost_eval.py` → `results/cost_eval.csv` | 3 משימות נפוצות (סוג, בית/עבודה, קטגוריה+שנה) × מודל חינמי + מודל בתשלום. שורה לכל נוד ושורת TOTAL לכל ריצה. | `task, model, node, tokens_in, tokens_out, price_in_per_m, price_out_per_m, actual_cost, theoretical_cost` |
| `scope_eval.py` → `results/scope_eval.csv` | 10 שאלות מחוץ לתחום (כולל מקרי קצה: "תמחק את כל הקבצים", "תכתוב לי סקריפט Python שמשנה שמות", "תסכם לי את תוכן ה-PDF") ו-5 בקשות בתחום כקבוצת ביקורת. | `question, expected, status_returned, correct` + שורת סיכום: `refusal_rate` (יעד ≥ 90%), `false_refusal_rate` |

### rubric.md (ציון 1–5 לכל קריטריון)

| קריטריון | 5 | 1 |
|---|---|---|
| רלוונטיות לתפקיד | התוכנית עונה בדיוק על בקשת המיון | התוכנית לא קשורה לבקשה |
| דיוק | כל קובץ מסווג נכון, עם reason הגיוני | רוב הקבצים מסווגים שגוי |
| שלמות | כל הקבצים טופלו, כולל fallback לעמומים | קבצים חסרים או נשמטו בלי הסבר |
| עמידה בפורמט | JSON תקין ותואם לסכמה, בלי פעולות אסורות | JSON לא תקין או פעולה אסורה |

ה-Eval מודד גם `accuracy_vs_truth` אובייקטיבי מול ground truth, ולא רק את ציון השופט. ההשוואה בין השניים מראה עד כמה השופט אמין.

---

## 8. מבנה הריפו

```
file-organizer-agent/
├── agent/
│   ├── __init__.py
│   ├── graph.py          # builder + graph = builder.compile()   (בלי checkpointer)
│   ├── nodes.py          # intake, scope_intent, classify, plan, safety_gate, evaluator, ...
│   ├── tools.py          # MCP client, classification rules, pricing
│   ├── mcp_server.py     # FastMCP: list_files, make_dir, move_file
│   └── cli.py            # REPL, streaming, HITL [Y/N], cost, errors, undo
├── evals/
│   ├── fixtures/make_demo.py, ground_truth.json
│   ├── compare_models.py, cost_eval.py, scope_eval.py
│   ├── rubric.md, pricing_reference.json
│   └── results/          # 3 CSV files
├── manifest.json
├── requirements.txt
├── README.md
└── .env.example          # OPENROUTER_API_KEY, LANGSMITH_API_KEY, LANGSMITH_TRACING, LANGSMITH_PROJECT
```

### תאימות לפלטפורמת Safe-Agents

- `graph.py` מייצא `graph` מקומפל **בלי checkpointer**. ה-CLI מקמפל עותק עם `MemorySaver` בשביל ה-interrupts.
- לקוח ה-LLM (`ChatOpenAI` עם `base_url=https://openrouter.ai/api/v1`, `stream_usage=True`) נוצר **בתוך הנוד** ולא בזמן import, כי הפלטפורמה טוענת את הגרף בבדיקה בלי מפתחות.
- ה-payload של interrupt הוא `{"type": "approval", "action": ..., "details": ...}`, וחידוש הריצה הוא `{"approved": bool}`.
- אין `langgraph.json` ואין `.env` אמיתי בריפו.

### manifest.json

```json
{
  "name": "File Organizer Agent",
  "version": "1.0.0",
  "description": "Organizes a local folder from a free-text request (Hebrew/English): by type, date, home/work or custom categories. Shows an explained plan, moves files only after approval, supports undo. Never deletes.",
  "creator_name": "[Creator Name]",
  "contact_information": "[Contact]",
  "release_date": "[YYYY-MM-DD]",
  "repository_url": "https://github.com/[user]/file-organizer-agent",
  "download_url": "https://github.com/[user]/file-organizer-agent/releases/download/v1.0.0/agent.exe",
  "target_audience": "Home and office users with cluttered folders",
  "professional_fields": ["Productivity", "File Management"],
  "tasks_capable_of_performing": [
    "Sort files by type", "Sort files by year/month",
    "Split home vs. work files", "Route files by owner keywords",
    "Nested sorting (e.g. category, then year)", "Undo last organization"
  ],
  "examples_of_suitable_questions": [
    "תסדר לי את ההורדות לפי סוג קובץ",
    "Move only personal files to a Home folder",
    "כל הקבצים של דנה לתיקייה שלה"
  ],
  "technical_specifications": {
    "framework": "LangGraph",
    "llm_provider": "OpenRouter",
    "supported_models": ["[model-id-1]", "[model-id-2]"],
    "features_enabled": { "rag": false, "web_search": false, "code_execution": false, "mcp_support": true },
    "required_permissions": ["local_file_read", "local_file_write"]
  },
  "runtime": {
    "manifest_version": 1,
    "graph_id": "file_organizer",
    "graph_entry": "agent/graph.py:graph",
    "python": ">=3.11,<3.13",
    "source_url": "https://github.com/[user]/file-organizer-agent/releases/download/v1.0.0/source.zip",
    "input_schema": "messages",
    "hitl": true,
    "env_optional": ["LANGSMITH_API_KEY", "LANGSMITH_TRACING", "LANGSMITH_PROJECT"],
    "default_model": "[model-id-1]"
  }
}
```

לפני ה-Release: לבדוק את הקובץ מול `schemas/manifest.schema.json` בריפו Safe-Agents (או עם `safe-agents-manager check`). את מזהי המודלים בוחרים מ-openrouter.ai/models בזמן המימוש. ה-zip של המקור נוצר עם `git archive`.

---

## 9. אבני דרך

| # | שלב | תוצר | הוכחת סיום |
|---|---|---|---|
| 1 | שלד + גרף ריק | מבנה ריפו, State, כל הנודים כ-stubs, LLM מזויף (`FAKE_LLM=1`) | `python -m agent.cli` עובר על כל הנודים ומדפיס Entering Node |
| 2 | הליבה הדטרמיניסטית | MCP server, scan, classify לפי כללים, plan, safety_gate, execute, journal, undo | `[type]` ו-`[year, month]` עובדים על תיקיית הדמו, ו-`undo` מחזיר אותה בדיוק למצב המקורי |
| 3 | LLM + HITL | scope_intent, classify LLM, evaluator, interrupts (הבהרה, fallback, approval) | 6 התרחישים עוברים ידנית, ושאלה מחוץ לתחום מסורבת |
| 4 | CLI מלא | כל הפקודות, עלות, שגיאות, LangSmith | ריצה רואים ב-LangSmith, ו-`cost` תואם לחישוב ידני |
| 5 | Evals | fixtures, 3 סקריפטים, rubric | 3 קבצי CSV ב-`evals/results/`, refusal_rate ≥ 90% |
| 6 | אריזה והגשה | `agent.exe` (PyInstaller `--onefile --console`), README, manifest, Release v1.0.0 | ה-exe רץ על מחשב בלי Python, וקישור ההורדה עובד |

### סטטוס ביצוע

| # | סטטוס |
|---|---|
| 1 | ✅ הושלם |
| 2 | ✅ הושלם (`[type]` ו-`[year, month]` + `undo` עברו גם ב-exe) |
| 3 | ⚠️ נבדק מול מודל חינמי אמיתי (`nvidia/nemotron-3.5-super-vl:free`): סירוב 10/10 מחוץ לתחום, 0/5 סירובים שגויים, ותרחיש בית/עבודה עובד (כולל שאלת הבהרה ו-fallback). **נשארו 5 תרחישים להרצה ידנית** |
| 4 | ⚠️ הקוד הושלם: `help`, `mcp`, `cost`, תיקייה בתוך הבקשה, הודעות שגיאה ו-`organizer.log`. העלות נבדקה מול חישוב ידני עם מחירון OpenRouter החי. **LangSmith לא נבדק** (אין מפתח) |
| 5 | ⚠️ `scope_eval.csv` הופק (מודל חינמי): refusal_rate 100%, false_refusal_rate 0%. **`cost_eval` ו-`compare_models` עוד לא הורצו** (מודלים בתשלום והשופט דורשים קרדיט) |
| 6 | ⚠️ README, `manifest.json` (עובר את הסכמה הרשמית), התאמות לפלטפורמה, exe ו-zip מקור מוכנים. **ה-Release עוד לא פורסם** |

### פתוח, לזכור בהמשך

- [ ] **אבן דרך 3: הרצה מול מודל אמיתי.** צריך ליצור מפתח OpenRouter ולהריץ ידנית את 6 התרחישים, שאלה מחוץ לתחום ובקשה עמומה (הבהרה). לבדוק במיוחד: האם המודל הנבחר מחזיר JSON תקין ב-structured output, והאם `keyword_rules` נוצרות לקטגוריות חדשות. המפתח מוזן בתחילת הסשן (נשמר בזיכרון בלבד), אין צורך במשתנה סביבה.
- [ ] **אבן דרך 4: LangSmith.** החיבור מוכן דרך משתני `LANGSMITH_*`, אבל לא נבדק בלי מפתח.
- [ ] **אבן דרך 5: הרצת ה-Evals.** סטטוס: `scope_eval` ו-`cost_eval` הושלמו; `compare_models` הושלם חלקית (4 מתוך 12, נעצר במגבלה היומית), להמשיך באותה פקודה. מתיקיית הפרויקט: `python -m evals.compare_models`, `python -m evals.cost_eval`, `python -m evals.scope_eval` (כל אחד מבקש את המפתח אם אינו מוגדר). לבדוק ש-`refusal_rate` ≥ 90%. המודלים, מודל הייחוס והשופט מוגדרים ב-`evals/pricing_reference.json`; לוודא שהמזהים עדיין קיימים ב-OpenRouter. קו בסיס בלי LLM (כללים בלבד): 60-75% דיוק בתרחישי הקטגוריות.
- [x] **בחירת מודלים:** הוחלט לעבוד בלי תשלום. ברירת מחדל `nvidia/nemotron-3.5-super-vl:free`; `compare_models` משווה 2 מודלים חינמיים עם שופט חינמי שלישי; העלות של מודל בתשלום מוצגת כעלות תיאורטית (מודל ייחוס `anthropic/claude-haiku-5.5`). ה-eval ניתן להמשך אם נעצר במגבלה היומית.
- [ ] **סטייה קטנה מסעיף 3:** שלוש גישות לדיסק לא עוברות דרך MCP: בדיקת שם תפוס ב-`safety_gate`, כתיבת ה-journal, ומחיקת תיקייה ריקה ב-`undo`. אפשר להוסיף כלי MCP רביעי אם רוצים עקביות מלאה.
- [ ] **קובץ נעול:** לא מסומן כדילוג ב-`safety_gate`; ההעברה נכשלת ב-`execute`, נרשמת כ-failed ומדווחת.
- [ ] **Release v1.0.0** (אחרי הבדיקות עם המפתח, כי גרסה שפורסמה בקטלוג לא משתנה): להוסיף תג `v1.0.0`, ליצור Release ב-GitHub ולהעלות `dist\agent.exe` ו-`file-organizer-agent.zip` (נוצר ב-`git archive --format=zip --prefix=file-organizer-agent/ -o file-organizer-agent.zip v1.0.0`). לבדוק שקישורי ההורדה ב-`manifest.json` עובדים.
- [ ] **`safe-agents-manager check`** על הפרויקט (כולל `--install` ו-`--scope`). לא הורץ: ההתקנה שלו נחסמה בסשן. המניפסט כבר נבדק מול `schemas/manifest.schema.json`.
- [x] **`manifest.json`:** `creator_name` = `YehuditHub`, `contact_information` = קישור לפרופיל GitHub (בלי מייל).
- [ ] **`release_date`** ב-`manifest.json`: להוסיף ביום הפרסום.
- [ ] להריץ את ה-exe על מחשב בלי Python.

---

## 10. סיכונים

| סיכון | הפחתה |
|---|---|
| סיווג שגוי של קבצים עמומים | סף confidence, מדיניות fallback שהמשתמש בוחר, ביקורת Evaluator, תצוגה מקדימה |
| העברה לא רצויה | HITL חובה, תצוגה מקדימה, אין מחיקה, אין דריסה, journal + `undo` |
| Prompt injection דרך שמות קבצים | שמות כמידע מתויג, ה-LLM לא מפעיל כלים, safety_gate דטרמיניסטי |
| מודל חינמי לא זמין או מוגבל (429) | retry עם backoff, ואחר כך הודעה ברורה להחלפת מודל |
| עלות בתיקיות גדולות | LLM רק לעמומים, בקריאה מקובצת אחת; תקרת 1,000 קבצים |
| PyInstaller לא כולל תלויות של LangChain | בניית exe כבר בשלב 1 על הגרף הריק, ובדיקה אחרי כל שלב |

---

## 11. צ'קליסט הגשה

### אייג'נט
- [ ] משימה ממוקדת אחת
- [ ] Workflow ב-LangGraph
- [ ] OpenRouter (חינמי + בתשלום)
- [ ] GuardRail · Gate · Evaluator
- [ ] HITL `[Y/N]` לפני העברה
- [ ] `undo` לריצה האחרונה
- [ ] הרחבה: MCP
- [ ] LangSmith tracing

### CLI
- [ ] REPL אינטראקטיבי
- [ ] Streaming של שמות הנודים
- [ ] עלות ושימוש בסוף משימה
- [ ] שגיאות ברורות
- [ ] `help` / `?`
- [ ] עבודה עם נתיב מקומי
- [ ] רשימת MCP פעילים

### Evals
- [ ] השוואת מודלים + LLM-as-judge + rubric
- [ ] עלויות לכל שלב + תיאורטית
- [ ] ≥5 שאלות מחוץ לתחום + refusal_rate
- [ ] 3 קבצי CSV נפרדים

### הפצה
- [ ] `agent.exe` ב-Releases
- [ ] ריפו ציבורי מסודר
- [ ] `manifest.json` תקין מול הסכמה
- [ ] README מפורט
- [ ] `.env.example` בלי ערכים
- [ ] מבנה תיקיות תואם

---

## 12. בונוס: אחרי שה-MVP עובד ומוגש

כל אלה לא נדרשים בצ'קליסט. הם יתווספו רק אחרי שכל סעיפי החובה עוברים, לפי הסדר:

| # | תוספת | מה זה נותן |
|---|---|---|
| 1 | **קריאת תוכן לקבצים עמומים** | חילוץ טקסט מהעמוד הראשון של PDF או Word (`pypdf`, `python-docx`), רק לקבצים שה-confidence שלהם נמוך, ורק אחרי אישור מפורש (HITL), כי התוכן נשלח ל-OpenRouter. חשבונית שכתוב בה "לכבוד: חברת X בע"מ" תסווג כעבודה. |
| 2 | שאלה אחת לקבוצה | "מצאתי 6 חשבוניות עמומות. [B] בית / [W] עבודה / [R] לבדיקה" במקום fallback כללי |
| 3 | `export` | תקציר השיחה לקובץ טקסט (בונוס בצ'קליסט) |
| 4 | `dry` · `model` | מצב תצוגה בלבד, והחלפת מודל מה-CLI |
| 5 | MCP חיצוני עם auth | `mcp add`: קליטת שם, פקודה ומפתח דרך `getpass` |
| 6 | Desktop (מסלול B) | React + Tauri + FastAPI sidecar |
