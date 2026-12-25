# CopyDesk

Photostate shop software by Mehrzad Technologies. One repository, one folder per platform.

- `android/`: shop phone app (Kotlin + Jetpack Compose). Build steps in `android/README.md`.
- `docs/`: architecture notes and screen previews.

Each push that changes `android/` builds a debug APK with GitHub Actions. Open the **Actions** tab,
pick the latest **Android APK** run and download `copydesk-android-debug-apk` under **Artifacts**.
