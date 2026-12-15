#ifndef SECURITY_SECRETS_H
#define SECURITY_SECRETS_H

// Copy this file to SecuritySecrets.h and replace every CHANGE_ME value.
// Never commit SecuritySecrets.h.

#define SECURITY_STA_SSID ""
#define SECURITY_STA_PASS ""
#define SECURITY_AP_SSID "SmartLadder-Secure"
#define SECURITY_AP_PASS "CHANGE_ME_24_CHAR_WPA2_PSK"
#define SECURITY_WEB_USER "admin"
#define SECURITY_WEB_PASS "CHANGE_ME_STRONG_ADMIN_PASSWORD"

// 1 = try the STA network first, then fall back to the SoftAP.
// 0 = isolated SoftAP only.
#define SECURITY_USE_STA 0
#define SECURITY_AP_MAX_CLIENTS 1

// 1 = authenticate and proxy the old PC Python dashboard (all functions).
// 0 = built-in ESP dashboard only.
#define SECURITY_PROXY_PY 0
#define SECURITY_PY_SERVER_IP "192.168.4.2"
#define SECURITY_PY_SERVER_PORT 8766

#endif
