#include <Arduino.h>
#include <bluefruit.h>

#define RING 512

struct Adv
{
  uint32_t ts;
  uint8_t atype;
  uint8_t addr[6];
  int8_t rssi;
  uint8_t ch;
  uint8_t evt;
  uint8_t len;
  uint8_t d[31];
};

static Adv ring[RING];
static volatile uint16_t head = 0, tail = 0;
static volatile uint32_t seen = 0, dropped = 0;

void initHardwareTimestamp()
{
  NRF_TIMER2->TASKS_STOP = 1;
  NRF_TIMER2->MODE = TIMER_MODE_MODE_Timer;
  NRF_TIMER2->BITMODE = TIMER_BITMODE_BITMODE_32Bit;
  NRF_TIMER2->PRESCALER = 4; // 16 MHz / 2^4 = 1 MHz (1 us per tick)
  NRF_TIMER2->TASKS_CLEAR = 1;
  NRF_TIMER2->TASKS_START = 1;

  // Use PPI channel 17 (channels 0-16 are reserved by the S140 BLE SoftDevice)
  NRF_PPI->CH[17].EEP = (uint32_t)&NRF_RADIO->EVENTS_END;
  NRF_PPI->CH[17].TEP = (uint32_t)&NRF_TIMER2->TASKS_CAPTURE[0];
  NRF_PPI->CHENSET = PPI_CHENSET_CH17_Msk;
}

static inline uint32_t readHardwareTimestamp()
{
  return NRF_TIMER2->CC[0];
}

void scan_cb(ble_gap_evt_adv_report_t *r)
{
  uint32_t hw_ts = readHardwareTimestamp();
  seen++;

  uint16_t nh = (head + 1) % RING;
  if (nh != tail)
  {
    Adv &a = ring[head];
    a.ts = hw_ts;
    a.atype = r->peer_addr.addr_type;
    memcpy(a.addr, r->peer_addr.addr, 6);
    a.rssi = r->rssi;
    a.ch = r->ch_index;
    a.evt = r->type.connectable | (r->type.scannable << 1) |
            (r->type.directed << 2) | (r->type.scan_response << 3);
    a.len = min((int)r->data.len, 31);
    memcpy(a.d, r->data.p_data, a.len);
    head = nh;
  }
  else
  {
    dropped++;
  }
  Bluefruit.Scanner.resume();
}

static void sendLine(const char *buf, int len)
{
  int sent = 0;
  while (sent < len)
  {
    int chunk = min(64, len - sent);
    size_t written = Serial1.write((const uint8_t *)(buf + sent), chunk);
    if (written == 0)
    {
      yield();
    }
    sent += (int)written;
  }
}

void setup()
{
  Serial1.setPins(12, 11); // RX=12, TX=11 to Raspberry Pi UART
  Serial1.begin(460800);
  Serial1.setTimeout(5);

  Bluefruit.begin(0, 1);
  Bluefruit.setTxPower(0);

  initHardwareTimestamp();

  Bluefruit.Scanner.setRxCallback(scan_cb);
  Bluefruit.Scanner.useActiveScan(false); // 100% passive: zero RF interference with S3 Wi-Fi CSI

  // 3000 ms interval, 2998.75 ms window -> clean channel hops (37 -> 38 -> 39)
  Bluefruit.Scanner.setInterval(4800, 4798);
  Bluefruit.Scanner.start(0);
}

void loop()
{
  static uint32_t lastStat = 0;
  static char lineBuf[160];

  while (tail != head)
  {
    Adv &a = ring[tail];

    int pos = snprintf(lineBuf, sizeof(lineBuf),
                       "BADV,%lu,%u,%02x%02x%02x%02x%02x%02x,%d,%u,%u,%u,",
                       (unsigned long)a.ts, a.atype,
                       a.addr[5], a.addr[4], a.addr[3], a.addr[2], a.addr[1], a.addr[0],
                       a.rssi, a.ch, a.evt, a.len);

    for (int i = 0; i < a.len && pos < (int)sizeof(lineBuf) - 3; i++)
    {
      pos += snprintf(lineBuf + pos, sizeof(lineBuf) - pos, "%02x", a.d[i]);
    }
    lineBuf[pos++] = '\n';
    sendLine(lineBuf, pos);

    tail = (tail + 1) % RING;
  }

  if (Serial1.available())
  {
    String s = Serial1.readStringUntil('\n');
    s.trim();
    if (s.length() > 0)
    {
      NRF_TIMER2->TASKS_CAPTURE[1] = 1;
      int len = snprintf(lineBuf, sizeof(lineBuf), "BMARK_DEV,%lu,%s\n",
                         (unsigned long)NRF_TIMER2->CC[1], s.c_str());
      sendLine(lineBuf, len);
    }
  }

  if (millis() - lastStat >= 1000)
  {
    lastStat = millis();
    NRF_TIMER2->TASKS_CAPTURE[1] = 1;
    int len = snprintf(lineBuf, sizeof(lineBuf), "BSTAT,%lu,%lu,%lu\n",
                       (unsigned long)NRF_TIMER2->CC[1],
                       (unsigned long)seen, (unsigned long)dropped);
    sendLine(lineBuf, len);
  }
}
