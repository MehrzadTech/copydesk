# Debug signing key (test APKs only)

`debug.keystore` signs the debug APKs that GitHub Actions builds, so every test APK has the same
fingerprint. Google sign-in in owner mode checks this fingerprint.

| | |
|---|---|
| Alias | `androiddebugkey` |
| Passwords | `android` (the standard Android debug values; this key is not secret) |
| SHA-1 | `C5:1E:5C:B7:29:DB:E0:F0:D7:A4:39:68:18:80:8C:EA:D0:97:07:A3` |
| SHA-256 | `91:4B:87:3D:CD:F5:92:CD:33:35:17:E7:89:52:21:91:C4:D6:AA:4C:16:E1:8B:3E:86:62:F1:16:AC:FD:FC:FE` |

Use the SHA-1 for the **Android** OAuth client (package `pk.mehrzad.copydesk`) in Google Cloud
console. Never sign a Play Store release with this key: make your own upload key in Android
Studio and add its SHA-1 as a second Android OAuth client.
