# 🦚 Weather MCP – Made in Israel

שרת MCP שעונה על שאלות על מזג האוויר בערים בישראל.
השרת לא פונה ל-API. הוא פותח דפדפן אמיתי באמצעות **Playwright**, נכנס לאתר
[weather2day](https://www.weather2day.co.il/forecast), מחפש את העיר, בוחר אותה ומעביר את תוכן הדף ל-LLM כדי שיענה על השאלה.

## 🎯 מטרת הפרויקט

- לבנות MCP Server עצמאי עם ה-SDK הרשמי (`FastMCP`).
- לתת ל-LLM יכולת לשלוט בדפדפן באמצעות Playwright.
- להעביר את תוכן הדף ל-LLM כהקשר (RAG), כדי שיענה בעצמו בצ'אט.

## 🧩 מבנה הפרויקט

```
├── client.py          # MCP Client גנרי
├── host.py            # צ'אט בטרמינל שמחבר את ה-LLM (Cohere) לשרתי ה-MCP
├── weather_USA.py     # MCP Server לארה"ב (API של NWS)
└── weather_Israel.py  # MCP Server לישראל (Playwright + weather2day)
```

## 🛠️ ה-Tools של `weather_Israel`

| Tool | מה הוא עושה |
|------|-------------|
| `open_weather_forecast_israel` | פותח דפדפן ונכנס לדף התחזיות |
| `enter_weather_forecast_city_israel(city)` | מקליד את שם העיר בשדה החיפוש ומחזיר את רשימת ההצעות |
| `select_weather_forecast_city_israel` | בוחר עיר מהרשימה: התאמה מדויקת אם יש כזו, אחרת הפריט הראשון |
| `get_weather_forecast_content_israel` | **(שלב ב' – RAG)** קורא את דף העיר, מנקה אותו ומחזיר ל-LLM: מצב נוכחי, תחזית שעתית להיום ותחזית יומית (מקסימום, מינימום ומשקעים) |

הניקוי של התוכן כולל:
- טקסט רק מאזור התוכן הראשי (`<main>`), בלי תפריטים ופרסומות.
- נתוני התחזית היומית נשלפים ישירות מגרפי Highcharts שבדף ומוצגים כטבלה מסודרת לפי סדר הימים. הטקסט הנגיש של הגרף מבולגן, ולכן משמיטים אותו.
- הסרת שורות ריקות, כותרות בלי נתונים ושורות קידום.

## 🚀 התקנה והרצה

דרישות: [uv](https://docs.astral.sh/uv/) ומפתח API של [Cohere](https://dashboard.cohere.com/api-keys). מפתח Trial חינמי מספיק.

```bash
uv sync                                # התקנת התלויות
uv run playwright install chromium     # התקנת דפדפן עבור Playwright
cp .env.example .env                   # ולהכניס את המפתח ל-CO_API_KEY
uv run host.py                         # הפעלת הצ'אט
```

כברירת מחדל הדפדפן נפתח בחלון גלוי, כך שאפשר לראות את התהליך.
כדי להריץ בלי חלון, מוסיפים לקובץ `.env`:

```
HEADLESS=1
```

> הערה: ה-host וה-browser מוגדרים להתעלם משגיאות SSL, כדי שיעבדו גם מאחורי סינון כמו Netfree.

## 🤖 למה Cohere?

התבנית המקורית השתמשה ב-Anthropic. בפרויקט הזה ה-host עובד עם Cohere (מודל `command-a-03-2025`),
ושרתי ה-MCP נשארו בלי שינוי. זה מראה את היתרון של MCP: אפשר להחליף את ה-LLM בלי לגעת בכלים.

## 💬 דוגמאות לשאלות

- `מה מזג האוויר עכשיו בירושלים?`
- `כמה מעלות יהיו מחר בבני ברק?`
- `האם צפוי גשם בחיפה השבוע?`
- `מה הטמפרטורה המינימלית בצפת ביום שישי?`
- `באיזה יום השבוע הכי חם באילת?`
- `What's the weather in Tel Aviv today?`
- `What is the forecast in Sacramento, CA?` ← יופנה לשרת של ארה"ב

## 🔍 איך זה עובד (דוגמה)

```
Query: האם צפוי גשם בחיפה השבוע?

[Calling tool weather_Israel__open_weather_forecast_israel ...]
[Calling tool weather_Israel__enter_weather_forecast_city_israel with args {'city': 'חיפה'}]
[Calling tool weather_Israel__select_weather_forecast_city_israel ...]
[Calling tool weather_Israel__get_weather_forecast_content_israel ...]
כן, לפי התחזית צפוי גשם בחיפה ביום שני (כ-44 מ"מ) ...
```
