# CopyDesk Android (v0.1.0)

The shop phone's app for CopyDesk, by Mehrzad Technologies. Kotlin + Jetpack Compose, one app with
two modes:

* **Capture mode**: pairs with the CopyDesk PC by QR code and sends card fronts and backs,
  document pages and passport photos straight to the PC over the shop's Wi-Fi, hotspot or USB
  tethering. Photos never go to the gallery and are deleted from the phone as soon as the PC has them.
* **Owner mode**: today's tokens, cash, udhaar and licence. In this build it shows **sample data**
  (see "Not built yet").

Architecture, data model and screen flow: `../docs/ANDROID_ARCHITECTURE.md`.
Screen previews: `../docs/android-screens/`.

## Build the APK

You need Android Studio (Ladybug 2024.2 or newer) with its bundled JDK 17/21. The first build
downloads Gradle 8.11.1, the Android SDK 35 platform and the libraries, so it needs internet once.

1. Android Studio > **Open** > pick this `android` folder. Let Gradle sync finish (accept any
   "install missing SDK platform" prompt).
2. **Build > Build App Bundle(s) / APK(s) > Build APK(s)**.
3. The APK is at `app/build/outputs/apk/debug/app-debug.apk`.

From a terminal instead (with `ANDROID_HOME` or `local.properties` pointing to the SDK):

```
./gradlew :core:test          # 30 unit tests for the phone link, queue, capture and owner logic
./gradlew :app:assembleDebug  # builds app/build/outputs/apk/debug/app-debug.apk
```

On Windows use `gradlew.bat`.

For the Play Store, make a release build signed with your own upload key
(**Build > Generate Signed Bundle / APK**). Keep that key safe and out of this folder.

## Install on the shop phone

* Plug the phone in with USB debugging on and press **Run** in Android Studio, or
* copy `app-debug.apk` to the phone, open it and allow "Install unknown apps" for your file
  manager when Android asks. Needs Android 8.0 or newer.

## Use it with the PC

1. On the PC: open CopyDesk, pick **ID copy** (or Scan to PDF / Passport photo) and press
   **Phone (QR)**.
2. On the phone: **Capture mode**, scan the QR. Phone and PC must be on the same Wi-Fi or hotspot,
   or joined by USB tethering. No internet is needed.
3. Pick **ID card**: shoot the front, flip the card, shoot the back. With auto-capture on, the
   phone shoots by itself when the card holds still.
4. If the PC shows a new code (New code, or CopyDesk restarted), scan again.
5. If Windows Firewall asks, allow CopyDesk on private networks (port 8765).

## Test against the desktop phone server

`core/src/test/.../DesktopServerIT.kt` talks to a running CopyDesk PC. Start the desktop app, open
the pairing window, then:

```
COPYDESK_IT_PC=http://<pc-ip>:8765/p/<key> ./gradlew :core:test --tests '*DesktopServerIT*'
```

It checks status, uploads a front, back, page and photo, and checks that an old key is refused.

## Layout

```
android/
  core/   pure Kotlin: PairingCode, PcClient (desktop protocol), SendQueue, capture flow,
          AutoShutter, owner models + SampleOwnerRepository, Money. JUnit tests.
  app/    Compose UI, CameraX, ML Kit QR, LinkManager (network routing), Prefs, splash, icons.
```

## Not built yet

* Owner sign-in (phone or email OTP) and live totals: needs the Firebase project; add a
  `FirebaseOwnerRepository` that implements `OwnerRepository`. The screens stay the same.
* Bluetooth transfer (the desktop has no Bluetooth side yet).
* Urdu and Sindhi screens (English UI with one Urdu tip line for now).

## Third-party

Inter (SIL Open Font License 1.1) and Noto Nastaliq Urdu (SIL OFL 1.1), see `LICENSES.txt`.
Libraries: AndroidX, Jetpack Compose, CameraX, ML Kit barcode scanning (bundled model), OkHttp,
Kotlin coroutines.
