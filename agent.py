import os, json, hashlib, feedparser, requests
import google.generativeai as genai

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID")
SHEET_WEBHOOK_URL = os.getenv("SHEET_WEBHOOK_URL")

genai.configure(api_key=GEMINI_API_KEY)
model = genai.GenerativeModel("gemini-2.5-flash")

with open("profile.json", "r") as f:
    PROFILE = json.load(f)

FEEDS = [
    ("Job", "WeWorkRemotely", "https://weworkremotely.com/categories/remote-back-end-programming-jobs.rss"),
    ("Job", "RemoteOK", "https://remoteok.com/remote-dotnet-jobs.rss"),
    ("Job", "Himalayas", "https://himalayas.app/jobs/rss?q=.net"),
    ("Freelance", "Freelancer_RSS", "https://www.freelancer.com/rss.xml")
]

SEEN_FILE = "seen.json"
seen = set(json.load(open(SEEN_FILE))) if os.path.exists(SEEN_FILE) else set()

def evaluate_and_draft(item_type, platform, title, desc):
    prompt = f"""
    Profile: {json.dumps(PROFILE)}
    Opportunity ({item_type} on {platform}):
    Title: {title}
    Description: {desc[:2500]}

    Return ONLY valid JSON:
    {{
      "score": <0-100 integer>,
      "reason": "<1 line summary of fit>",
      "proposal_or_cover": "<Tailored concise cover letter or proposal>",
      "initial_reply": "<Short polite initial reply draft>"
    }}
    """
    res = model.generate_content(prompt, generation_config={"response_mime_type": "application/json"})
    return json.loads(res.text)

def send_telegram(item):
    msg = (
        f"🎯 *{item['type']} Match ({item['score']}/100)*\n"
        f"📌 *{item['title']}* ({item['platform']})\n"
        f"💡 {item['reason']}\n"
        f"🔗 {item['link']}\n\n"
        f"📝 *Draft:*\n{item['proposal'][:600]}..."
    )
    keyboard = {
        "inline_keyboard": [[
            {"text": "✅ Approve & Review", "callback_data": f"app_{item['id']}"},
            {"text": "❌ Skip", "callback_data": f"rej_{item['id']}"}
        ]]
    }
    requests.post(
        f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage",
        json={"chat_id": TELEGRAM_CHAT_ID, "text": msg, "parse_mode": "Markdown", "reply_markup": keyboard}
    )

def run():
    new_seen = set(seen)
    for item_type, platform, url in FEEDS:
        feed = feedparser.parse(url)
        for entry in feed.entries[:10]:
            uid = hashlib.md5(entry.link.encode()).hexdigest()[:10]
            if uid in seen:
                continue
            new_seen.add(uid)

            blob = f"{entry.title} {entry.get('summary', '')}".lower()
            if not any(k in blob for k in [".net", "c#", "blazor", "asp.net", "backend", "full stack", "api"]):
                continue

            try:
                ai = evaluate_and_draft(item_type, platform, entry.title, entry.get("summary", ""))
                if ai.get("score", 0) >= 70:
                    payload = {
                        "id": uid,
                        "type": item_type,
                        "platform": platform,
                        "title": entry.title,
                        "company": entry.get("author", platform),
                        "score": ai["score"],
                        "reason": ai["reason"],
                        "link": entry.link,
                        "proposal": ai["proposal_or_cover"],
                        "reply": ai["initial_reply"]
                    }
                    if SHEET_WEBHOOK_URL:
                        requests.post(SHEET_WEBHOOK_URL, json=payload)
                    if TELEGRAM_TOKEN and TELEGRAM_CHAT_ID:
                        send_telegram(payload)
            except Exception as e:
                print("Error:", e)

    with open(SEEN_FILE, "w") as f:
        json.dump(list(new_seen), f)

if __name__ == "__main__":
    run()
