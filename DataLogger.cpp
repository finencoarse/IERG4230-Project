#include "Config.h"

// The event log needs a filesystem; the AVR (Nano) has none, so this whole
// file compiles to nothing on that target.
#if BOARD_HAS_NETWORK

#include "DataLogger.h"

// ---- choose the filesystem here (see USE_SPIFFS in config.h) ----
#if USE_SPIFFS
  #define LOG_FS SPIFFS      // generic / legacy, built into the core
#else
  #include <LittleFS.h>
  #define LOG_FS LittleFS    // default
#endif

// ---------------------------------------------------------------
// begin(): mount flash, create log file, start NTP (best effort)
// ---------------------------------------------------------------
bool DataLogger::begin() {
  lastCode = "";
  lastAcked = false;
  lastEscalated = false;
  lastWriteMs = 0;
  logOk = false;

  if (!LOG_FS.begin()) {
    Serial.println(F("[ERR] filesystem mount failed (no FS partition?) - event log disabled"));
    return false;
  }

  if (!LOG_FS.exists(LOG_FILE)) {
    File f = LOG_FS.open(LOG_FILE, "w");   // create empty file
    if (f) f.close();
  }

  // Wall-clock timestamps. If NTP never syncs, epoch stays 0 and the
  // dashboard falls back to "up <seconds>s" (uptime).
  configTime(0, 0, "pool.ntp.org", "time.google.com");

  logOk = true;
  Serial.printf("[LOG] event log ready (%u bytes used)\n",
                (unsigned int)eventCount());
  return true;
}

// Unix epoch, or 0 if the clock has not been set by NTP yet
uint32_t DataLogger::nowEpoch() const {
  time_t t = time(nullptr);
  return (t > 1600000000) ? (uint32_t)t : 0;   // sanity: after Sep-2020
}

// ---------------------------------------------------------------
// update(): write only when something CHANGED (or heartbeat / force)
// Flash wear: ESP8266 flash tolerates ~10k-100k erase cycles, so we
// must never write every loop (that would kill the chip in a day).
// ---------------------------------------------------------------
void DataLogger::update(const LogEvent &e, bool force) {
  if (!logOk) return;

  bool changed = (String(e.code) != lastCode) ||
                 (e.acked != lastAcked) ||
                 (e.escalated != lastEscalated);

  unsigned long now = millis();
  bool heartbeat = (lastWriteMs == 0) || (now - lastWriteMs >= LOG_SNAPSHOT_MS);

  if (!changed && !heartbeat && !force) return;

  rotateIfNeeded();
  appendLine(buildLine(e));

  lastCode = e.code;
  lastAcked = e.acked;
  lastEscalated = e.escalated;
  lastWriteMs = now;
}

// One compact JSONL line, built by hand (no ArduinoJson dependency,
// same style as the existing handleApiStatus() code)
String DataLogger::buildLine(const LogEvent &e) {
  char buf[176];
  snprintf(buf, sizeof(buf),
           "{\"ts\":%lu,\"up\":%lu,\"c\":\"%s\",\"w\":%d,\"tilt\":%d,\"h\":%d,"
           "\"fall\":%d,\"esc\":%d,\"ack\":%d}",
           (unsigned long)e.epoch,
           e.up,
           e.code,
           (int)(e.totalG + 0.5f),
           (int)(e.tiltDeg + (e.tiltDeg < 0 ? -0.5f : 0.5f)),
           (int)(e.heightCm + 0.5f),
           e.fall ? 1 : 0,
           e.escalated ? 1 : 0,
           e.acked ? 1 : 0);
  return String(buf);
}

void DataLogger::appendLine(const String &line) {
  File f = LOG_FS.open(LOG_FILE, "a");
  if (!f) {
    Serial.println(F("[ERR] log append failed"));
    return;
  }
  f.println(line);      // println adds the '\n' that makes it JSONL
  f.close();
}

// ---------------------------------------------------------------
// rotateIfNeeded(): file is append-only until it hits LOG_MAX_BYTES,
// then we keep the newest LOG_TAIL_MAX lines and start again.
// Cheaper than rewriting the whole file on every write.
// ---------------------------------------------------------------
bool DataLogger::rotateIfNeeded() {
  File f = LOG_FS.open(LOG_FILE, "r");
  if (!f) return false;
  size_t sz = f.size();
  f.close();
  if (sz < LOG_MAX_BYTES) return false;

  String keep = readTailRaw(LOG_TAIL_MAX);

  File t = LOG_FS.open(LOG_TMP_FILE, "w");
  if (!t) return false;
  t.print(keep);          // already ends with '\n'
  t.close();

  LOG_FS.remove(LOG_FILE);
  LOG_FS.rename(LOG_TMP_FILE, LOG_FILE);

  Serial.printf("[LOG] rotated, kept %u newest events\n",
                (unsigned int)LOG_TAIL_MAX);
  return true;
}

// Read the newest maxLines events as raw JSONL text ("{...}\n{...}\n").
// Memory-bounded: keeps only a small ring of Strings while streaming.
String DataLogger::readTailRaw(uint16_t maxLines) {
  if (maxLines == 0) return String();
  if (maxLines > LOG_TAIL_MAX) maxLines = LOG_TAIL_MAX;

  String ring[LOG_TAIL_MAX];
  uint16_t head = 0;
  uint16_t count = 0;

  File f = LOG_FS.open(LOG_FILE, "r");
  if (!f) return String();

  while (f.available()) {
    String ln = f.readStringUntil('\n');
    ln.trim();
    if (ln.length() == 0) continue;
    ring[head] = ln;
    head = (uint16_t)((head + 1) % maxLines);
    if (count < maxLines) count++;
  }
  f.close();

  uint16_t startIdx = (count == maxLines) ? head : 0;
  String out;
  out.reserve(count * 96);
  for (uint16_t i = 0; i < count; i++) {
    out += ring[(uint16_t)((startIdx + i) % maxLines)];
    out += '\n';
  }
  return out;
}

// "[{...},{...}]"  — ready to drop straight into a JSON response
String DataLogger::tailJson(uint16_t maxLines) {
  String raw = readTailRaw(maxLines);
  raw.replace("\n", ",");
  if (raw.endsWith(",")) raw.remove(raw.length() - 1);
  return "[" + raw + "]";
}

uint16_t DataLogger::eventCount() {
  File f = LOG_FS.open(LOG_FILE, "r");
  if (!f) return 0;
  uint16_t n = 0;
  while (f.available()) {
    if (f.read() == '\n') n++;
  }
  f.close();
  return n;
}

bool DataLogger::clear() {
  LOG_FS.remove(LOG_FILE);
  File f = LOG_FS.open(LOG_FILE, "w");
  if (!f) return false;
  f.close();
  lastCode = "";
  lastWriteMs = 0;
  Serial.println(F("[LOG] cleared"));
  return true;
}

#endif  // BOARD_HAS_NETWORK
