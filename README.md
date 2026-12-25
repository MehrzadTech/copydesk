# CopyDesk

Photostate shop software by Mehrzad Technologies. One repository, one folder per platform.

- `desktop/`: Windows counter app (Python + PySide6). Run steps in `desktop/README.md`.
- `android/`: shop phone app (Kotlin + Jetpack Compose). Build steps in `android/README.md`.
- `backend/`: cloud API at https://copydesk-api.mehrzad.pk (Cloudflare Worker + D1): licences, owner sign-in, daily totals. See `backend/README.md`.
- `shared/`: forms library and print templates used by the desktop app.
- `admin-tools/`: licence signing and cloud admin, for Mehrzad Technologies only.
- `web/`: product website for copydesk.mehrzad.pk (Astro, static). See `web/README.md`.
- `docs/`: architecture notes (`ARCHITECTURE.md` desktop, `ANDROID_ARCHITECTURE.md`, `BACKEND_ARCHITECTURE.md`) and screen previews.

Each push that changes `android/` builds a debug APK with GitHub Actions. Open the **Actions** tab,
pick the latest **Android APK** run and download `copydesk-android-debug-apk` under **Artifacts**.

Each push that changes `web/` builds the website with GitHub Actions (**Website** workflow); the built site is under **Artifacts** as `copydesk-website`.

Each push that changes `backend/` runs the API tests and checks the live API (**Cloud backend** workflow); each push that changes `desktop/` runs the desktop tests (**Desktop tests** workflow).
