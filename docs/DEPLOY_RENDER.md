# Deploy on Render

This project runs as one Render web service with a managed Postgres database.

## 1. Create Render services
1. Create a new **Postgres** database in Render.
2. Create a new **Web Service** from this repository.

## 2. Configure web service commands
- Build command:
  - `pip install -r requirements.txt`
- Start command:
  - `uvicorn web.app:app --host 0.0.0.0 --port $PORT`
- Health check path:
  - `/health`

## 3. Set environment variables
Set these in Render Web Service -> Environment:

- `SINGLE_USER_ID`
- `TELEGRAM_BOT_TOKEN`
- `OPENAI_API_KEY`
- `OPENAI_TRANSCRIPTION_MODEL` (default: `whisper-1`)
- `OPENAI_CLASSIFIER_MODEL` (default: `gpt-4o-mini`)
- `TRANSCRIPTION_LANGUAGE` (default: `en`)
- `DATABASE_URL` (use Render Postgres connection string)
- `WEB_BASE_URL` (must be your public HTTPS service URL, example: `https://your-app.onrender.com`)
- `APP_TIMEZONE` (default: `Europe/Kyiv`)
- `TELEGRAM_WEBHOOK_PATH` (default: `/telegram/webhook`)
- `TELEGRAM_WEBHOOK_SECRET` (set a long random value)

Notes:
- `WEB_BASE_URL` must be `https://...` or Telegram webhook registration will be skipped.
- Keep `TELEGRAM_WEBHOOK_SECRET` private and non-default.

## 4. Deploy and verify
1. Trigger deploy.
2. Wait for health check `GET /health` to pass.
3. Check logs for webhook registration message.
4. Open dashboard:
   - `https://your-app.onrender.com/dashboard/<SINGLE_USER_ID>`
5. In Telegram:
   - Send `/start`
   - Send a voice note
   - Confirm you get a "Workout logged." response

## 5. Telegram webhook verification (optional)
If needed, verify webhook manually:

- Endpoint:
  - `POST https://your-app.onrender.com/telegram/webhook`
- Required header:
  - `X-Telegram-Bot-Api-Secret-Token: <TELEGRAM_WEBHOOK_SECRET>`

The app auto-registers webhook on startup when `WEB_BASE_URL` is HTTPS.

## 6. Common issues
- `Missing required environment values`: one or more required env vars are not set.
- Webhook not receiving updates: check `WEB_BASE_URL`, `TELEGRAM_WEBHOOK_PATH`, `TELEGRAM_WEBHOOK_SECRET`.
- Empty transcription/classification results: verify `OPENAI_API_KEY` and account quota.
- Database errors: verify `DATABASE_URL` points to Render Postgres and service can connect.
