# Viral Shorts Radar (100% Free Cloud-Scheduled Scanner)

Automatically scans **Reddit**, **YouTube Shorts**, **TikTok**, **Instagram Reels**, and **Facebook Reels** every day via **GitHub Actions (free tier)**, scores each clip from **0 to 100** for YouTube Shorts re-edit potential, deduplicates against past runs, and sends the top daily picks to **Google Sheets** and/or **Telegram**.

## 5-Minute Cloud Setup (Zero Paid APIs)

1. **Create a GitHub repository** (public or private) and upload all files from this folder (including `.github/workflows/daily_scan.yml`).
2. **Connect Google Sheets (optional, 2 min):**
   - Open a blank Google Sheet -> **Extensions -> Apps Script**.
   - Paste `google_sheets_webhook.gs`, click **Save**, then **Deploy -> New deployment -> Web app** (*Execute as: Me*, *Who has access: Anyone*).
   - Copy the Web App URL and add it in GitHub -> **Settings -> Secrets and variables -> Actions -> New repository secret**:
     - `GSHEET_WEBHOOK_URL`
3. **Connect Telegram Bot (optional, 2 min):**
   - Message `@BotFather` on Telegram -> `/newbot` -> copy the token.
   - Message `@userinfobot` to get your numeric Chat ID.
   - Add two GitHub Actions Secrets:
     - `TELEGRAM_BOT_TOKEN`
     - `TELEGRAM_CHAT_ID`
4. **Optional — Unlock Instagram / Facebook / TikTok if rate-limited:**
   - Reddit + YouTube work immediately with zero login.
   - If GitHub's cloud IP gets rate-limited on Instagram, TikTok, or Facebook Reels, export a Netscape `cookies.txt` from a throwaway/burner browser session and paste its contents into a GitHub Secret named `COOKIES_TXT`.
5. **Run it:**
   - Go to the **Actions** tab -> **Daily Viral Shorts Radar** -> **Run workflow** -> pick your niche preset (`all`, `system_hack`, `marine_authority`, `motovlogs`, or `street_comedy`).
   - Automatically runs every day at **11:00 UTC** (6:00 PM Vietnam / 6:00 AM US Eastern).

## Customizing Sources

Edit `presets.yaml` to add or swap subreddits, TikTok handles, Instagram Reel accounts, Facebook Pages, or seed YouTube Shorts channels.
