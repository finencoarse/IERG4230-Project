#ifndef DATA_LOGGER_H
#define DATA_LOGGER_H

#include <Arduino.h>
#include <FS.h>          // File / fs::FS - the concrete FS is chosen in the .cpp
#include <time.h>

// ===================== PERSISTENCE SETTINGS =====================
#define LOG_FILE          "/events.jsonl"   // one JSON object per line (JSONL)
#define LOG_TMP_FILE      "/events.tmp"
#define LOG_MAX_BYTES     24576UL           // 24 KB ring buffer (~250 events)
#define LOG_TAIL_MAX      40                // max events returned by one API call
#define LOG_SNAPSHOT_MS   300000UL          // heartbeat write every 5 min

// One snapshot of the system at an instant (edge-triggered, not every loop)
struct LogEvent {
  unsigned long up;        // millis() since boot (always valid)
  uint32_t      epoch;     // NTP unix time (0 = not synced yet)
  char          code[20];  // alarm code string
  float         totalG;    // total weight
  float         tiltDeg;   // rail tilt
  float         heightCm;  // -1 when ultrasonic read invalid
  bool          fall;
  bool          escalated;
  bool          acked;
};

class DataLogger {
  public:
    bool begin();
    void update(const LogEvent &e, bool force = false);

    uint32_t nowEpoch() const;

    String   tailJson(uint16_t maxLines = LOG_TAIL_MAX);  // "[{...},{...}]"
    uint16_t eventCount();
    bool     clear();

  private:
    void   appendLine(const String &line);
    bool   rotateIfNeeded();
    String buildLine(const LogEvent &e);
    String readTailRaw(uint16_t maxLines);  // lines separated by '\n'

    String        lastCode;
    bool          lastAcked;
    bool          lastEscalated;
    unsigned long lastWriteMs;
    bool          logOk;
};

#endif
