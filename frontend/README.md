# SilentLeak frontend

Run the v1.1 API from this checkout. Set API_PROXY_TARGET in frontend/.env.local to its local URL if the port differs from 8000. Configure the public `VITE_FIREBASE_*` web app values there for Firebase email/password sign-in. The Firebase Admin service account key belongs only in the API's ignored `backend/ujjwal/.local/firebase-service-account.json` (or set `SILENTLEAK_FIREBASE_CREDENTIALS` to its local path). Never place that private key in frontend files. From this directory run `npm ci` and `npm run dev`. Open the URL printed by Vite.

The app loads the signed-in account’s alerts from the API. A new guest starts with an empty feed. Use **New scan** to upload aggregate payment data. The API validates the file and supplies the alerts, replay, feedback and ticket responses.

## Sign-in and recovery

Open [Sign in](http://localhost:5173/#login) for the local app. Enable Google and Email/Password in Firebase Authentication. Add `localhost` and the deployed site hostname to Firebase Authentication’s authorized domains. Keep `https://<VITE_FIREBASE_AUTH_DOMAIN>/__/auth/handler` registered as a redirect URI on the Google web OAuth client configured in Firebase. Use the same Firebase project for the frontend and API. The app uses Firebase’s Google popup and password reset emails. It no longer needs a separate Google client ID in the frontend.

The production server defaults to `<FIREBASE_PROJECT_ID>.firebaseapp.com` for the sign-in iframe. Compose passes the configured auth domain to the server. When running manually with a custom auth domain, set `FIREBASE_AUTH_DOMAIN` to the exact hostname used by the frontend. Preserve the server’s popup and content security headers at the reverse proxy.

Run `npm run test:auth` to check sign-in, token refresh, account changes, expiry and sign-out with a simulated Firebase provider. To verify the deployed integration, start with a signed-out browser, select **Continue with Google**, check the workspace, reload, sign out and reload again. The final reload should show the sign-in page.

The API needs outbound HTTPS access to Google’s signing certificates and Firebase Authentication for token verification and revocation checks. If Google accepts the account but the API returns `AUTH_UNAVAILABLE`, check the API process’s network access and Firebase project configuration. Restore connectivity and select **Try again**. The workspace stays closed until the protected requests succeed.

Use the account menu to sign out. **Continue as guest** starts a separate session. From an existing guest workspace, **Return to guest workspace** preserves the current guest session.

Set `VITE_API_BASE_URL` to use an external API. For local development, `API_PROXY_TARGET` overrides the default Vite proxy target. Vite serves and bundles the engine’s synthetic demo_data.csv. To override the demo, set `VITE_DEMO_CSV_URL` to a publicly accessible synthetic CSV. Restart Vite after changing these settings.

**Explore demo** on the landing page runs a scan in a separate guest session. **Demo store** also isolates synthetic results. Exit demo to restore the original workspace.

## 90-second demonstration

- **0–15 seconds.** Open Demo store and scan the release scenario. Select Investigate.
- **15–35 seconds.** Compare store sales with payment success in Overview. Identify the affected group and release hint.
- **35–50 seconds.** Open Baseline. Compare the previous weekdays, median and actual sales.
- **50–70 seconds.** Open Replay and move from detection to the basic alert. Move the hypothetical fix date to compare projected savings.
- **70–80 seconds.** Select Real leak and review the baseline update.
- **80–90 seconds.** Draft a bug ticket. Show the measured latency and source, then copy the Markdown for review.

## Recovery walkthrough

In the demo workspace, confirm the release leak, keep the final incident date as the deployment date and choose Monitor recovery. Run After the fix. Open Incidents and check the original window for recovery evidence. Run Returning failure to test regression. A fresh demo session starts after exiting demo. Use a dedicated registered account for each real store.

The dashboard checks for changed incident data once a minute while open and visible. The Refresh action loads the updated workspace. The report contains only the filtered incident windows. Firebase manages account sign-in and session persistence; the API keeps ID tokens in memory and verifies them on protected requests. The compact layout preference is local to the browser.

## Integration check

Start Vite on 127.0.0.1 port 5173 with the v1.1 API proxy. Run npm run test:demo. This uses synthetic data in isolated guest sessions, tests preflight, feedback, recovery and recurrence, and renders components with React on the server. It does not operate a browser.
