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

1. Open the app: welcome pages, then **Login with Google** (the shop owner's account). "Try with
   sample data" shows owner mode with made-up numbers; "Use this phone only as the shop camera"
   skips sign-in.
2. Home shows **Connect to Desktop** and every module in a grid (three in a row): ID card, Document pages, Passport photo,
   Send queue, Owner dashboard, Settings and account.
3. On the PC (desktop v0.3): press **Connect phone** at the top right. On the phone: Connect to
   Desktop, then either scan the QR, or **Find PC on this Wi-Fi**, pick the PC and type its
   6-digit code. Phone and PC must be on the same Wi-Fi or hotspot, or joined by USB tethering.
   No internet is needed.
4. The phone gets its own token from the PC and stays connected: after the PC restarts, and when
   the router gives the PC a new address (the phone finds the same PC again on the Wi-Fi). Remove
   a phone on the PC in Connect phone.
5. Pick **ID card**: shoot the front, flip the card, shoot the back. With auto-capture on, the
   phone shoots by itself when the card holds still.
6. **Send files to PC** (0.4): in WhatsApp or the file manager press Share > CopyDesk, or choose files in
   the app. PDF, Word, Excel, PowerPoint, text and pictures go to the PC's Print inbox over Wi-Fi, or
   by **Send by Bluetooth** to Windows' "Receive files" window (Print inbox > Receive by Bluetooth on
   the PC; pair the phone with the PC in Windows Settings > Bluetooth once). CopyDesk sends a copy and
   deletes it from the phone once sent; the original stays in WhatsApp.
7. **Admin** (0.4): when the Google account in the Worker's `ADMIN_EMAILS` signs in, Home shows Admin
   (payments to approve, shops, licences, activation keys), owner mode lists every shop, and the
   capture screens open without a connected PC.
8. If Windows Firewall asks, allow CopyDesk (TCP 8765 for photos, UDP 8766 for the Wi-Fi search).
   Older desktop versions (v0.1/v0.2) still work by QR only.

8. **Release 0.5**: sign in with Google **or** email and password (Create account, Forgot password
   sends a reset link to the email). Owner view › Licence shows each activation key with Copy,
   "PCs x of y activated", "Expiring in N days" from 5 days before the end, **Send to shop PC**
   (activates the connected PC from the phone) and **Renew or add PCs** (price per PC, send the
   payment reference). Admin issues keys for N PCs (New / Extra / Free / Replace) and sends them on
   WhatsApp.

## Test against the desktop phone server

`core/src/test/.../DesktopServerIT.kt` talks to a running CopyDesk PC. Start the desktop app, open
the pairing window, then:

```
COPYDESK_IT_PC=http://<pc-ip>:8765/p/<key> ./gradlew :core:test --tests '*DesktopServerIT*'
```

It checks status, uploads a front, back, page and photo, checks that an old key is refused, and
(v0.3 desktop) swaps the QR key and the 6-digit code (`COPYDESK_IT_CODE`) for tokens and finds the
PC with the Wi-Fi search.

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
