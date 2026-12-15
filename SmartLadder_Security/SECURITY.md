# SmartLadder Security Edition

This folder is a separate copy of the demo sketch. The original SmartLadder sketch and repository root sources were not modified.

## What is enabled

- Strong unique WPA2 SoftAP credentials; the demo short passwords are not used.
- Isolated SoftAP by default (SECURITY_USE_STA 0); no shared AP1 router.
- One AP client at a time (SECURITY_AP_MAX_CLIENTS 1).
- HTTP Basic authentication on the dashboard and every API route.
- CSRF protection: POSTs require X-CSRF-Token; the token is generated at boot and provided in an SL_CSRF cookie to the authenticated dashboard.
- Dashboard security headers: X-Frame-Options DENY, X-Content-Type-Options nosniff, Cache-Control no-store.
- Demo controls remain, but now require authentication and CSRF.

## Credentials

Secrets are in SecuritySecrets.h in this folder (ignored by git).
AP SSID: SmartLadder-01-Secure. The AP passphrase and web login are in that file.
Use SecuritySecrets.example.h as a template if the file is lost.
Never commit SecuritySecrets.h.

## Build

Open SmartLadder_Security.ino in Arduino IDE or compile the folder with arduino-cli for esp8266:esp8266:nodemcuv2.
After flashing, connect the PC WiFi adapter to SmartLadder-01-Secure and open http://192.168.4.1/.
The browser will prompt for the web credentials.

## Residual risks

- No TLS on ESP8266. Basic-auth credentials travel inside HTTP and are protected only by WPA2 and an isolated network.
- ESP8266 firmware is readable from flash and has no flash encryption or Secure Boot. Physical access can recover credentials and replace firmware.
- Demo data/control endpoints remain behind authentication; remove them for production.
- The PC Python dashboard is not changed by this edition; restrict it separately.
- No rate limiting or account lockout; credentials are long and random.
