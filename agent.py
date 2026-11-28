import os, json, hashlib, feedparser, requests

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
SHEET_WEBHOOK_URL = os.getenv("SHEET_WEBHOOK_URL", "").strip()

with open("profile.json", "r", encoding="utf-8") as f:
    PROFILE = json.load(f)

FEEDS = [
    ("Job", "WeWorkRemotely", "https://weworkremotely.com/categories/remote-back-end-programming-jobs.rss"),
    ("Job", "RemoteOK", "https://remoteok.com/remote-dotnet-jobs.rss"),
    ("Job", "Himalayas", "https://himalayas.app/jobs/rss?q=.net"),
    ("Freelance", "Freelancer_RSS", "https://www.freelancer.com/rss.xml")
]

SEEN_FILE = "seen.json"
if os.path.exists(SEEN_FILE):
    with open(SEEN_FILE, "r", encoding="utf-8") as f:
        seen = set(json.load(f))
else:
    seen = set()

def evaluate_and_draft(item_type, platform, title, desc):
    url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={GEMINI_API_KEY}"
    prompt = f"""
    Profile: {json.dumps(PROFILE)}
    Opportunity ({item_type} on {platform}):
    Title: {title}
    Description: {desc[:2000]}

    Return ONLY valid JSON with keys:
    "score" (integer 0-100),
    "reason" (1 line summary),
    "proposal_or_cover" (concise tailored cover letter or proposal),
    "initial_reply" (short polite initial reply draft)
    """
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"responseMimeType": "application/json"}
    }
    resp = requests.post(url, json=payload, timeout=45)
    resp.raise_for_status()
    data = resp.json()
    text = data["candidates"][0]["content"]["parts"][0]["text"]
    return json.loads(text)

def run():
    if not GEMINI_API_KEY:
        raise RuntimeError("GEMINI_API_KEY secret is empty or missing.")
    if not SHEET_WEBHOOK_URL:
        raise RuntimeError("SHEET_WEBHOOK_URL secret is empty or missing.")

    new_seen = set(seen)
    matched_count = 0

    for item_type, platform, url in FEEDS:
        try:
            feed = feedparser.parse(url)
            print(f"Fetched {platform}: {len(feed.entries)} entries")
        except Exception as e:
            print(f"Feed error ({platform}): {e}")
            continue

        for entry in feed.entries[:10]:
            link = entry.get("link", "").strip()
            title = entry.get("title", "").strip()
            if not link or not title:
                continue

            uid = hashlib.md5(link.encode()).hexdigest()[:10]
            if uid in seen:
                continue
            new_seen.add(uid)

            blob = f"{title} {entry.get('summary', '')}".lower()
            if not any(k in blob for k in [".net", "c#", "blazor", "asp.net", "backend", "full stack", "api"]):
                continue

            try:
                ai = evaluate_and_draft(item_type, platform, title, entry.get("summary", ""))
                score = int(ai.get("score", 0))
                print(f"Evaluated [{platform}] {title} -> Score: {score}")

                if score >= 70:
                    webhook_payload = {
                        "id": uid,
                        "type": item_type,
                        "platform": platform,
                        "title": title,
                        "company": entry.get("author", platform),
                        "score": score,
                        "reason": ai.get("reason", ""),
                        "link": link,
                        "proposal": ai.get("proposal_or_cover", ""),
                        "reply": ai.get("initial_reply", "")
                    }
                    r = requests.post(SHEET_WEBHOOK_URL, json=webhook_payload, timeout=30)
                    r.raise_for_status()
                    matched_count += 1
            except Exception as e:
                print(f"Item error ({title}): {e}")

    with open(SEEN_FILE, "w", encoding="utf-8") as f:
        json.dump(list(new_seen), f)

    print(f"Done. New 70+ matches sent: {matched_count}")

if __name__ == "__main__":
    run()
