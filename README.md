# TechPulse — Daily Swipeable Tech, AI & IT News Deck

A **\$0/month**, zero-server swipeable news card app hosted on **GitHub Pages** and refreshed automatically every morning at **9:30 AM IST** via **GitHub Actions**.

## Features
- **Touch & mouse swipe cards** with tilt physics, peeking card stack, and **Prev / Next** buttons (plus `←` / `→` or `j` / `k` keyboard shortcuts, `s` to save, `r` to restart).
- **Category filters:** `All`, `AI`, `IT & Cloud`, `Cybersecurity`, `Hardware`, `Policy`, `Tech`.
- **Saved bookmarks** persisted in your browser (`localStorage`) even across daily refreshes.
- **Auto light/dark theme** with a manual toggle button.
- **Zero-dependency Python fetcher** (`scripts/fetch_news.py`) pulling from 13 free RSS/Atom feeds (TechCrunch AI, OpenAI News, MIT Tech Review, InfoQ, The Register, AWS News, BleepingComputer, The Hacker News, Tom's Hardware, Ars Technica, The Verge, ET Tech, EFF).
- **Optional free AI polish:** Add a `GEMINI_API_KEY` secret to rewrite RSS items into crisp 2-sentence summaries + 2 takeaways via Gemini (`gemini-2.5-flash`). Works great without any API key too.

## Free Setup (~2 minutes)

1. **Create a public GitHub repo** (e.g., `tech-news-deck`). Public repos get **free GitHub Pages** and **unlimited GitHub Actions minutes**.
2. **Push this folder to GitHub:**
   ```bash
   git remote add origin https://github.com/<your-username>/tech-news-deck.git
   git branch -M main
   git push -u origin main
   ```
3. **Enable GitHub Pages:**
   - Go to **Repo Settings → Pages**
   - Under **Build and deployment → Source**, pick **Deploy from a branch**
   - Branch: `main`, folder: `/ (root)` → click **Save**
   - Your live URL will appear at `https://<your-username>.github.io/tech-news-deck/`
4. **Enable the 9:30 AM workflow:**
   - Go to **Actions** tab → enable workflows if prompted.
   - Select **Daily Tech, AI & IT News Refresh** → **Run workflow** once to test immediately.
   - After that, it runs automatically every morning at **`04:00 UTC` (9:30 AM IST)**. *(Note: GitHub cron jobs can occasionally shift by a few minutes during peak hours.)*

## Optional Upgrades
- **Switch timezone:** Edit the `cron` line in `.github/workflows/daily-news.yml`:
  - 9:30 AM IST (`UTC+5:30`): `0 4 * * *`
  - 9:30 AM PST (`UTC-8:00`): `30 17 * * *`
- **Add free Gemini API summaries:**
  1. Create a free API key in Google AI Studio.
  2. Go to **Repo Settings → Secrets and variables → Actions → New repository secret**.
  3. Name: `GEMINI_API_KEY`, paste your key, and save.
- **Customize sources:** Edit `FEEDS` in `scripts/fetch_news.py`.
- **Add to Home Screen:** Open your live GitHub Pages URL on your phone browser and tap **Add to Home Screen** for an app-like experience.

## Local Preview
```bash
python3 -m http.server 8000
# Open http://localhost:8000
```
