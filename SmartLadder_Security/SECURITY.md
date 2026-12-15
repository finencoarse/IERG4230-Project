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
- Optional PC-backed hybrid dashboard (`SECURITY_PROXY_PY`): the ESP keeps its authentication/CSRF checks, then reverse-proxies requests to the old Python dashboard on the PC. This preserves the database, fire-history, peer-simulation and other Python features.

## Credentials

Secrets are in SecuritySecrets.h in this folder (ignored by git).
AP SSID: SmartLadder-01-Secure. The AP passphrase and web login are in that file.
Use SecuritySecrets.example.h as a template if the file is lost.
Never commit SecuritySecrets.h.

## Hybrid dashboard (PC backend)

Set `SECURITY_PROXY_PY 1` in SecuritySecrets.h. The ESP then registers no native dashboard routes and serves the old Python page through its authenticated reverse proxy at `http://192.168.4.1/`. Destination defaults: `SECURITY_PY_SERVER_IP "192.168.4.2"`, `SECURITY_PY_SERVER_PORT 8766`.

On the PC, start the backend from this repository's `tools/pc_server` folder:

```powershell
.\python\python.exe ladder_server.py --com COM8 --bind 192.168.4.2 --no-browser
```

Use the COM port of the Nano. The PC's Wi-Fi adapter must be on SmartLadder-01-Secure and have address 192.168.4.2. The old Python HTML pages inject the ESP CSRF header automatically, and the backend supports both Nano telemetry and the ESP gateway's `link:UP/DOWN` telemetry.

The tested two-USB-port bench layout is: Nano USB on the PC (live data and board power); USB Wi-Fi adapter on the PC (SoftAP); ESP powered separately from a 5 V power bank through its micro-USB; built-in Wi-Fi on the internet network. SW1 must be on. In this layout Python reads the Nano directly, so the ESP<->Nano I2C link being DOWN does not affect the proxied dashboard.

## Build

Open SmartLadder_Security.ino in Arduino IDE or compile the folder with arduino-cli for esp8266:esp8266:nodemcuv2.
After flashing, connect the PC WiFi adapter to SmartLadder-01-Secure and open http://192.168.4.1/.
The browser will prompt for the web credentials.

## Residual risks

- No TLS on ESP8266. Basic-auth credentials travel inside HTTP and are protected only by WPA2 and an isolated network.
- ESP8266 firmware is readable from flash and has no flash encryption or Secure Boot. Physical access can recover credentials and replace firmware.
- Demo data/control endpoints remain behind authentication; remove them for production.
- The PC Python backend has no authentication of its own. Bind it only to the SoftAP interface (192.168.4.2) and restrict port 8766 with the host firewall; never bind it to 0.0.0.0 on an untrusted network.
- In hybrid mode the old Python dashboard stays available through the ESP only while the PC backend is running.
- No rate limiting or account lockout; credentials are long and random.
